"""La voix sans micro ni modèle : python3 -m unittest discover tests"""
import os
import queue
import sys
import tempfile
import threading
import unittest
from pathlib import Path

os.environ["XDG_DATA_HOME"] = tempfile.mkdtemp()  # l'historique des essais ne se mêle pas au vrai
os.environ["APOLLO_DRY"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import numpy as np

import agent
import ear
import local
import memory
import reflex
import tools
import voice
import wake

local.entries = lambda: [local.entry(n, n, "npm start") for n in ("Atlas", "Nova")]
wake.Wake.chime = staticmethod(lambda: None)
wake.locked = lambda: False
voice.brain.warm = lambda: None
wake.notice.pill = lambda *a: True

NAMES = ["Atlas", "Nova"]
TONE = (np.sin(np.arange(ear.CHUNK) / 3) * 6000).astype(np.int16).tobytes()
HUSH = bytes(ear.CHUNK * 2)


def actions(steps):
    return steps and [(s["action"], s.get("target", s.get("value"))) for s in steps]


class Reflexes(unittest.TestCase):
    def plan(self, said, mem=None):
        return actions(reflex.plan(said, NAMES, mem or memory.Memory()))

    def test_une_action(self):
        self.assertEqual(self.plan("Apollo, baisse le son."), [("volume", "down")])
        self.assertEqual(self.plan("Lance le simulateur de Atlas"), [("run_project", "Atlas")])
        self.assertEqual(self.plan("Coupe le Wi-Fi."), [("wifi", "off")])

    def test_enchainement(self):
        self.assertEqual(self.plan("Arrête Atlas, récupère les commits et relance."),
                         [("stop_project", "Atlas"), ("git_pull", "Atlas"), ("restart_project", "Atlas")])
        self.assertEqual(self.plan("Coupe le wifi puis verrouille l'ordi"), [("wifi", "off"), ("lock", None)])

    def test_une_partie_inconnue_laisse_tout_au_modele(self):
        self.assertIsNone(self.plan("Lance Atlas et dis-moi ce que tu en penses"))

    def test_tes_phrases_du_30(self):
        mem = memory.Memory()
        mem.done("lance Atlas", [{"action": "run_project", "target": "Atlas"}])
        self.assertEqual(self.plan("Non, arrête Atlas, récupère les comites puis relance.", mem),
                         [("stop_project", "Atlas"), ("git_pull", "Atlas"), ("restart_project", "Atlas")])
        self.assertEqual(self.plan("Et t'as relancé Atlas?", mem), [("answer", None)])
        self.assertEqual(self.plan("T'as bien poul?", mem), [("answer", None)])
        self.assertEqual(self.plan("Euh non, en fait ferme Atlas, poule d'abord puis relance Atlas.", mem),
                         [("stop_project", "Atlas"), ("git_pull", "Atlas"), ("restart_project", "Atlas")])
        self.assertEqual(self.plan("Est-ce que tu peux relancer Atlas ?", mem), [("restart_project", "Atlas")])
        self.assertTrue(reflex.addressed("Bon et là tu me lances Nova aussi", NAMES))
        self.assertFalse(reflex.addressed("et donc je lui ai dit hier que ça allait", NAMES))

    def test_le_dernier_projet(self):
        mem = memory.Memory()
        self.assertIsNone(self.plan("Arrête-le", mem))
        mem.done("lance Atlas", [{"action": "run_project", "target": "Atlas"}])
        self.assertEqual(self.plan("Arrête-le", mem), [("stop_project", "Atlas")])
        self.assertEqual(self.plan("récupère les commits", mem), [("git_pull", "Atlas")])

    def test_oui_ne_vaut_que_si_on_a_demande(self):
        mem = memory.Memory()
        self.assertIsNone(self.plan("oui", mem))
        mem.ask([{"action": "lock"}], "x")
        self.assertEqual(self.plan("oui", mem), [("yes", None)])


class Agent(unittest.TestCase):
    def setUp(self):
        self.ran, self.said, self.model = [], [], []
        self.fail = None
        self.agent = agent.Agent(self.run_step, lambda said, names: (True, "→ Antigravity"),
                                 lambda text, detail, tone: self.said.append(text),
                                 lambda said, names, context: [dict(s) for s in self.model])

    def run_step(self, step):
        self.ran.append(step["action"])
        return (step["action"] != self.fail, step["action"])

    def test_s_arrete_au_premier_echec(self):
        self.fail = "git_pull"
        ok, _ = self.agent.handle("arrête Atlas, récupère les commits et relance", NAMES)
        self.assertFalse(ok)
        self.assertEqual(self.ran, ["stop_project", "git_pull"])

    def test_confirmation(self):
        question = tools.TOOLS["trash"].confirm
        tools.TOOLS["trash"].confirm = lambda step: "3 fichiers → corbeille ?"
        self.addCleanup(setattr, tools.TOOLS["trash"], "confirm", question)
        self.model = [{"action": "trash", "value": "pdf", "all": True}]
        self.agent.handle("jette tous les pdf", NAMES)
        self.assertEqual(self.ran, [])
        self.agent.handle("oui", NAMES)
        self.assertEqual(self.ran, ["trash"])
        self.agent.handle("jette tous les pdf", NAMES)
        self.assertEqual(self.agent.handle("non", NAMES)[1], "Annulé")
        self.assertEqual(self.ran, ["trash"])

    def test_sans_apollo_rien_de_sensible(self):
        for action in ("agent", "trash", "unknown", "lock"):
            self.model = [{"action": action}]
            self.assertIsNone(self.agent.handle("quelque chose entendu", NAMES, following=True))
        self.assertEqual(self.ran, [])

    def test_deplace_puis_ouvre_le_meme(self):
        opened = []

        def run(step):
            if step["action"] == "move":
                step["file"] = "/tmp/a.pdf"
            opened.append(step.get("file"))
            return True, "ok"

        self.agent.run = run
        self.model = [{"action": "move", "value": "pdf", "dest": "Documents"}, {"action": "open_file", "value": "document"}]
        self.agent.handle("déplace le dernier PDF dans Documents et ouvre le", NAMES)
        self.assertEqual(opened, ["/tmp/a.pdf", "/tmp/a.pdf"])

    def test_tous_veut_dire_tous(self):
        self.assertTrue(agent.brain.check({"action": "trash"}, "jette toutes les captures")["all"])
        self.assertFalse(agent.brain.check({"action": "trash", "all": True}, "jette la capture")["all"])

    def test_question_sur_ce_qui_a_ete_fait(self):
        import answers
        import journal
        journal.FILE.unlink(missing_ok=True)
        self.assertIn("pas fait de pull", answers.deed("T'as bien pull ?"))
        journal.add("x", ordre=[{"action": "git_pull"}], ok=True, reponse="↓ Atlas : rien de nouveau")
        self.assertTrue(answers.deed("T'as bien pull ?").startswith("Oui, à l'instant : ↓ Atlas"))

    def test_poule_veut_dire_pull(self):
        import answers
        import journal
        self.assertEqual(reflex.heard("Lance Cloud"), "Lance Claude")
        self.assertEqual(reflex.heard("lance Claude Code"), "lance Claude Code")
        for said in ("poule", "Poulé", "pool"):
            self.assertEqual(reflex.heard(said).lower(), "pull")
        mem = memory.Memory()
        self.assertEqual(actions(reflex.plan("Non en fait ferme Atlas poule puis relance", NAMES, mem)),
                         [("stop_project", "Atlas"), ("git_pull", "Atlas"), ("restart_project", "Atlas")])
        journal.FILE.unlink(missing_ok=True)
        journal.add("x", ordre=[{"action": "stop_project"}, {"action": "git_pull"}], ok=True,
                    reponse="■ Atlas · ↓ Atlas : rien de nouveau")
        self.assertEqual(answers.deed("T'es sûr que t'as bien poule ?"), "Oui, à l'instant : ↓ Atlas : rien de nouveau")

    def test_services(self):
        mem = memory.Memory()
        def one(said):
            steps = reflex.plan(said, NAMES, mem)
            return steps and (steps[0]["action"], steps[0].get("value") or steps[0].get("target") or steps[0].get("query"))
        self.assertEqual(one("Minuteur 10 minutes"), ("remind", "600"))
        self.assertEqual(one("Rappelle-moi dans 20 minutes d'appeler Paul"), ("remind", "1200"))
        self.assertEqual(reflex.plan("Rappelle-moi dans 20 minutes d'appeler Paul", NAMES, mem)[0]["query"], "appeler Paul")
        self.assertEqual(one("Rappelle-moi à 15h30 la réunion"), ("remind", "15:30"))
        self.assertEqual(one("Combien font 15 fois 240 ?"), ("calculate", "15 * 240"))
        self.assertEqual(one("20 % de 350"), ("calculate", "20 /100* 350"))
        self.assertEqual(one("Qu'est-ce que tu sais faire ?")[0], "help")
        self.assertEqual(one("Ouvre Gmail"), ("open_site", "gmail"))
        self.assertEqual(one("Cherche météo Tokyo sur internet"), ("search", "météo Tokyo"))
        self.assertEqual(one("État de Atlas"), ("repo_state", "Atlas"))
        self.assertEqual(one("répète")[0], "repeat")

    def test_calcul(self):
        import extras
        self.assertEqual(extras.calculate({"value": "15 * 240"}), (True, "= 3 600"))
        self.assertEqual(extras.calculate({"value": "20 /100* 350"}), (True, "= 70"))
        self.assertFalse(extras.calculate({"value": "__import__('os')"})[0])

    def test_encore(self):
        self.agent.handle("baisse le son", NAMES)
        self.agent.handle("encore", NAMES)
        self.assertEqual(self.ran, ["volume", "volume"])


class Scripted:
    def __init__(self, *texts):
        self.texts = list(texts)

    def text(self, frames):
        return self.texts.pop(0) if len(self.texts) > 1 else self.texts[0]


def blocks(*parts):
    sound = queue.Queue()
    for loud, count in parts:
        for _ in range(count):
            sound.put(TONE if loud else HUSH)
    sound.put(None)
    return sound


class Listening(unittest.TestCase):
    def dictate(self, sound, engine, prelude=()):
        acted, shown, done = [], [], threading.Event()
        v = voice.Voice(lambda d: shown.append(d["state"]), lambda said, names, steps, *_: (acted.append((said, actions(steps))), done.set()),
                        lambda: None, engine, None, memory.Memory())
        v.stop, v.cancelled = threading.Event(), threading.Event()
        try:
            v.dictate(v.stop, v.cancelled, sound, list(prelude), [100.0], NAMES)
        except RuntimeError:
            pass
        done.wait(0.5)
        return acted

    def test_ordre_court_sans_termine(self):
        acted = self.dictate(blocks((0, 5), (1, 8), (0, 30)), Scripted("Baisse le son."))
        self.assertEqual(acted, [("Baisse le son.", [("volume", "down")])])

    def test_parole_a_cote_abandonnee(self):
        self.assertEqual(self.dictate(blocks((0, 5), (1, 10), (0, 700)), Scripted("Bon alors je disais")), [])

    def watch(self, sound, text, follow=False):
        woken, acted, stop = [], [], threading.Event()
        w = wake.Wake(lambda d: None, lambda: False, lambda frames, levels: (woken.append(frames), stop.set()),
                      lambda s, n, steps, following, closing: (acted.append(actions(steps)), stop.set()), Scripted(text), None, memory.Memory())
        if follow:
            w.until = __import__("time").time() + 20
        try:
            w.watch(stop, sound)
        except RuntimeError:
            pass
        return bool(woken), acted

    def test_reveil(self):
        self.assertEqual(self.watch(blocks((0, 10), (1, 30), (0, 10)), "Apollo, baisse"), (True, []))
        self.assertEqual(self.watch(blocks((0, 10), (1, 60), (0, 20)), "Bon alors on va voir"), (False, []))

    def test_enchaine_sans_apollo(self):
        self.assertEqual(self.watch(blocks((0, 10), (1, 8), (0, 20)), "Monte le son.", follow=True), (False, [[("volume", "up")]]))
        self.assertEqual(self.watch(blocks((0, 10), (1, 8), (0, 20)), "Monte le son."), (False, []))


class Noise(unittest.TestCase):
    def test_bruit_continu(self):
        acted = []
        w = wake.Wake(lambda d: None, lambda: False, None, lambda s, n, steps, following, closing: acted.append(actions(steps)),
                      Scripted("Monte le son."), None, memory.Memory())
        w.until = __import__("time").time() + 20
        try:
            w.watch(threading.Event(), blocks((0, 10), (1, 200)))
        except RuntimeError:
            pass
        self.assertEqual(acted[:1], [[("volume", "up")]])


class OneMic(unittest.TestCase):
    def test_partage(self):
        mic = ear.Mic(["cat", "/dev/zero"])
        first = mic.acquire()
        process = mic.process
        self.assertIs(mic.acquire(), first)
        self.assertIs(mic.process, process)
        mic.release()
        self.assertIsNone(process.poll())
        mic.release()
        self.assertIsNotNone(process.poll())


if __name__ == "__main__":
    unittest.main()
