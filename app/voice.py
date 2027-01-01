"""Hands-free dictation: a short order goes at the pause; the rest waits for "done" / "terminé", "cancel" / "annule" drops it.

At each pause, what was said is transcribed: at the end there is nothing left to redo. Everything happens on
this PC and the sound is not kept.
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

PAUSE = 4         # 0.4 s of silence: what was said is transcribed
SILENCE = 8       # 0.8 s: a recognized short order goes without "done"
DONE = 18         # 1.8 s: any other finished request goes too, except what is being written out
TAIL = 80         # past 30 s, only the last eight seconds are read again for the end word
GUARD = 50        # five seconds to say "cancel" before sending
EMPTY = 900       # 90 s without a word: the microphone closes
NOTHING = 80      # "Apollo" then eight seconds of nothing: close again
ABANDON = 600     # one minute of silence without "done": dropped, nothing is sent
LONGEST = 6000    # 10 min: stop, without sending anything on its own

# What is clearly meant for Antigravity: show the panel. The rest goes through the local model.
AGENT = re.compile(r"^\W*(?:(?:hey|ok|okay|dis|hi|hello)\W+)?(?:apollo\W+)?(?:demande\b|ask\b|anti.?gravit"
                   r"|(?:nouvel(?:le)?|reprends?|continue|lance|ouvre|d[ée]marre|new|resume|start|launch|open)\b"
                   r"(?!.{0,30}?\bmode\b).{0,30}?\b(?:discussion|conversation|chat)\b)", re.I)
CANCEL = re.compile(r"\b(?:annul(?:e|é|er|ez)(?:\s+(?:tout|ça))?|cancel(?:\s+(?:that|it|everything|all))?|never\s?mind)[\s.!…]*$", re.I)


class Voice:
    def __init__(self, show, act, front, engine, mic, memory):
        self.mic, self.memory = mic, memory
        self.show = show  # show(dict): pushes the state to the page
        self.act = act    # act(sentence, names, command): an order to run without the panel
        self.front = front  # brings Apollo to the front, when there is something to read over
        self.engine = engine
        self.lock = threading.Lock()
        self.stop = self.cancelled = None
        self.active = False  # dictation is using the microphone
        self.listening = False  # still listening to the request

    def toggle(self, handover=None):
        with self.lock:
            if self.listening and not handover:  # second press: done talking
                self.stop.set()
                return
            if self.cancelled:  # a proposal was still waiting: start over
                self.cancelled.set()
            self.stop, self.cancelled = threading.Event(), threading.Event()
            self.active = self.listening = True
            threading.Thread(target=self.session, args=(self.stop, self.cancelled, handover), daemon=True).start()

    def hold(self):
        """The panel was touched: no more automatic sending."""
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
            sound = self.mic.acquire()  # "handover": the wake listener was already hearing it, the rest is queued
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
        woken = bool(frames)  # "Apollo" and what follows are already here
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
                        journal.add(partial, reponse="cancelled")
                        self.show({"state": "cancelled"})
                        return
                    if END.search(partial):
                        break
                    rest = reflex.WAKE.sub("", partial).strip()
                    if not rest and woken:
                        woken = False
                        Wake.chime()  # "Apollo" alone, then a silence: your turn
                    elif rest:
                        word = reflex.flat(rest)
                        if reflex.OPEN.fullmatch(word):
                            command = [reflex.order("chat")]
                        elif reflex.CLOSE.fullmatch(word) and not self.memory.pending():
                            command = [reflex.order("close")]
                        else:
                            command = reflex.plan(rest, names, self.memory)
                        if not command:
                            brain.warm()  # the model will be needed: it loads while we finish
                # "slow": a recognized order whose ending is free (a reminder, a search).
                if command and not any(s.get("hold") for s in command):
                    slow = any(s.get("slow") for s in command)
                    if quiet == (DONE if slow else SILENCE) and not (slow and reflex.UNFINISHED.search(partial.strip())):
                        break
                rest = reflex.WAKE.sub("", partial).strip()
                if quiet == DONE and not command and not fresh and reflex.addressed(rest, names) and not reflex.waits(rest):
                    break
                # Nobody is talking any more: leftovers must not become an order.
                nothing = spoken and not reflex.WAKE.sub("", partial).strip() and not fresh
                if (nothing and quiet >= NOTHING) or quiet >= ABANDON:
                    if partial:
                        journal.add(partial, reponse="dropped after a silence")
                    self.show({"state": "off"})
                    return
        except queue.Empty:
            raise RuntimeError("Microphone unavailable") from None
        if cancelled.is_set():
            return
        if len(frames) >= LONGEST and not stop.is_set():
            self.show({"state": "error", "error": "Ten minutes without “done”: nothing is sent"})
            return
        self.listening = False
        # Nothing new since the last pause: its transcription is the right one.
        said = partial if partial and not fresh and len(frames) < 300 else self.engine.text(frames)
        if cancelled.is_set():
            return
        if CANCEL.search(said):
            journal.add(said, reponse="cancelled")
            self.show({"state": "cancelled"})
            return
        closing = bool(END.search(said))  # "done": after that, "Apollo" must be said again
        said = reflex.WAKE.sub("", END.sub("", said)).strip()
        if not said and closing:
            self.show({"state": "off"})
            return
        if not said:
            raise RuntimeError("I didn't hear anything")
        steps = reflex.plan(said, names, self.memory)
        if steps and steps[0]["action"] in ("chat", "close"):
            steps = None
        if steps or not AGENT.match(said):
            self.show({"state": "off"})
            # In its own thread: the microphone is freed at once, one can talk while it runs.
            threading.Thread(target=self.act, args=(said, names, steps, False, closing), daemon=True).start()
            return
        journal.add(said, par="panneau", reponse="proposed to Antigravity")
        self.front()
        proposal = self.proposal(said, names)
        proposal["auto"] = len(frames) < LONGEST and not proposal["unknown"]
        self.show(proposal)
        if proposal["auto"]:
            self.guard(cancelled, sound, levels, proposal["at"])

    def guard(self, cancelled, sound, levels, at):
        """A few seconds to say "cancel", then the page sends."""
        # A "cancel" said during transcription counts too: nothing that is waiting gets thrown away.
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
        """What Apollo understood."""
        found = voice_intent.parse(said, names)
        return {"state": "ready", "heard": said, "projects": names, **found, "at": time.time()}
