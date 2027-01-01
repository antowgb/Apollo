"""Voice without a microphone or a model: python3 -m unittest discover tests"""
import os
import queue
import sys
import tempfile
import threading
import unittest
from pathlib import Path

os.environ["XDG_DATA_HOME"] = tempfile.mkdtemp()  # test history stays out of the real one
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

    def test_one_action(self):
        self.assertEqual(self.plan("Apollo, baisse le son."), [("volume", "down")])
        self.assertEqual(self.plan("Lance le simulateur de Atlas"), [("run_project", "Atlas")])
        self.assertEqual(self.plan("Coupe le Wi-Fi."), [("wifi", "off")])

    def test_chain(self):
        self.assertEqual(self.plan("Arrête Atlas, récupère les commits et relance."),
                         [("stop_project", "Atlas"), ("git_pull", "Atlas"), ("restart_project", "Atlas")])
        self.assertEqual(self.plan("Coupe le wifi puis verrouille l'ordi"), [("wifi", "off"), ("lock", None)])

    def test_one_unknown_part_leaves_everything_to_the_model(self):
        self.assertIsNone(self.plan("Lance Atlas et dis-moi ce que tu en penses"))
        self.assertIsNone(self.plan("Start Atlas and tell me what you think of it"))

    def test_sentences_said_on_the_30th(self):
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

    def test_the_last_project(self):
        mem = memory.Memory()
        self.assertIsNone(self.plan("Arrête-le", mem))
        mem.done("lance Atlas", [{"action": "run_project", "target": "Atlas"}])
        self.assertEqual(self.plan("Arrête-le", mem), [("stop_project", "Atlas")])
        self.assertEqual(self.plan("récupère les commits", mem), [("git_pull", "Atlas")])

    def test_yes_only_counts_if_something_was_asked(self):
        mem = memory.Memory()
        self.assertIsNone(self.plan("oui", mem))
        mem.ask([{"action": "lock"}], "x")
        self.assertEqual(self.plan("oui", mem), [("yes", None)])
        for said, action in (("yes", "yes"), ("Go ahead.", "yes"), ("yes please", "yes"), ("no thanks", "no"), ("never mind", "no"),
                             ("cancel", "no"), ("non merci", "no")):
            self.assertEqual(self.plan(said, mem), [(action, None)], said)


class English(unittest.TestCase):
    """The same orders said in English, and the same strictness: the whole sentence or nothing."""

    def one(self, said, mem=None):
        steps = reflex.plan(said, NAMES, mem or memory.Memory())
        return steps and [(s["action"], s.get("target") or s.get("value") or s.get("query") or s.get("dest")) for s in steps]

    def test_orders(self):
        for said, expected in (
                ("Apollo, turn the volume down.", ("volume", "down")), ("Hey Apollo, louder", ("volume", "up")),
                ("mute the sound", ("volume", "mute")), ("unmute", ("volume", "unmute")), ("set the volume to 40", ("volume", "40")),
                ("turn up the brightness", ("brightness", "up")), ("pause the music", ("media", "pause")),
                ("play the music", ("media", "play")), ("next song", ("media", "next")), ("previous track", ("media", "previous")),
                ("turn off the Wi-Fi", ("wifi", "off")), ("turn bluetooth on", ("bluetooth", "on")),
                ("lock the screen", ("lock", None)), ("take a screenshot", ("screenshot", None)), ("What time is it?", ("info", "heure")),
                ("how much battery is left?", ("info", "batterie")), ("disk space", ("info", "disque")),
                ("can you start Atlas please", ("run_project", "Atlas")), ("run Atlas locally", ("run_project", "Atlas")),
                ("start the Nova server", ("run_project", "Nova")), ("open the Nova folder", ("open_project", "Nova")),
                ("open a terminal in Atlas", ("open_project", "Atlas")), ("stop Atlas", ("stop_project", "Atlas")),
                ("shut down the Atlas server", ("stop_project", "Atlas")), ("stop all servers", ("stop_project", "tout")),
                ("restart Nova", ("restart_project", "Nova")), ("pull the latest commits from Nova", ("git_pull", "Nova")),
                ("update Atlas", ("git_pull", "Atlas")), ("push Atlas", ("git_push", "Atlas")),
                ("send Atlas to GitHub", ("git_push", "Atlas")), ("open Downloads", ("open_folder", "telechargements")),
                ("open my Pictures folder", ("open_folder", "images")), ("open Gmail", ("open_site", "gmail")),
                ("open my calendar", ("open_site", "agenda")), ("what can you do?", ("help", None)),
                ("search for Tokyo weather on the internet", ("search", "Tokyo weather")), ("status of Atlas", ("repo_state", "Atlas")),
                ("say that again", ("repeat", None)), ("undo", ("undo", None))):
            self.assertEqual(self.one(said), [expected], said)

    def test_move(self):
        step = reflex.plan("move the last PDF from my downloads to Documents", NAMES, memory.Memory())[0]
        self.assertEqual((step["action"], step["value"], step["source"], step["dest"], step["all"]),
                         ("move", "pdf", "telechargements", "documents", False))
        self.assertTrue(reflex.plan("put all the photos in Pictures", NAMES, memory.Memory())[0]["all"])

    def test_chain(self):
        self.assertEqual(self.one("Stop Atlas, pull the commits and restart it."),
                         [("stop_project", "Atlas"), ("git_pull", "Atlas"), ("restart_project", "Atlas")])
        self.assertEqual(self.one("Turn off the wifi then lock the computer"), [("wifi", "off"), ("lock", None)])
        self.assertEqual(self.one("commit and push Atlas"), [("git_push", "Atlas")])

    def test_the_last_project(self):
        mem = memory.Memory()
        self.assertIsNone(self.one("stop it", mem))
        mem.done("start Atlas", [{"action": "run_project", "target": "Atlas"}])
        self.assertEqual(self.one("stop it", mem), [("stop_project", "Atlas")])
        self.assertEqual(self.one("and can you pull the commits", mem), [("git_pull", "Atlas")])
        self.assertEqual(self.one("Did you restart Atlas?", mem), [("answer", None)])

    def test_reminders_and_sums(self):
        self.assertEqual(self.one("set a timer for ten minutes"), [("remind", "600")])
        self.assertEqual(self.one("5 minute timer"), [("remind", "300")])
        self.assertEqual(self.one("cancel all my reminders"), [("reminders", "cancel")])
        self.assertEqual(self.one("What is 15 times 240?"), [("calculate", "15 * 240")])
        self.assertEqual(self.one("20% of 350"), [("calculate", "20/100* 350")])
        for said, value, text in (
                ("remind me in 20 minutes to call Paul", "1200", "call Paul"),
                ("remind me to call Paul in half an hour", "1800", "call Paul"),
                ("remind me tomorrow at 9 to call Paul", "+1 9:00", "call Paul"),
                ("remind me to leave at 6 pm the day after tomorrow", "+2 18:00", "leave"),
                ("remind me tonight at 8 to go out", "20:00", "go out"),
                ("remind me at 3:30 pm to prepare tomorrow's meeting", "15:30", "prepare tomorrow's meeting")):
            step = reflex.plan(said, NAMES, memory.Memory())[0]
            self.assertEqual((step["value"], step["query"]), (value, text), said)

    def test_one_word_too_many_goes_to_the_model(self):
        for said in ("stop the music and tell me a story", "turn the volume down because of the baby", "I will lock the door",
                     "the next meeting is on Monday", "we should push the deadline", "pause for a second and think",
                     "search for a swimming pool on the map"):
            self.assertIsNone(reflex.plan(said, NAMES, memory.Memory()), said)
        self.assertEqual(reflex.heard("find a swimming pool"), "find a swimming pool")
        self.assertEqual(reflex.heard("do a pool"), "do a pull")

    def test_addressed(self):
        self.assertTrue(reflex.addressed("well now you open Nova for me as well", NAMES))
        self.assertFalse(reflex.addressed("and so I said to him yesterday that it was fine", NAMES))

    def test_end_and_cancel_words(self):
        for said in ("Lower the volume. Done.", "done", "Write the docs, I'm done", "fais ça terminé"):
            self.assertTrue(voice.END.search(said), said)
        for said in ("tell me when the build is done", "call me when I'm done", "the homework I have done"):
            self.assertFalse(voice.END.search(said), said)
        for said in ("cancel", "write that, cancel that", "never mind", "annule tout"):
            self.assertTrue(voice.CANCEL.search(said), said)
        self.assertFalse(voice.CANCEL.search("cancel the reminder"))
        for said in ("thank you", "that's all thanks", "I'm done", "goodbye", "merci"):
            self.assertTrue(reflex.CLOSE.fullmatch(reflex.flat(said)), said)
        for said in ("stay with me", "Apollo, switch to conversation mode", "mode conversation"):
            self.assertTrue(reflex.OPEN.fullmatch(reflex.flat(said)), said)

    def test_agent_panel(self):
        for said in ("Apollo, ask Antigravity to fix the tests", "start a new conversation in Atlas", "nouvelle discussion dans Atlas"):
            self.assertTrue(voice.AGENT.match(said), said)
        self.assertFalse(voice.AGENT.match("start conversation mode"))
        found = voice.voice_intent.parse("Resume the conversation about the wallpaper, make it darker in Atlas", NAMES)
        self.assertEqual((found["resume"], found["about"], found["project"]), (True, "wallpaper", "Atlas"))
        found = voice.voice_intent.parse("Apollo, open a new discussion in Nova and tell him to add a dark mode", NAMES)
        self.assertEqual((found["project"], found["resume"]), ("Nova", False))


class Agent(unittest.TestCase):
    def setUp(self):
        self.ran, self.said, self.model = [], [], []
        self.broken = None
        self.agent = agent.Agent(self.run_step, lambda said, names: (True, "→ Antigravity"),
                                 lambda text, detail, tone: self.said.append(text),
                                 lambda said, names, context: [dict(s) for s in self.model])

    def run_step(self, step):
        self.ran.append(step["action"])
        return (step["action"] != self.broken, step["action"])

    def test_stops_at_the_first_failure(self):
        self.broken = "git_pull"
        ok, _ = self.agent.handle("arrête Atlas, récupère les commits et relance", NAMES)
        self.assertFalse(ok)
        self.assertEqual(self.ran, ["stop_project", "git_pull"])

    def test_confirmation(self):
        question = tools.TOOLS["trash"].confirm
        tools.TOOLS["trash"].confirm = lambda step: "3 files → trash?"
        self.addCleanup(setattr, tools.TOOLS["trash"], "confirm", question)
        self.model = [{"action": "trash", "value": "pdf", "all": True}]
        self.agent.handle("jette tous les pdf", NAMES)
        self.assertEqual(self.ran, [])
        self.agent.handle("oui", NAMES)
        self.assertEqual(self.ran, ["trash"])
        self.agent.handle("jette tous les pdf", NAMES)
        self.assertEqual(self.agent.handle("non", NAMES)[1], "Cancelled")
        self.assertEqual(self.ran, ["trash"])

    def test_nothing_sensitive_without_apollo(self):
        for action in ("agent", "trash", "unknown", "lock"):
            self.model = [{"action": action}]
            self.assertIsNone(self.agent.handle("something overheard", NAMES, following=True))
        self.assertEqual(self.ran, [])

    def test_move_then_open_the_same_one(self):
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

    def test_all_means_all(self):
        self.assertTrue(agent.brain.check({"action": "trash"}, "jette toutes les captures")["all"])
        self.assertFalse(agent.brain.check({"action": "trash", "all": True}, "jette la capture")["all"])
        self.assertTrue(agent.brain.check({"action": "trash"}, "trash all the screenshots")["all"])
        self.assertFalse(agent.brain.check({"action": "trash", "all": True}, "all right, trash the screenshot")["all"])
        self.assertEqual(agent.brain.check({"action": "move"}, "move yesterday's screenshot")["day"], "hier")
        self.assertEqual(agent.brain.check({"action": "stop_project", "target": "all"}, "stop everything")["target"], "tout")

    def test_question_about_what_was_done(self):
        import answers
        import journal
        journal.FILE.unlink(missing_ok=True)
        self.assertIn("haven't done a pull", answers.deed("T'as bien pull ?"))
        self.assertIn("haven't done a pull", answers.deed("Did you pull?"))
        journal.add("x", ordre=[{"action": "git_pull"}], ok=True, reponse="↓ Atlas: nothing new")
        for said in ("T'as bien pull ?", "Did you pull?"):
            self.assertTrue(answers.deed(said).startswith("Yes, just now: ↓ Atlas"), said)
        self.assertEqual(answers.deed("What did you just do?"), "Just now: ↓ Atlas: nothing new")

    def test_poule_means_pull(self):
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
                    reponse="■ Atlas · ↓ Atlas: nothing new")
        self.assertEqual(answers.deed("T'es sûr que t'as bien poule ?"), "Yes, just now: ↓ Atlas: nothing new")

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

    def test_calculation(self):
        import extras
        self.assertEqual(extras.calculate({"value": "15 * 240"}), (True, "= 3,600"))
        self.assertEqual(extras.calculate({"value": "20 /100* 350"}), (True, "= 70"))
        self.assertFalse(extras.calculate({"value": "__import__('os')"})[0])

    def test_again(self):
        self.agent.handle("baisse le son", NAMES)
        self.agent.handle("encore", NAMES)
        self.assertEqual(self.ran, ["volume", "volume"])
        self.agent.handle("again", NAMES)
        self.assertEqual(self.ran, ["volume", "volume", "volume"])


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

    def test_short_order_without_done(self):
        acted = self.dictate(blocks((0, 5), (1, 8), (0, 30)), Scripted("Baisse le son."))
        self.assertEqual(acted, [("Baisse le son.", [("volume", "down")])])
        acted = self.dictate(blocks((0, 5), (1, 8), (0, 30)), Scripted("Turn the volume down."))
        self.assertEqual(acted, [("Turn the volume down.", [("volume", "down")])])

    def test_talk_nearby_is_dropped(self):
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

    def test_wake_up(self):
        self.assertEqual(self.watch(blocks((0, 10), (1, 30), (0, 10)), "Apollo, baisse"), (True, []))
        self.assertEqual(self.watch(blocks((0, 10), (1, 60), (0, 20)), "Bon alors on va voir"), (False, []))

    def test_follow_up_without_apollo(self):
        self.assertEqual(self.watch(blocks((0, 10), (1, 8), (0, 20)), "Monte le son.", follow=True), (False, [[("volume", "up")]]))
        self.assertEqual(self.watch(blocks((0, 10), (1, 8), (0, 20)), "Monte le son."), (False, []))


class Noise(unittest.TestCase):
    def test_continuous_noise(self):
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
    def test_sharing(self):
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
