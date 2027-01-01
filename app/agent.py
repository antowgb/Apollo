"""The agent: from a request to steps, from steps to actions, and a short reply.

Known phrasings run without a model. Otherwise the local model splits the request. Steps run in order and
stop at the first failure. A request with a condition, or a missing file, goes through the loop (loop.py),
which looks at the results before deciding.
"""
import functools
import time

import brain
import journal
import loop
import memory
import reflex
import tools


class Agent:
    def __init__(self, run, delegate, say, think=brain.understand, reply=None, decide=brain.decide):
        self.run = run            # run(step) -> (succeeded, reply)
        self.delegate = delegate  # delegate(sentence, names) -> (succeeded, reply): the real task, for Antigravity
        self.say = say            # say(text, detail, tone)
        self.think = think
        self.decide = decide      # picks a loop turn; None: no loop
        self.reply = reply        # reply(question) -> (succeeded, reply)
        self.memory = memory.Memory()

    def handle(self, said, names, steps=None, following=False):
        """Returns (succeeded, reply) if something was done or answered, None if the sentence was ignored."""
        began, how = time.time(), "réflexe"
        mem = self.memory.fresh()
        try:
            steps = steps or reflex.plan(said, names, mem)
            waiting = mem.pending()
            mem.waiting = None
            if steps and steps[0]["action"] == "yes":
                if not waiting:
                    return None
                steps, said, confirmed = waiting[0], waiting[1], True
            elif steps and steps[0]["action"] == "no":
                return self.answer(said, how, [], True, "Cancelled", began)
            else:
                confirmed = False
            if steps and steps[0]["action"] == "repeat":
                return self.answer(said, how, [], True, mem.reply or "I haven't said anything", began)
            if steps and steps[0]["action"] == "again":
                steps, confirmed = [dict(s) for s in mem.steps], False
                if not steps:
                    return self.answer(said, how, [], False, "Nothing to redo", began)
            if not steps:
                how = "modèle"
                self.say("…", said, "work")
                steps = self.think(reflex.heard(said), names, mem.context())
                if following and any(tools.TOOLS[s["action"]].addressed for s in steps):
                    return None
            if how == "modèle" and self.decide and loop.conditional(said, steps):
                return self.pursue(said, names, steps, began)
            for step in steps:
                question = not confirmed and tools.TOOLS[step["action"]].confirm
                question = question(step) if question else None
                if question:
                    mem.ask(steps, said)
                    return self.answer(said, how, steps, True, question, began)
            done, replies, ok = [], [], True
            for step in steps:
                # "move it and open it": the file to open is the one just touched.
                if step["action"] == "open_file" and not step.get("query") and done and done[-1].get("file"):
                    step["file"] = done[-1]["file"]
                ok, text = self.step(step, said, names)
                if not ok and self.decide and loop.lost(step, text):
                    ok, text = self.elsewhere(step, text, said, names)
                replies.append(text)
                if not ok:
                    break
                done.append(step)
            if done and done[0]["action"] != "answer":
                mem.done(said, done)
            return self.answer(said, how, steps, ok, " · ".join(r for r in replies if r), began)
        except Exception as exc:  # a failure must show, not vanish
            return self.answer(said, how, steps or [], False, f"Failed: {exc}", began)

    def pursue(self, said, names, steps, began):
        """"If…": look before acting. A step that needs approval waits for "yes"."""
        ok, replies, done, asking = loop.pursue(said, steps, lambda s: self.step(s, said, names), self.memory.context(),
                                                decide=functools.partial(self.decide, projects=names))
        if any(not loop.reads(s) for s in done):
            self.memory.done(said, done)
        if asking:
            self.memory.ask([asking], said)
        return self.answer(said, "boucle", done, ok, " · ".join(r for r in replies if r), began)

    def elsewhere(self, step, text, said, names):
        """The file is not where it was expected: look elsewhere, then redo the same step."""
        ok, replies, done, _ = loop.pursue(said, [step], lambda s: self.step(s, said, names), trace=[(dict(step), False, text)],
                                           decide=functools.partial(self.decide, projects=names), retry=True)
        acted = next((s for s in reversed(done) if s["action"] == step["action"]), None)
        if not ok or not acted:
            return False, text
        step.update(acted)
        return True, replies[-1]

    def step(self, step, said, names):
        action = step["action"]
        if action == "agent":
            return self.delegate(said, names)
        if action == "answer":
            self.say("…", said, "work")
            return self.reply(said)
        if action == "unknown":
            return False, "I didn't understand"
        return self.run(step)

    def answer(self, said, how, steps, ok, text, began):
        self.memory.reply = text
        journal.add(said, par=how, ordre=steps, ok=ok, reponse=text, secondes=round(time.time() - began, 1))
        self.say(text, said, "ok" if ok else "error")
        return ok, text
