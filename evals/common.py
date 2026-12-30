"""Ce que les deux evals partagent : un PC factice, le modèle avec sa mémoire, les pourcentages."""
import hashlib
import json
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
os.environ["APOLLO_DRY"] = "1"  # rien n'agit sur le PC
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


# Les réflexes lisent les projets et les applications installées : les mêmes partout, pas ceux de la machine.
local.entries = lambda: [local.entry(n, n, "npm start") for n in PROJECTS]
apps.installed = lambda: {n: App(n) for n in ("Google Chrome", "Spotify", "Obsidian", "Claude", "Fichiers")}

real_ask = brain.ask


def ask(body, timeout):
    """À température 0, la même requête donne la même réponse : on garde aussi sa durée d'origine."""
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


clock = []  # durées des appels au modèle depuis la dernière remise à zéro
brain.ask = ask


def warm():
    """Le chargement du modèle ne doit pas compter dans la première phrase."""
    real_ask({"model": brain.MODEL, "messages": [], "keep_alive": "10m"}, 180)


def percent(part, whole):
    return f"{100 * part / whole:.0f} % ({part}/{whole})" if whole else "–"


def middle(values):
    return round(statistics.median(values), 1) if values else 0


def high(values):
    return round(sorted(values)[min(len(values) - 1, int(len(values) * 0.95))], 1) if values else 0


def spread(cases, count, key):
    """Un échantillon réparti entre les étiquettes, toujours le même."""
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
