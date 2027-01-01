"""The agent loop without a model: the decisions are written in advance."""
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


class Loop(unittest.TestCase):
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

    def test_looks_before_acting(self):
        a = self.agent([RUN], [SEE, RUN])
        self.assertTrue(a.handle("si Atlas ne tourne pas, lance-le", ["Atlas"])[0])
        self.assertEqual(self.ran, ["project_status", "run_project"])
        self.assertEqual(self.offered[0], [])  # nothing but looking on the first turn

    def test_false_condition(self):
        a = self.agent([RUN], [SEE, None], {"project_status": (True, "Atlas tourne")})
        self.assertEqual(a.handle("si Atlas ne tourne pas, lance-le", ["Atlas"]), (True, "Atlas tourne"))
        self.assertEqual(self.ran, ["project_status"])

    def test_does_not_go_round_in_circles(self):
        a = self.agent([RUN], [SEE] * 20)
        a.handle("si Atlas ne tourne pas, lance-le", ["Atlas"])
        self.assertEqual(self.ran, ["project_status"])

    def test_bounded_number_of_turns(self):
        looks = [{"action": "find_files", "query": str(i)} for i in range(50)]
        a = self.agent([RUN], looks)
        a.handle("si Atlas ne tourne pas, lance-le", ["Atlas"])
        self.assertEqual(len(self.ran), loop.ROUNDS)

    def test_a_failure_stops(self):
        a = self.agent([RUN, {"action": "lock"}], [SEE, RUN, {"action": "lock"}], {"run_project": (False, "port taken")})
        self.assertFalse(a.handle("si Atlas ne tourne pas, lance-le et verrouille", ["Atlas"])[0])
        self.assertNotIn("lock", self.ran)

    def test_the_trash_always_asks(self):
        trash = {"action": "trash", "value": "pdf", "all": True}
        with mock.patch.object(tools.TOOLS["trash"], "confirm", lambda step: "3 files → trash?"):
            a = self.agent([trash], [{"action": "info", "value": "disque"}, trash])
            self.assertIn("trash?", a.handle("si le disque est plein, jette tous les pdf", [])[1])
            self.assertEqual(self.ran, ["info"])
            a.handle("oui", [])
        self.assertEqual(self.ran, ["info", "trash"])

    def test_no_condition_no_loop(self):
        a = self.agent([RUN], [])
        a.handle("Atlas, il me le faut", ["Atlas"])
        self.assertEqual((self.ran, self.offered), (["run_project"], []))

    def test_file_searched_elsewhere(self):
        tries = iter([(False, "No file found in Téléchargements"), (True, "✓ bail.pdf")])
        ask = {"action": "open_file", "value": "", "query": "bail"}
        a = self.agent([ask], [{"action": "find_files", "query": "bail"}, {**ask, "source": "Documents"}])
        ran = a.run
        a.run = lambda step: (ran(step), next(tries))[1] if step["action"] == "open_file" else ran(step)
        self.assertEqual(a.handle("montre voir le bail", []), (True, "✓ bail.pdf"))
        self.assertEqual(self.ran, ["open_file", "find_files", "open_file"])

    def test_nothing_outside_the_plan(self):
        a = self.agent([RUN], [SEE, {"action": "run_project", "target": "Nova"}])
        a.handle("si Atlas ne tourne pas, lance-le", ["Atlas", "Nova"])
        self.assertEqual(self.ran, ["project_status"])

    def test_the_step_keeps_all_its_fields(self):
        move = {"action": "move", "value": "pdf", "dest": "Documents", "day": "hier", "all": True}
        self.assertEqual(loop.planned({"action": "move", "value": "pdf", "dest": "Documents", "all": True}, [move]), move)

    def test_condition(self):
        for said, yes in (("si Atlas tourne, arrête-le", True), ("lance Atlas s'il est arrêté", True), ("lance Atlas s'il te plaît", False),
                          ("lance Atlas si tu peux", False), ("lance Atlas aussi", False),
                          ("if Atlas is running, stop it", True), ("start Atlas unless it is running", True),
                          ("start Atlas if you can", False), ("start Atlas if it's ok", False), ("start Atlas too", False)):
            self.assertEqual(loop.conditional(said, [RUN]), yes, said)
        self.assertFalse(loop.conditional("dis-moi si Atlas tourne", [SEE]))
        self.assertFalse(loop.conditional("tell me if Atlas is running", [SEE]))


class Format(unittest.TestCase):
    """What the model may answer during the loop."""

    def offered(self, *args):
        return {form["properties"]["action"]["enum"][0]: form["properties"] for form in tools.choices(*args)["anyOf"]}

    def test_only_read_the_plan_or_finish(self):
        forms = self.offered([RUN], ["Atlas", "Nova"])
        self.assertEqual({n for n in forms if n != "finish" and not tools.TOOLS[n].reads}, {"run_project"})
        self.assertEqual(forms["run_project"]["target"], {"enum": ["Atlas"]})  # not another project

    def test_a_retry_only_changes_the_place(self):
        form = self.offered([{"action": "move", "value": "pdf", "dest": "Documents"}], [], True)["move"]
        self.assertEqual(form["dest"], {"enum": ["Documents"]})
        self.assertEqual(form["source"], {"type": "string"})


class Guard(unittest.TestCase):
    def test_noise_does_not_touch_every_project(self):
        pulls = [{"action": "git_pull", "target": n} for n in ("Atlas", "Nova")]
        self.assertTrue(brain.sprayed(pulls, "Ta poule."))
        self.assertFalse(brain.sprayed(pulls, "récupère les commits d'Atlas et de Nova"))
        self.assertFalse(brain.sprayed(pulls, "récupère tous les commits"))
        self.assertFalse(brain.sprayed(pulls, "pull everything"))


class Settings(unittest.TestCase):
    def test_the_example_is_never_modified(self):
        before = config.EXAMPLE.read_text()
        with mock.patch.object(config, "USER", Path(tempfile.mkdtemp()) / "apollo/config.json"):
            cfg = config.load()
            self.assertEqual(cfg, json.loads(before))
            config.save({**cfg, "dock": ["lock"]})
            self.assertEqual(config.load()["dock"], ["lock"])
        self.assertEqual(config.EXAMPLE.read_text(), before)

    def test_search_in_all_folders(self):
        root = Path(tempfile.mkdtemp())
        for name in ("a", "b"):
            (root / name).mkdir()
        (root / "b/contrat-bail.pdf").touch()
        with mock.patch.object(commands, "folders", lambda: {"telechargements": root / "a", "documents": root / "b"}):
            self.assertEqual(commands.find_files({"query": "bail", "value": "", "source": ""}), (True, "contrat-bail.pdf in b"))
        self.assertEqual(commands.folder("my Downloads folder"), commands.folder("Téléchargements"))


if __name__ == "__main__":
    unittest.main()
