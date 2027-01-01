"""What both evals share: a fake PC, the model with its cache, percentages."""
import hashlib
import json
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
os.environ["APOLLO_DRY"] = "1"  # nothing acts on the PC
os.environ["XDG_DATA_HOME"] = tempfile.mkdtemp()
os.environ["APOLLO_CONFIG"] = str(HERE.parent / "cockpit/config.example.json")
sys.path.insert(0, str(HERE.parent / "app"))

import apps  # noqa: E402
import brain  # noqa: E402
import local  # noqa: E402

PROJECTS = ["Atlas", "Nova", "Lumen", "Harbor"]
CACHE = HERE / "runs"


class App:
    def __init__(self, name):
        self.name = name

    def get_display_name(self):
        return self.name


# The reflexes read the projects and installed applications: the same everywhere, not those of this machine.
local.entries = lambda: [local.entry(n, n, "npm start") for n in PROJECTS]
apps.installed = lambda: {n: App(n) for n in ("Google Chrome", "Spotify", "Obsidian", "Claude", "Fichiers")}

real_ask = brain.ask


def ask(body, timeout):
    """At temperature 0 the same request gives the same answer: its original duration is kept too."""
    key = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:20]
    file = CACHE / f"{key}.json"
    if file.exists() and not os.environ.get("EVAL_FRESH"):
        kept = json.loads(file.read_text())
    else:
        began = time.time()
        answer = real_ask(body, timeout)
        kept = {"seconds": time.time() - began, "answer": answer}
        CACHE.mkdir(exist_ok=True)
        file.write_text(json.dumps(kept, ensure_ascii=False))
    clock.append(kept["seconds"])
    return kept["answer"]


clock = []  # durations of the model calls since the last reset
brain.ask = ask


def warm():
    """Loading the model must not count in the first sentence."""
    real_ask({"model": brain.MODEL, "messages": [], "keep_alive": "10m"}, 180)


def percent(part, whole):
    return f"{100 * part / whole:.0f}% ({part}/{whole})" if whole else "–"


def middle(values):
    return round(statistics.median(values), 1) if values else 0


def high(values):
    return round(sorted(values)[min(len(values) - 1, int(len(values) * 0.95))], 1) if values else 0


def spread(cases, count, key):
    """A sample spread across the tags, always the same."""
    groups = {}
    for case in cases:
        groups.setdefault(case[key], []).append(case)
    picked, turn = [], 0
    while len(picked) < min(count, len(cases)):
        for group in groups.values():
            if turn < len(group) and len(picked) < count:
                picked.append(group[turn])
        turn += 1
    return picked
