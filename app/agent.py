"""L'agent : d'une demande à des étapes, des étapes aux actes, une réponse courte.

Les tournures connues partent sans modèle. Sinon le modèle local découpe la demande. Les étapes se font
dans l'ordre et s'arrêtent au premier échec. Une demande avec condition, ou un fichier introuvable, passe
par la boucle (loop.py), qui regarde les résultats avant de décider.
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
        self.run = run            # run(étape) -> (réussi, réponse)
        self.delegate = delegate  # delegate(phrase, noms) -> (réussi, réponse) : la vraie tâche, à Antigravity
        self.say = say            # say(texte, détail, ton)
        self.think = think
        self.decide = decide      # le choix d'un tour de boucle ; None : pas de boucle
        self.reply = reply        # reply(question) -> (réussi, réponse)
        self.memory = memory.Memory()

    def handle(self, said, names, steps=None, following=False):
        """Rend (réussi, réponse) si on a agi ou répondu, None si la phrase a été laissée de côté."""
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
                return self.answer(said, how, [], True, "Annulé", began)
            else:
                confirmed = False
            if steps and steps[0]["action"] == "repeat":
                return self.answer(said, how, [], True, mem.reply or "Je n'ai rien dit", began)
            if steps and steps[0]["action"] == "again":
                steps, confirmed = [dict(s) for s in mem.steps], False
                if not steps:
                    return self.answer(said, how, [], False, "Rien à refaire", began)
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
                # « déplace-le et ouvre-le » : le fichier à ouvrir est celui qu'on vient de toucher.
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
        except Exception as exc:  # un raté doit se voir, pas disparaître
            return self.answer(said, how, steps or [], False, f"Raté : {exc}", began)

    def pursue(self, said, names, steps, began):
        """« Si… » : on regarde avant d'agir. Une étape qui demande un accord attend « oui »."""
        ok, replies, done, asking = loop.pursue(said, steps, lambda s: self.step(s, said, names), self.memory.context(),
                                                decide=functools.partial(self.decide, projects=names))
        if any(not loop.reads(s) for s in done):
            self.memory.done(said, done)
        if asking:
            self.memory.ask([asking], said)
        return self.answer(said, "boucle", done, ok, " · ".join(r for r in replies if r), began)

    def elsewhere(self, step, text, said, names):
        """Le fichier n'est pas là où on le cherchait : on le cherche ailleurs, puis on refait la même étape."""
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
            return False, "Je n'ai pas compris"
        return self.run(step)

    def answer(self, said, how, steps, ok, text, began):
        self.memory.reply = text
        journal.add(said, par=how, ordre=steps, ok=ok, reponse=text, secondes=round(time.time() - began, 1))
        self.say(text, said, "ok" if ok else "error")
        return ok, text
