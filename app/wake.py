"""Réveil à la voix : quand l'interrupteur est sur « oui », dire « Apollo » ouvre la dictée.

On peut enchaîner sans attendre : le micro et ce qu'il a déjà entendu passent à la dictée. Tout se passe
sur ce PC, rien n'est gardé, et rien ne se passe écran verrouillé.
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

SWITCH = Path.home() / ".config/apollo/veille-vocale"  # le fichier existe : l'écoute est activée
EARLY = 9      # 0,9 s de voix : on regarde déjà si la phrase commence par « Apollo »
PAUSE = 3      # sinon au premier silence
SHORT = 25     # au-delà de 2,5 s de voix sans « Apollo » en tête, c'est une conversation
FOLLOW = 20    # secondes après un ordre pour continuer sans redire « Apollo »
CHAT = 1800    # mode conversation : au plus une demi-heure sans rien demander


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
        self.woken = woken  # woken(frames, levels) : la dictée prend la suite
        self.act = act      # act(phrase, noms, étapes) : un ordre enchaîné
        self.stop = None
        self.until = 0
        self.levels = []    # le bruit de la pièce, gardé d'une écoute à l'autre

    def enabled(self):
        return SWITCH.exists()

    def follow(self):
        """La conversation reste ouverte : la suite se dit sans « Apollo »."""
        if not self.stop:
            return
        self.listening()

    def listening(self):
        self.until = time.time() + (CHAT if self.chat else FOLLOW)
        notice.listening(0 if self.chat else FOLLOW)  # la carte dure autant que l'écoute

    def rest(self):
        """Fin de conversation : la prochaine demande recommence par « Apollo »."""
        self.chat, self.until = False, 0

    def close(self):
        self.rest()
        notice.hide()

    def heard(self, said, names):
        """Une phrase dite pendant la conversation. Vrai si elle était pour Apollo."""
        closing = bool(END.search(said))
        said = END.sub("", said).strip()
        text = reflex.flat(said)
        if closing and not text:
            journal.add("terminé", reponse="conversation fermée")
            self.close()
        elif reflex.CLOSE.fullmatch(text) and not self.memory.pending():
            journal.add(said, reponse="conversation fermée")
            self.close()
        elif reflex.OPEN.fullmatch(text):
            journal.add(said, reponse="mode conversation")
            self.chat = True
            self.follow()
        else:
            steps = reflex.plan(said, names, self.memory.fresh())
            if steps and any(s.get("hold") for s in steps):
                steps = None
            if not steps and not reflex.addressed(said, names):
                if text:
                    if len(text.split()) <= 10:  # une longue phrase n'était sûrement pas pour lui
                        notice.say("Pas compris", said, tone="error")
                return False
            if closing:
                self.rest()
            else:
                self.listening()  # on continue d'écouter pendant que ça s'exécute
            self.act(said, names, steps, following=True, closing=closing)
        return True

    def start(self):
        """Reprend l'état laissé à la dernière session."""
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
                self.engine.text([b"\0\0" * ear.CHUNK])  # chargé d'avance : le premier « Apollo » répond vite
                sound = self.mic.acquire()
                held = True
                self.watch(stop, sound)
            except (OSError, ValueError, KeyError, RuntimeError, queue.Empty) as exc:
                print("veille vocale:", exc, flush=True)
                stop.wait(10)  # micro débranché ou pris : on réessaie
            finally:
                if held:
                    self.mic.release()

    def watch(self, stop, sound):
        """Écoute jusqu'à ce qu'on arrête ; passe la main à la dictée quand la phrase commence par « Apollo »."""
        levels, before, phrase, voiced, quiet, done = self.levels, [], [], 0, 0, False
        following = False
        while not stop.is_set():
            if self.busy():  # la dictée lit le micro : on n'y touche pas
                before, phrase, voiced = [], [], 0
                stop.wait(0.05)
                continue
            data, _, loud = ear.next_frame(sound, levels)
            if not phrase:
                before = (before + [data])[-5:]
                if loud:
                    phrase, voiced, quiet, done = list(before), 1, 0, False
                    following = time.time() < self.until  # jugé au début : une réponse commencée à temps compte
                continue
            voiced += loud
            quiet = 0 if loud else quiet + 1
            limit = 150 if following else 80
            if len(phrase) < limit:
                phrase.append(data)
            full = len(phrase) == limit  # bruit continu : on n'attendra pas un silence qui ne vient pas
            # En conversation on laisse finir la phrase : 1,2 s de silence.
            ended = quiet == (12 if following else PAUSE) or (following and full)
            if not done and voiced <= (limit if following else SHORT) and (ended or (voiced == EARLY and loud and not following)):
                said = self.engine.text(phrase)
                if reflex.WAKE.match(said):
                    if not stop.is_set() and not self.busy() and not locked():
                        self.woken(phrase, list(levels))  # avec le bruit de la pièce, mesuré avant qu'on parle
                        before, phrase, voiced = [], [], 0
                        continue
                    done = True
                elif following and ended and not locked():
                    done = self.heard(said, list(agents.projects()))
            # Télé ou discussion à côté : après un court silence on repart, pour que « Apollo » soit en tête.
            if full or quiet >= (13 if following else 8) or (not following and quiet >= 4 and (done or voiced > SHORT)):
                before, phrase, voiced = [], [], 0

    @staticmethod
    def chime():
        if shutil.which("canberra-gtk-play"):
            subprocess.Popen(["canberra-gtk-play", "-i", "message"], stderr=subprocess.DEVNULL)
