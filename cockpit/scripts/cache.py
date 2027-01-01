"""Result kept for an hour: network calls stay rare, even if Apollo asks often."""
import json
import os
import time

CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache")), "cockpit")


def hourly(name, stamp, build, age=3600):
    """`stamp` changes when a recalculation is needed before the hour is up (changed keys, new commit).
    `build` returns None when the source is unreachable: keep the old result and retry."""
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
