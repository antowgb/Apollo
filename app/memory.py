"""De quoi on parlait : le dernier projet, le dernier fichier, la demande d'avant. Oublié après dix minutes."""
import time

FORGET = 600
ASK = 30  # secondes pour répondre « oui » à une confirmation


class Memory:
    def __init__(self):
        self.clear()

    def clear(self):
        self.project, self.file, self.said, self.steps, self.at = "", "", "", [], 0
        self.waiting = None  # (étapes, demande, échéance)
        self.reply = ""      # la dernière réponse, pour « répète »

    def fresh(self):
        if self.at and time.time() - self.at > FORGET:
            self.clear()
        return self

    def pending(self):
        if self.waiting and time.time() > self.waiting[2]:
            self.waiting = None
        return self.waiting

    def ask(self, steps, said):
        self.waiting = (steps, said, time.time() + ASK)

    def done(self, said, steps):
        self.said, self.steps, self.at = said, [dict(s) for s in steps], time.time()
        for step in steps:
            if step.get("action", "").endswith("_project") or step.get("action", "").startswith("git_"):
                if step.get("target") not in (None, "", "tout"):
                    self.project = step["target"]
            if step.get("file"):
                self.file = step["file"]

    def context(self):
        self.fresh()
        parts = [f"dernier projet {self.project}" if self.project else "",
                 f"dernier fichier {self.file}" if self.file else "",
                 f"demande précédente « {self.said} »" if self.said else ""]
        return " ; ".join(p for p in parts if p)
