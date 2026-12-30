"""Un test par bug corrigé : python3 -m unittest discover tests"""
import datetime
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("XDG_DATA_HOME", tempfile.mkdtemp())
os.environ["APOLLO_DRY"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import actions
import agent
import collect
import commands
import control
import core
import ear
import extras
import journal
import local
import memory
import reflex
import ship

SERVER = "import socket,time\ns=socket.socket(); s.bind(('127.0.0.1',0)); s.listen(); print(s.getsockname()[1],flush=True); time.sleep(60)\n"


def steps(said):
    return [(s["action"], s.get("value")) for s in reflex.plan(said, ["Atlas"], memory.Memory()) or []]


class Serveurs(unittest.TestCase):
    def start(self, folder, name):
        script = folder / name
        script.write_text(SERVER)
        process = subprocess.Popen([sys.executable, str(script)], cwd=folder, stdout=subprocess.PIPE, text=True)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        self.addCleanup(process.stdout.close)
        return process, int(process.stdout.readline())

    def test_une_session_d_agent_n_est_pas_le_serveur(self):
        root = Path(tempfile.mkdtemp()).resolve()
        (root / "Atlas").mkdir()
        entry = local.entry("Atlas", "Atlas", "npm start")
        with mock.patch.object(local, "PROJECTS", root):
            session, taken = self.start(root / "Atlas", "claude")
            self.assertEqual(local.ports_of(entry, local.listening()), [])
            self.assertFalse(control.running(entry))
            self.assertIn(taken, [port for port, _ in local.listening()])  # le port reste compté comme pris
            server, port = self.start(root / "Atlas", "serveur.py")
            self.assertEqual(local.ports_of(entry, local.listening()), [port])
            self.assertTrue(control.stop(entry))
            self.assertIsNotNone(server.wait(2))
            self.assertIsNone(session.poll())

    def test_arreter_un_projet_arrete_ne_bloque_pas_la_suite(self):
        with mock.patch.dict(os.environ, {"APOLLO_DRY": ""}), mock.patch.object(control, "stop", lambda e: False), \
                mock.patch.object(local, "entries", lambda: [local.entry("Atlas", "Atlas", "npm start")]):
            ok, text = commands.stop_project({"target": "Atlas", "query": ""})
        self.assertEqual((ok, text), (True, "Atlas ne tourne pas"))


class Ordres(unittest.TestCase):
    def test_couper_et_remettre(self):
        self.assertEqual(steps("Coupe le son"), [("volume", "mute")])
        self.assertEqual(steps("Remets le son"), [("volume", "unmute")])
        self.assertEqual(steps("Mets pause"), [("media", "pause")])
        self.assertEqual(steps("Arrête la musique"), [("media", "pause")])
        self.assertEqual(steps("Relance la musique"), [("media", "play")])

    def test_rappel_demain(self):
        for said, value, text in (
                ("rappelle-moi demain à 9h d'appeler Paul", "+1 9:00", "appeler Paul"),
                ("rappelle-moi d'appeler Paul à 9h30 demain", "+1 9:30", "appeler Paul"),
                ("rappelle-moi après-demain à 18h de partir", "+2 18:00", "partir"),
                ("rappelle-moi demain soir à 8h de sortir", "+1 20:00", "sortir"),
                ("rappelle-moi à 15h de préparer la réunion de demain", "15:00", "préparer la réunion de demain")):
            step = reflex.plan(said, [], memory.Memory())[0]
            self.assertEqual((step["value"], step["query"]), (value, text), said)
        tomorrow = datetime.date.today() + datetime.timedelta(days=1)
        self.assertEqual(extras.when("+1 9:00"), datetime.datetime.combine(tomorrow, datetime.time(9)))

    def test_rappel_apres_la_veille(self):
        """L'échéance se juge à l'heure de l'horloge, pas au temps compté par GLib."""
        item = {"at": time.time() + 3600, "text": "x"}
        armed, rung = [], []
        with mock.patch.object(extras.GLib, "timeout_add_seconds", lambda s, f: armed.append((s, f))), \
                mock.patch.object(extras, "pending", lambda: [item]), mock.patch.object(extras, "save", lambda _: None), \
                mock.patch.object(extras.notice, "alarm", rung.append):
            extras.arm(item)
            self.assertLessEqual(armed[0][0], 15)
            armed[0][1]()
            self.assertEqual((rung, len(armed)), ([], 2))
            item["at"] = time.time() - 1  # au réveil, l'heure est passée
            armed[1][1]()
        self.assertEqual(rung, ["x"])


class Envoi(unittest.TestCase):
    def test_a_la_voix(self):
        def plan(said):
            return [(s["action"], s.get("target")) for s in reflex.plan(said, ["Atlas"], memory.Memory()) or []]

        for said in ("push Atlas", "Commit et push Atlas", "envoie Atlas sur GitHub", "fais un push de Atlas"):
            self.assertEqual(plan(said), [("git_push", "Atlas")], said)
        self.assertEqual(plan("envoie un message à Paul"), [])

    def test_le_script_commite_et_pousse(self):
        root = Path(tempfile.mkdtemp())
        (root / "bin").mkdir()
        for name, text in (("dialogue", "echo Message choisi"), ("notify-send", "exit 0")):
            (root / "bin" / name).write_text(f"#!/bin/sh\n{text}\n")
            (root / "bin" / name).chmod(0o755)
        env = {**os.environ, "PATH": f"{root}/bin:{os.environ['PATH']}", "XDG_CACHE_HOME": str(root / "cache"), "DISPLAY": ":0", "APOLLO_SHIP_DIALOG": str(root / "bin/dialogue"),
               "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}

        def git(where, *args):
            return subprocess.run(["git", "-C", str(where), *args], capture_output=True, text=True, env=env).stdout.strip()

        git(root, "init", "-q", "--bare", "distant.git")
        git(root, "clone", "-q", "distant.git", "projet")
        (root / "projet/a").write_text("a")
        script = Path(__file__).resolve().parents[1] / "cockpit/scripts/git-quick-ship.sh"
        done = subprocess.run([str(script), str(root / "projet")], capture_output=True, env=env, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(git(root / "distant.git", "rev-parse", "HEAD"), git(root / "projet", "rev-parse", "HEAD"))
        self.assertEqual(git(root / "distant.git", "log", "-1", "--format=%s"), "Message choisi")

    def test_message_propose(self):
        self.assertEqual(ship.fallback(["app/a.py"]), "Mise à jour : a.py")
        self.assertEqual(ship.fallback(["a", "b", "c", "d"]), "Mise à jour : a, b et 2 autres")
        self.assertEqual(ship.clean('\n"Corrige le son."\nbla'), "Corrige le son")

    def test_alerte_d_agent_cliquable(self):
        shown = []
        fake = type("C", (), {"agents": {("CLAUDE", "t"): "run"}, "open_agent": lambda self, a: shown.append(a["id"])})()
        with mock.patch.object(core.notice, "clickable", lambda title, detail, act: act()):
            core.Core.finished(fake, [{"app": "CLAUDE", "title": "t", "project": "p", "state": "wait", "id": "local_1"}])
        self.assertEqual(shown, ["local_1"])


class Reste(unittest.TestCase):
    def test_projet_cherche_ouvre_son_dossier(self):
        with mock.patch.object(actions, "repos", lambda: [{"id": "a", "name": "Atlas"}]), \
                mock.patch.object(actions.apps, "installed", dict):
            self.assertEqual(actions.search("atl")[0]["act"], "project.files")

    def test_categories_apres_un_commit(self):
        with mock.patch.object(collect, "script", lambda name: {"repos": [{"name": "x", "path": "/nulle/part"}]}):
            self.assertIn("category", collect.git_status()["repos"][0])

    def test_a_cote_n_entre_pas_dans_l_historique(self):
        journal.FILE.unlink(missing_ok=True)
        a = agent.Agent(None, None, lambda *x: None, lambda *x: [{"action": "lock"}])
        a.handle("quelque chose entendu à côté", [], following=True)
        self.assertFalse(journal.FILE.exists())

    def test_transcription_bloquee(self):
        engine = ear.Engine()
        stuck = subprocess.Popen(["sleep", "60"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.addCleanup(stuck.wait)
        self.addCleanup(stuck.stdout.close)
        self.addCleanup(stuck.stdin.close)
        engine.start = lambda: setattr(engine, "process", stuck)
        engine.later = lambda: None
        with mock.patch.object(ear, "PATIENCE", 0.2), self.assertRaises(RuntimeError):
            engine.text([b"\0\0"])
        self.assertIsNone(engine.process)


if __name__ == "__main__":
    unittest.main()
