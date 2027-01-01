"""Voice wake-up: when the switch is on, saying "Apollo" opens dictation.

No need to wait: the microphone and what it already heard are handed to dictation. Everything happens
on this PC, nothing is kept, and nothing happens while the screen is locked.
"""
import queue
import shutil
import subprocess
import threading
import time
from pathlib import Path

from gi.repository import Gio, GLib

import agents
import ear
import journal
import notice
import reflex
from voice_words import END

SWITCH = Path.home() / ".config/apollo/veille-vocale"  # the file exists: listening is on
EARLY = 9      # 0.9 s of voice: already check whether the sentence starts with "Apollo"
PAUSE = 3      # otherwise at the first silence
SHORT = 25     # past 2.5 s of voice without "Apollo" up front, it is a conversation
FOLLOW = 20    # seconds after an order to carry on without saying "Apollo" again
CHAT = 1800    # conversation mode: at most half an hour without asking anything


def locked():
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        return bus.call_sync("org.gnome.ScreenSaver", "/org/gnome/ScreenSaver", "org.gnome.ScreenSaver", "GetActive",
                             None, None, Gio.DBusCallFlags.NONE, 800, None).unpack()[0]
    except GLib.Error:
        return False


class Wake:
    def __init__(self, show, busy, woken, act, engine, mic, memory):
        self.mic, self.memory = mic, memory
        self.chat = False
        self.show, self.busy, self.engine = show, busy, engine
        self.woken = woken  # woken(frames, levels): dictation takes over
        self.act = act      # act(sentence, names, steps): a chained order
        self.stop = None
        self.until = 0
        self.levels = []    # the room noise, kept from one listen to the next

    def enabled(self):
        return SWITCH.exists()

    def follow(self):
        """The conversation stays open: what follows is said without "Apollo"."""
        if not self.stop:
            return
        self.listening()

    def listening(self):
        self.until = time.time() + (CHAT if self.chat else FOLLOW)
        notice.listening(0 if self.chat else FOLLOW)  # the card lasts as long as the listening

    def rest(self):
        """End of the conversation: the next request starts with "Apollo" again."""
        self.chat, self.until = False, 0

    def close(self):
        self.rest()
        notice.hide()

    def heard(self, said, names):
        """A sentence said during the conversation. True if it was for Apollo."""
        closing = bool(END.search(said))
        said = END.sub("", said).strip()
        text = reflex.flat(said)
        if closing and not text:
            journal.add("done", reponse="conversation closed")
            self.close()
        elif reflex.CLOSE.fullmatch(text) and not self.memory.pending():
            journal.add(said, reponse="conversation closed")
            self.close()
        elif reflex.OPEN.fullmatch(text):
            journal.add(said, reponse="conversation mode")
            self.chat = True
            self.follow()
        else:
            steps = reflex.plan(said, names, self.memory.fresh())
            if steps and any(s.get("hold") for s in steps):
                steps = None
            if not steps and not reflex.addressed(said, names):
                if text:
                    if len(text.split()) <= 10:  # a long sentence was surely not meant for it
                        notice.say("Didn't catch that", said, tone="error")
                return False
            if closing:
                self.rest()
            else:
                self.listening()  # keep listening while it runs
            self.act(said, names, steps, following=True, closing=closing)
        return True

    def start(self):
        """Restores the state left by the last session."""
        if self.enabled() and not self.stop:
            self.stop = threading.Event()
            threading.Thread(target=self.listen, args=(self.stop,), daemon=True).start()
        self.show({"on": self.enabled()})

    def toggle(self):
        if self.enabled():
            SWITCH.unlink(missing_ok=True)
            if self.stop:
                self.stop.set()
                self.stop = None
            self.engine.later()
            self.close()
        else:
            SWITCH.parent.mkdir(parents=True, exist_ok=True)
            SWITCH.touch()
        self.start()

    def listen(self, stop):
        while not stop.is_set():
            held = False
            try:
                self.engine.text([b"\0\0" * ear.CHUNK])  # loaded ahead: the first "Apollo" gets a quick answer
                sound = self.mic.acquire()
                held = True
                self.watch(stop, sound)
            except (OSError, ValueError, KeyError, RuntimeError, queue.Empty) as exc:
                print("wake listener:", exc, flush=True)
                stop.wait(10)  # microphone unplugged or busy: try again
            finally:
                if held:
                    self.mic.release()

    def watch(self, stop, sound):
        """Listens until stopped; hands over to dictation when the sentence starts with "Apollo"."""
        levels, before, phrase, voiced, quiet, done = self.levels, [], [], 0, 0, False
        following = False
        while not stop.is_set():
            if self.busy():  # dictation is reading the microphone: leave it alone
                before, phrase, voiced = [], [], 0
                stop.wait(0.05)
                continue
            data, _, loud = ear.next_frame(sound, levels)
            if not phrase:
                before = (before + [data])[-5:]
                if loud:
                    phrase, voiced, quiet, done = list(before), 1, 0, False
                    following = time.time() < self.until  # judged at the start: a reply begun in time counts
                continue
            voiced += loud
            quiet = 0 if loud else quiet + 1
            limit = 150 if following else 80
            if len(phrase) < limit:
                phrase.append(data)
            full = len(phrase) == limit  # continuous noise: do not wait for a silence that never comes
            # In a conversation, let the sentence finish: 1.2 s of silence.
            ended = quiet == (12 if following else PAUSE) or (following and full)
            if not done and voiced <= (limit if following else SHORT) and (ended or (voiced == EARLY and loud and not following)):
                said = self.engine.text(phrase)
                if reflex.WAKE.match(said):
                    if not stop.is_set() and not self.busy() and not locked():
                        self.woken(phrase, list(levels))  # with the room noise, measured before anyone spoke
                        before, phrase, voiced = [], [], 0
                        continue
                    done = True
                elif following and ended and not locked():
                    done = self.heard(said, list(agents.projects()))
            # TV or talk nearby: after a short silence start over, so that "Apollo" comes first.
            if full or quiet >= (13 if following else 8) or (not following and quiet >= 4 and (done or voiced > SHORT)):
                before, phrase, voiced = [], [], 0

    @staticmethod
    def chime():
        if shutil.which("canberra-gtk-play"):
            subprocess.Popen(["canberra-gtk-play", "-i", "message"], stderr=subprocess.DEVNULL)
