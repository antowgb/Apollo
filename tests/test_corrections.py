"""One test per fixed bug: python3 -m unittest discover tests"""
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
sys.path.append(str(Path(__file__).resolve().parents[1] / "cockpit/scripts"))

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
import stats

SERVER = "import socket,time\ns=socket.socket(); s.bind(('127.0.0.1',0)); s.listen(); print(s.getsockname()[1],flush=True); time.sleep(60)\n"


def steps(said):
    return [(s["action"], s.get("value")) for s in reflex.plan(said, ["Atlas"], memory.Memory()) or []]


class Servers(unittest.TestCase):
    def start(self, folder, name):
        script = folder / name
        script.write_text(SERVER)
        process = subprocess.Popen([sys.executable, str(script)], cwd=folder, stdout=subprocess.PIPE, text=True)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        self.addCleanup(process.stdout.close)
        return process, int(process.stdout.readline())

    def test_an_agent_session_is_not_the_server(self):
        root = Path(tempfile.mkdtemp()).resolve()
        (root / "Atlas").mkdir()
        entry = local.entry("Atlas", "Atlas", "npm start")
        with mock.patch.object(local, "PROJECTS", root):
            session, taken = self.start(root / "Atlas", "claude")
            self.assertEqual(local.ports_of(entry, local.listening()), [])
            self.assertFalse(control.running(entry))
            self.assertIn(taken, [port for port, _ in local.listening()])  # the port still counts as taken
            server, port = self.start(root / "Atlas", "serveur.py")
            self.assertEqual(local.ports_of(entry, local.listening()), [port])
            self.assertTrue(control.stop(entry))
            self.assertIsNotNone(server.wait(2))
            self.assertIsNone(session.poll())

    def test_stopping_a_stopped_project_does_not_block_the_rest(self):
        with mock.patch.dict(os.environ, {"APOLLO_DRY": ""}), mock.patch.object(control, "stop", lambda e: False), \
                mock.patch.object(local, "entries", lambda: [local.entry("Atlas", "Atlas", "npm start")]):
            ok, text = commands.stop_project({"target": "Atlas", "query": ""})
        self.assertEqual((ok, text), (True, "Atlas is not running"))


class Orders(unittest.TestCase):
    def test_mute_and_restore(self):
        self.assertEqual(steps("Coupe le son"), [("volume", "mute")])
        self.assertEqual(steps("Remets le son"), [("volume", "unmute")])
        self.assertEqual(steps("Mets pause"), [("media", "pause")])
        self.assertEqual(steps("Arrête la musique"), [("media", "pause")])
        self.assertEqual(steps("Relance la musique"), [("media", "play")])
        self.assertEqual(steps("Mute"), [("volume", "mute")])
        self.assertEqual(steps("Turn the sound back on"), [("volume", "unmute")])
        self.assertEqual(steps("Stop the music"), [("media", "pause")])
        self.assertEqual(steps("Resume the music"), [("media", "play")])

    def test_reminder_tomorrow(self):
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

    def test_reminder_after_suspend(self):
        """The deadline is judged by the clock, not by the time counted by GLib."""
        item = {"at": time.time() + 3600, "text": "x"}
        armed, rung = [], []
        with mock.patch.object(extras.GLib, "timeout_add_seconds", lambda s, f: armed.append((s, f))), \
                mock.patch.object(extras, "pending", lambda: [item]), mock.patch.object(extras, "save", lambda _: None), \
                mock.patch.object(extras.notice, "alarm", rung.append):
            extras.arm(item)
            self.assertLessEqual(armed[0][0], 15)
            armed[0][1]()
            self.assertEqual((rung, len(armed)), ([], 2))
            item["at"] = time.time() - 1  # on wake-up, the time has passed
            armed[1][1]()
        self.assertEqual(rung, ["x"])


class Push(unittest.TestCase):
    def test_by_voice(self):
        def plan(said):
            return [(s["action"], s.get("target")) for s in reflex.plan(said, ["Atlas"], memory.Memory()) or []]

        for said in ("push Atlas", "Commit et push Atlas", "envoie Atlas sur GitHub", "fais un push de Atlas",
                     "commit and push Atlas", "send Atlas to GitHub", "do a push of Atlas"):
            self.assertEqual(plan(said), [("git_push", "Atlas")], said)
        self.assertEqual(plan("envoie un message à Paul"), [])
        self.assertEqual(plan("send a message to Paul"), [])

    def test_the_script_commits_and_pushes(self):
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

    def test_suggested_message(self):
        self.assertEqual(ship.fallback(["app/a.py"]), "Update: a.py")
        self.assertEqual(ship.fallback(["a", "b", "c", "d"]), "Update: a, b and 2 others")
        self.assertEqual(ship.clean('\n"Corrige le son."\nbla'), "Corrige le son")

    def test_clickable_agent_alert(self):
        shown = []
        fake = type("C", (), {"agents": {("CLAUDE", "t"): "run"}, "open_agent": lambda self, a: shown.append(a["id"])})()
        with mock.patch.object(core.notice, "clickable", lambda title, detail, act: act()):
            core.Core.finished(fake, [{"app": "CLAUDE", "title": "t", "project": "p", "state": "wait", "id": "local_1"}])
        self.assertEqual(shown, ["local_1"])


class Others(unittest.TestCase):
    def test_a_searched_project_opens_its_folder(self):
        with mock.patch.object(actions, "repos", lambda: [{"id": "a", "name": "Atlas"}]), \
                mock.patch.object(actions.apps, "installed", dict):
            self.assertEqual(actions.search("atl")[0]["act"], "project.files")

    def test_categories_after_a_commit(self):
        with mock.patch.object(collect, "script", lambda name: {"repos": [{"name": "x", "path": "/nulle/part"}]}):
            self.assertIn("category", collect.git_status()["repos"][0])

    def test_overheard_talk_stays_out_of_history(self):
        journal.FILE.unlink(missing_ok=True)
        a = agent.Agent(None, None, lambda *x: None, lambda *x: [{"action": "lock"}])
        a.handle("something overheard nearby", [], following=True)
        self.assertFalse(journal.FILE.exists())

    def test_stuck_transcription(self):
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

    def test_misheard_project_name(self):
        entries = [local.entry("Harbor", "Harbor", "npm start"), local.entry("Lumen", "Lumen", "npm run dev")]
        repos = [{"id": "h", "name": "Harbor", "path": "/tmp/Harbor"}, {"id": "l", "name": "Lumen", "path": "/tmp/Lumen"}]
        folders = {"Harbor": "/tmp/Harbor", "Lumen": "/tmp/Lumen"}
        git_out = type("P", (), {"stdout": "## main\n"})()
        with mock.patch.object(local, "entries", lambda: entries), \
                mock.patch.object(commands.actions, "repos", lambda: repos), \
                mock.patch.object(commands.agents, "projects", lambda: folders), \
                mock.patch.object(commands.actions, "project", lambda kind, rid: (True, f"DRY {kind} {rid}")), \
                mock.patch.object(commands.actions, "open_uri", lambda path, label: (True, f"DRY open {label}")), \
                mock.patch.object(extras.subprocess, "run", lambda *a, **kw: git_out):
            self.assertEqual(commands.project("Arbor")["name"], "Harbor")
            self.assertEqual(commands.project("Lumène")["name"], "Lumen")
            self.assertEqual(commands.run_project({"target": "Arbor", "query": ""}), (True, "DRY start Harbor: npm start"))
            self.assertEqual(commands.stop_project({"target": "Arbor", "query": ""}), (True, "DRY stop Harbor"))
            self.assertEqual(commands.open_project({"target": "Arbor", "query": "", "value": ""}), (True, "DRY open Harbor"))
            self.assertEqual(commands.git_pull({"target": "Arbor", "query": ""}), (True, "DRY pull h"))
            self.assertEqual(commands.git_push({"target": "Lumène", "query": ""}), (True, "DRY ship l"))
            self.assertEqual(extras.repo_state({"target": "Arbor", "query": ""}), (True, "Harbor: clean"))
            for bad in ("foo", "Unknown", ""):
                self.assertIsNone(commands.project(bad))
                self.assertIsNone(commands.repo(bad))
                self.assertFalse(commands.run_project({"target": bad, "query": ""})[0])
                self.assertFalse(extras.repo_state({"target": bad, "query": ""})[0])


class Stats(unittest.TestCase):
    def test_sales_ends_on_last_published_day(self):
        today = datetime.date.today()
        unpublished = {today - datetime.timedelta(days=1), today - datetime.timedelta(days=2)}
        zero_day = today - datetime.timedelta(days=5)

        def fake_report(_token, _vendor, day):
            if day in unpublished or day == zero_day:
                return None
            return [["nova", 10, 5.0, "EUR"]]

        store = {"Nova": {"name": "Nova"}}
        with mock.patch.object(stats, "report", side_effect=fake_report):
            res = stats.sales("tok", "v", store, {"nova": "Nova"})
        self.assertEqual(len(res["daily"]), 14)
        self.assertEqual(len(res["days"]), 14)
        self.assertEqual(res["to"], str(today - datetime.timedelta(days=3)))
        self.assertEqual(res["from"], str(today - datetime.timedelta(days=9)))
        self.assertGreater(res["daily"][-1], 0)
        self.assertEqual(res["daily"][res["days"].index(str(zero_day))], 0)
        self.assertEqual(res["week"], sum(res["daily"][-7:]))
        self.assertEqual(res["before"], sum(res["daily"][:-7]))
        self.assertEqual(store["Nova"]["downloads"], res["week"])

    def test_sales_without_published_reports_returns_none(self):
        with mock.patch.object(stats, "report", return_value=None):
            self.assertIsNone(stats.sales("tok", "v", {"Nova": {"name": "Nova"}}, {"nova": "Nova"}))

    def test_analytics_downloads_matches_apple_casing(self):
        import gzip
        import io

        tsv = ("Date\tDownload Type\tCounts\n"
               "2026-12-30\tFirst-time download\t4\n"
               "2026-12-30\tFirst-time download\t3\n"
               "2026-12-30\tAuto-update\t19\n"
               "2026-12-31\tRestore\t2\n"
               "2026-12-31\tFirst-time download\t5\n")
        gz = gzip.compress(tsv.encode("utf-8"))

        class FakeResp:
            def __enter__(self):
                return io.BytesIO(gz)

            def __exit__(self, *a):
                return False

        tmp = tempfile.mkdtemp()
        segs = [{"attributes": {"url": "https://example.invalid/seg.gz"}}]
        with mock.patch.object(stats, "CACHE", tmp), \
                mock.patch.object(stats, "pages", return_value=segs), \
                mock.patch.object(stats.urllib.request, "urlopen", lambda *a, **kw: FakeResp()):
            got = stats.segment_rows("tok", "inst1", "Download Type", "First-time download")
            self.assertEqual(got, {"2026-12-30": 7, "2026-12-31": 5})
            self.assertTrue((Path(tmp) / "analytics/inst1-first-time-download.json").is_file())
            self.assertEqual(stats.segment_rows("tok", "inst1", "Download Type", "First-time Download"), got)


class Assistant(unittest.TestCase):
    def test_facts_include_dashboard_data(self):
        import answers

        data = {
            "git": {"repos": [{"id": "r1", "name": "Apollo"}], "attention": [{"name": "Apollo"}]},
            "remote": {"prs": {"r1": [{"number": 12, "title": "Fix chart"}]}},
            "state": {
                "failed": [{"workflow": "tests"}],
                "quota": {"models": [{"name": "Main", "left": 72}]},
                "agents": [{"app": "CLAUDE", "project": "Apollo", "label": "running"}],
            },
            "sys": {"battery": {"pct": 85}},
            "disk": {"free_gb": 120},
            "stats": {
                "sales": {"from": "2026-12-25", "to": "2026-12-31", "week": 37, "before": 52},
                "apps": [{"name": "Vitae", "impressions": 719, "installs": 27, "conversion": 3.8, "rating": 4.9, "reviews": 12}],
            },
        }
        reminders = [{"at": time.time() + 600, "text": "Call Paul"}]
        with mock.patch.object(answers.local, "entries", return_value=[]), \
                mock.patch.object(answers.extras, "pending", return_value=reminders):
            text = answers.facts(data)
        for expected in ("Failing CI builds: tests", "Antigravity quota: Main 72%",
                         "Open PRs: Apollo #12 Fix chart", "App Store sales (2026-12-25 to 2026-12-31): 37 downloads",
                         "App Vitae: 719 impr, 27 installs, 3.8% conv, 4.9★ (12)", "Pending reminders:", "Call Paul"):
            self.assertIn(expected, text)

    def test_reflex_notes_session_project_and_custom_sites(self):
        mem = memory.Memory()
        note_fr = reflex.plan("Note que le béton romain durcit dans l'eau.", ["Atlas"], mem)
        self.assertEqual(note_fr, [{"action": "take_note", "query": "le béton romain durcit dans l'eau", "hold": True}])
        note_en = reflex.plan("Take a note: check the cache TTL", ["Atlas"], mem)
        self.assertEqual(note_en, [{"action": "take_note", "query": "check the cache TTL", "hold": True}])
        self.assertEqual(reflex.plan("Démarre ma journée", ["Atlas"], mem), [{"action": "start_session"}])
        self.assertEqual(reflex.plan("Start my day", ["Atlas"], mem), [{"action": "start_session"}])
        self.assertEqual(reflex.plan("Ouvre Atlas sur GitHub", ["Atlas"], mem),
                         [{"action": "open_project", "target": "Atlas", "value": "github"}])
        self.assertEqual(reflex.plan("Open Claude in Atlas", ["Atlas"], mem),
                         [{"action": "open_project", "target": "Atlas", "value": "claude"}])
        with mock.patch.object(reflex.config, "load", return_value={"links": {"Linear": {"url": "https://linear.app"}}}):
            self.assertEqual(reflex.plan("Open Linear", ["Atlas"], mem), [{"action": "open_site", "target": "Linear"}])

    def test_take_note_and_session_and_project_actions(self):
        import notes

        tmp = Path(tempfile.mkdtemp())
        cfg = {**notes.DEFAULTS, "dir": tmp}
        with mock.patch.dict(os.environ, {"APOLLO_DRY": ""}), \
                mock.patch.object(notes, "settings", return_value=cfg), \
                mock.patch.object(notes, "file") as mocked_file:
            self.assertFalse(extras.take_note({"query": "  "})[0])
            ok, msg = extras.take_note({"query": "Roman concrete lasts"})
        self.assertEqual((ok, msg), (True, "✓ Note saved"))
        inbox = list((tmp / "Inbox").glob("*.md"))
        self.assertEqual(len(inbox), 1)
        self.assertIn("Roman concrete lasts", inbox[0].read_text())
        mocked_file.assert_called_once()

        with mock.patch.object(commands.agents, "projects", return_value={"Harbor": "/tmp/Harbor"}), \
                mock.patch.object(commands.actions, "repos", return_value=[{"id": "h", "name": "Harbor", "path": "/tmp/Harbor"}]), \
                mock.patch.object(commands.actions, "claude", return_value=(True, "DRY claude")) as mocked_claude, \
                mock.patch.object(commands.actions, "project", return_value=(True, "DRY github")) as mocked_proj, \
                mock.patch.object(commands.actions, "session", return_value=(True, "DRY session")) as mocked_sess:
            self.assertEqual(commands.open_project({"target": "Harbor", "query": "", "value": "claude"}), (True, "DRY claude"))
            self.assertEqual(commands.open_project({"target": "Harbor", "query": "", "value": "github"}), (True, "DRY github"))
            self.assertEqual(commands.start_session({}), (True, "DRY session"))
        mocked_claude.assert_called_once()
        mocked_proj.assert_called_once_with("github", "h")
        mocked_sess.assert_called_once()

        with mock.patch.object(extras.config, "load", return_value={"links": {"Linear": {"url": "https://linear.app", "titles": ["Linear"]}}}), \
                mock.patch.object(extras.actions, "web", return_value=(True, "✓ Linear")) as mocked_web:
            self.assertEqual(extras.open_site({"target": "Linear"}), (True, "✓ Linear"))
        mocked_web.assert_called_once_with("https://linear.app", "✓ Linear", ("Linear",))


if __name__ == "__main__":
    unittest.main()
