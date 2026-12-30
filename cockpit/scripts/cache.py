"""Résultat gardé une heure : les appels réseau restent rares, même si Apollo redemande souvent."""
import json
import os
import time

CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache")), "cockpit")


def hourly(name, stamp, build, age=3600):
    """`stamp` change quand il faut recalculer avant l'heure (clés modifiées, nouveau commit).
    `build` rend None quand la source est injoignable : on garde l'ancien résultat et on réessaie."""
    path = f"{CACHE}/{name}.json"
    old = {}
    try:
        with open(path, encoding="utf-8") as f:
            old = json.load(f)
        if old.get("stamp") == stamp and time.time() - old.get("at", 0) < (900 if old.get("partial") else age):
            return old
    except (OSError, ValueError):
        pass
    built = build()
    if built is None:
        return old
    new = {**built, "stamp": stamp, "at": time.time()}
    os.makedirs(CACHE, exist_ok=True)
    with open(path + ".part", "w", encoding="utf-8") as f:
        json.dump(new, f, ensure_ascii=False)
    os.replace(path + ".part", path)
    return new
