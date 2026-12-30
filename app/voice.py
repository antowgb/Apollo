"""Dictée mains libres : un ordre court part dès la pause ; le reste attend « terminé », « annule » jette.

À chaque pause, ce qui a été dit est transcrit : à la fin, il n'y a plus rien à refaire. Tout se passe sur
ce PC et le son n'est pas gardé.
"""
import queue
import re
import threading
import time

import agents
import brain
import ear
import journal
import reflex
import voice_intent
from voice_words import END
from wake import Wake

PAUSE = 4         # 0,4 s de silence : on transcrit ce qui a été dit
SILENCE = 8       # 0,8 s : un ordre court reconnu part sans « terminé »
DONE = 18         # 1,8 s : toute autre demande finie part aussi, sauf ce qui se rédige
TAIL = 80         # au-delà de 30 s, seules les huit dernières secondes sont relues pour le mot de fin
GUARD = 50        # cinq secondes pour dire « annule » avant l'envoi
EMPTY = 900       # 90 s sans un mot : le micro se coupe
NOTHING = 80      # « Apollo » puis huit secondes sans rien dire : on referme
ABANDON = 600     # une minute de silence sans « terminé » : abandonné, rien n'est envoyé
LONGEST = 6000    # 10 min : on arrête, sans rien envoyer tout seul

# Ce qui s'adresse clairement à Antigravity : on montre le panneau. Le reste passe par le modèle local.
AGENT = re.compile(r"^\W*(?:(?:hey|ok|dis)\W+)?(?:apollo\W+)?(?:demande\b|anti.?gravit"
                   r"|(?:nouvel(?:le)?|reprends?|continue|lance|ouvre|d[ée]marre)\b.{0,30}?\b(?:discussion|conversation)\b)", re.I)
CANCEL = re.compile(r"\bannul(?:e|é|er|ez)(?:\s+(?:tout|ça))?[\s.!…]*$", re.I)


class Voice:
    def __init__(self, show, act, front, engine, mic, memory):
        self.mic, self.memory = mic, memory
        self.show = show  # show(dict) : pousse l'état vers la page
        self.act = act    # act(phrase, noms, commande) : un ordre à exécuter sans panneau
        self.front = front  # fait passer Apollo devant, quand il y a quelque chose à relire
        self.engine = engine
        self.lock = threading.Lock()
        self.stop = self.cancelled = None
        self.active = False  # la dictée se sert du micro
        self.listening = False  # on en est encore à écouter la demande

    def toggle(self, handover=None):
        with self.lock:
            if self.listening and not handover:  # deuxième appui : on a fini de parler
                self.stop.set()
                return
            if self.cancelled:  # une proposition attendait encore : on recommence
                self.cancelled.set()
            self.stop, self.cancelled = threading.Event(), threading.Event()
            self.active = self.listening = True
            threading.Thread(target=self.session, args=(self.stop, self.cancelled, handover), daemon=True).start()

    def hold(self):
        """On touche au panneau : plus d'envoi automatique."""
        with self.lock:
            if self.cancelled:
                self.cancelled.set()

    def cancel(self):
        with self.lock:
            if self.cancelled:
                self.cancelled.set()
                self.stop.set()
        self.show({"state": "off"})

    def session(self, stop, cancelled, handover):
        held = False
        try:
            sound = self.mic.acquire()  # « handover » : la veille l'écoutait déjà, la suite est dans la file
            held = True
            prelude, levels = handover or ([], [])
            self.dictate(stop, cancelled, sound, list(prelude), list(levels), list(agents.projects()))
        except (OSError, ValueError, KeyError, RuntimeError) as exc:
            if not cancelled.is_set():
                journal.add(ok=False, reponse=str(exc))
                self.show({"state": "error", "error": str(exc)})
        finally:
            if held:
                self.mic.release()
            stop.set()
            with self.lock:
                if self.stop is stop:
                    self.active = self.listening = False

    def dictate(self, stop, cancelled, sound, frames, levels, names):
        woken = bool(frames)  # « Apollo » et la suite sont déjà là
        spoken, fresh, quiet, partial, command = woken, woken, 0, "", None
        self.show({"state": "listening", "level": 0, "partial": ""})
        try:
            while not stop.is_set() and len(frames) < LONGEST:
                data, level, loud = ear.next_frame(sound, levels)
                frames.append(data)
                if loud:
                    spoken, fresh, quiet, command = True, True, 0, None
                else:
                    quiet += 1
                if len(frames) % 2 == 0:
                    self.show({"state": "listening", "level": min(100, int(level / 60)), "partial": partial})
                if not spoken and len(frames) >= EMPTY:
                    self.show({"state": "off"})
                    return
                if fresh and quiet == PAUSE:
                    fresh = False
                    partial = self.engine.text(frames if len(frames) < 300 else frames[-TAIL:])
                    if cancelled.is_set():
                        return
                    if CANCEL.search(partial):
                        journal.add(partial, reponse="annulé")
                        self.show({"state": "cancelled"})
                        return
                    if END.search(partial):
                        break
                    rest = reflex.WAKE.sub("", partial).strip()
                    if not rest and woken:
                        woken = False
                        Wake.chime()  # « Apollo » seul, puis un silence : à toi
                    elif rest:
                        word = reflex.flat(rest)
                        if reflex.OPEN.fullmatch(word):
                            command = [reflex.order("chat")]
                        elif reflex.CLOSE.fullmatch(word) and not self.memory.pending():
                            command = [reflex.order("close")]
                        else:
                            command = reflex.plan(rest, names, self.memory)
                        if not command:
                            brain.warm()  # le modèle servira : il se charge pendant qu'on finit
                # « slow » : un ordre reconnu mais dont la fin est libre (un rappel, une recherche).
                if command and not any(s.get("hold") for s in command):
                    slow = any(s.get("slow") for s in command)
                    if quiet == (DONE if slow else SILENCE) and not (slow and reflex.UNFINISHED.search(partial.strip())):
                        break
                rest = reflex.WAKE.sub("", partial).strip()
                if quiet == DONE and not command and not fresh and reflex.addressed(rest, names) and not reflex.waits(rest):
                    break
                # Personne ne parle plus : ce qui traîne ne doit pas devenir un ordre.
                nothing = spoken and not reflex.WAKE.sub("", partial).strip() and not fresh
                if (nothing and quiet >= NOTHING) or quiet >= ABANDON:
                    if partial:
                        journal.add(partial, reponse="abandonné après un silence")
                    self.show({"state": "off"})
                    return
        except queue.Empty:
            raise RuntimeError("Micro indisponible") from None
        if cancelled.is_set():
            return
        if len(frames) >= LONGEST and not stop.is_set():
            self.show({"state": "error", "error": "Dix minutes sans « terminé » : rien n'est envoyé"})
            return
        self.listening = False
        # Rien de neuf depuis la dernière pause : sa transcription est la bonne.
        said = partial if partial and not fresh and len(frames) < 300 else self.engine.text(frames)
        if cancelled.is_set():
            return
        if CANCEL.search(said):
            journal.add(said, reponse="annulé")
            self.show({"state": "cancelled"})
            return
        closing = bool(END.search(said))  # « terminé » : après ça, il faut redire « Apollo »
        said = reflex.WAKE.sub("", END.sub("", said)).strip()
        if not said and closing:
            self.show({"state": "off"})
            return
        if not said:
            raise RuntimeError("Je n'ai rien entendu")
        steps = reflex.plan(said, names, self.memory)
        if steps and steps[0]["action"] in ("chat", "close"):
            steps = None
        if steps or not AGENT.match(said):
            self.show({"state": "off"})
            # À part : le micro est rendu tout de suite, on peut parler pendant que ça s'exécute.
            threading.Thread(target=self.act, args=(said, names, steps, False, closing), daemon=True).start()
            return
        journal.add(said, par="panneau", reponse="proposé à Antigravity")
        self.front()
        proposal = self.proposal(said, names)
        proposal["auto"] = len(frames) < LONGEST and not proposal["unknown"]
        self.show(proposal)
        if proposal["auto"]:
            self.guard(cancelled, sound, levels, proposal["at"])

    def guard(self, cancelled, sound, levels, at):
        """Quelques secondes pour dire « annule », puis la page envoie."""
        # Un « annule » dit pendant la transcription compte aussi : rien de ce qui attend n'est jeté.
        wait = sound.qsize() + GUARD
        frames, fresh, quiet = [], False, 0
        while len(frames) < wait or (fresh and len(frames) < wait + GUARD):
            data, _, loud = ear.next_frame(sound, levels)
            if cancelled.is_set():
                return
            frames.append(data)
            fresh, quiet = fresh or loud, 0 if loud else quiet + 1
            if fresh and (quiet == 5 or len(frames) in (wait, wait + GUARD)):
                fresh = False
                if CANCEL.search(self.engine.text(frames)):
                    self.show({"state": "cancelled"})
                    return
        if not cancelled.is_set():
            self.show({"state": "go", "at": at})

    def proposal(self, said, names):
        """Ce qu'Apollo a compris."""
        found = voice_intent.parse(said, names)
        return {"state": "ready", "heard": said, "projects": names, **found, "at": time.time()}
