"""La boucle d'agent, sans modèle : les décisions sont écrites d'avance."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("XDG_DATA_HOME", tempfile.mkdtemp())
os.environ["APOLLO_DRY"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import agent
import brain
import commands
import config
import loop
import tools

RUN = {"action": "run_project", "target": "Atlas"}
SEE = {"action": "project_status", "target": "Atlas"}


class Boucle(unittest.TestCase):
    def agent(self, plan, decisions, answers=None):
        self.ran, self.offered = [], []
        decisions = iter(decisions)

        def decide(said, trace, allowed, context, retry, projects=()):
            self.offered.append([s["action"] for s in allowed])
            step = next(decisions)
            return dict(step) if step else None

        def run(step):
            self.ran.append(step["action"])
            return (answers or {}).get(step["action"], (True, step["action"]))

        return agent.Agent(run, None, lambda *_: None, lambda *_: [dict(s) for s in plan], decide=decide)

    def test_regarde_avant_d_agir(self):
        a = self.agent([RUN], [SEE, RUN])
        self.assertTrue(a.handle("si Atlas ne tourne pas, lance-le", ["Atlas"])[0])
        self.assertEqual(self.ran, ["project_status", "run_project"])
        self.assertEqual(self.offered[0], [])  # rien d'autre que regarder au premier tour

    def test_condition_fausse(self):
        a = self.agent([RUN], [SEE, None], {"project_status": (True, "Atlas tourne")})
        self.assertEqual(a.handle("si Atlas ne tourne pas, lance-le", ["Atlas"]), (True, "Atlas tourne"))
        self.assertEqual(self.ran, ["project_status"])

    def test_ne_tourne_pas_en_rond(self):
        a = self.agent([RUN], [SEE] * 20)
        a.handle("si Atlas ne tourne pas, lance-le", ["Atlas"])
        self.assertEqual(self.ran, ["project_status"])

    def test_un_nombre_de_tours_borne(self):
        looks = [{"action": "find_files", "query": str(i)} for i in range(50)]
        a = self.agent([RUN], looks)
        a.handle("si Atlas ne tourne pas, lance-le", ["Atlas"])
        self.assertEqual(len(self.ran), loop.ROUNDS)

    def test_un_echec_arrete(self):
        a = self.agent([RUN, {"action": "lock"}], [SEE, RUN, {"action": "lock"}], {"run_project": (False, "port pris")})
        self.assertFalse(a.handle("si Atlas ne tourne pas, lance-le et verrouille", ["Atlas"])[0])
        self.assertNotIn("lock", self.ran)

    def test_la_corbeille_demande_toujours(self):
        trash = {"action": "trash", "value": "pdf", "all": True}
        with mock.patch.object(tools.TOOLS["trash"], "confirm", lambda step: "3 fichiers → corbeille ?"):
            a = self.agent([trash], [{"action": "info", "value": "disque"}, trash])
            self.assertIn("corbeille ?", a.handle("si le disque est plein, jette tous les pdf", [])[1])
            self.assertEqual(self.ran, ["info"])
            a.handle("oui", [])
        self.assertEqual(self.ran, ["info", "trash"])

    def test_sans_condition_pas_de_boucle(self):
        a = self.agent([RUN], [])
        a.handle("Atlas, il me le faut", ["Atlas"])
        self.assertEqual((self.ran, self.offered), (["run_project"], []))

    def test_fichier_cherche_ailleurs(self):
        tries = iter([(False, "Aucun fichier trouvé dans Téléchargements"), (True, "✓ bail.pdf")])
        ask = {"action": "open_file", "value": "", "query": "bail"}
        a = self.agent([ask], [{"action": "find_files", "query": "bail"}, {**ask, "source": "Documents"}])
        ran = a.run
        a.run = lambda step: (ran(step), next(tries))[1] if step["action"] == "open_file" else ran(step)
        self.assertEqual(a.handle("montre voir le bail", []), (True, "✓ bail.pdf"))
        self.assertEqual(self.ran, ["open_file", "find_files", "open_file"])

    def test_hors_du_plan_rien(self):
        a = self.agent([RUN], [SEE, {"action": "run_project", "target": "Nova"}])
        a.handle("si Atlas ne tourne pas, lance-le", ["Atlas", "Nova"])
        self.assertEqual(self.ran, ["project_status"])

    def test_l_etape_garde_tous_ses_champs(self):
        move = {"action": "move", "value": "pdf", "dest": "Documents", "day": "hier", "all": True}
        self.assertEqual(loop.planned({"action": "move", "value": "pdf", "dest": "Documents", "all": True}, [move]), move)

    def test_condition(self):
        for said, yes in (("si Atlas tourne, arrête-le", True), ("lance Atlas s'il est arrêté", True), ("lance Atlas s'il te plaît", False),
                          ("lance Atlas si tu peux", False), ("lance Atlas aussi", False)):
            self.assertEqual(loop.conditional(said, [RUN]), yes, said)
        self.assertFalse(loop.conditional("dis-moi si Atlas tourne", [SEE]))


class Format(unittest.TestCase):
    """Ce que le modèle peut répondre pendant la boucle."""

    def offered(self, *args):
        return {form["properties"]["action"]["enum"][0]: form["properties"] for form in tools.choices(*args)["anyOf"]}

    def test_seulement_lire_le_plan_ou_finir(self):
        forms = self.offered([RUN], ["Atlas", "Nova"])
        self.assertEqual({n for n in forms if n != "finish" and not tools.TOOLS[n].reads}, {"run_project"})
        self.assertEqual(forms["run_project"]["target"], {"enum": ["Atlas"]})  # pas un autre projet

    def test_un_nouvel_essai_ne_change_que_le_lieu(self):
        form = self.offered([{"action": "move", "value": "pdf", "dest": "Documents"}], [], True)["move"]
        self.assertEqual(form["dest"], {"enum": ["Documents"]})
        self.assertEqual(form["source"], {"type": "string"})


class Garde(unittest.TestCase):
    def test_un_bruit_ne_touche_pas_tous_les_projets(self):
        pulls = [{"action": "git_pull", "target": n} for n in ("Atlas", "Nova")]
        self.assertTrue(brain.sprayed(pulls, "Ta poule."))
        self.assertFalse(brain.sprayed(pulls, "récupère les commits d'Atlas et de Nova"))
        self.assertFalse(brain.sprayed(pulls, "récupère tous les commits"))


class Reglages(unittest.TestCase):
    def test_l_exemple_n_est_jamais_modifie(self):
        before = config.EXAMPLE.read_text()
        with mock.patch.object(config, "USER", Path(tempfile.mkdtemp()) / "apollo/config.json"):
            cfg = config.load()
            self.assertEqual(cfg, json.loads(before))
            config.save({**cfg, "dock": ["lock"]})
            self.assertEqual(config.load()["dock"], ["lock"])
        self.assertEqual(config.EXAMPLE.read_text(), before)

    def test_chercher_dans_tous_les_dossiers(self):
        root = Path(tempfile.mkdtemp())
        for name in ("a", "b"):
            (root / name).mkdir()
        (root / "b/contrat-bail.pdf").touch()
        with mock.patch.object(commands, "folders", lambda: {"telechargements": root / "a", "documents": root / "b"}):
            self.assertEqual(commands.find_files({"query": "bail", "value": "", "source": ""}), (True, "contrat-bail.pdf dans b"))


if __name__ == "__main__":
    unittest.main()
