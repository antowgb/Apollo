"""The history of what Apollo was asked and what it did, to understand its misses.

One JSON line per request, on this PC only, without audio. What is said without addressing Apollo
does not go in. Deleting the file erases the history.
"""
import json
import os
import time
from pathlib import Path

FILE = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "apollo/historique.jsonl"
MOST = 1_000_000  # bytes; beyond that keep the most recent half


def add(heard="", **fields):
    line = {"quand": time.strftime("%Y-%m-%d %H:%M:%S"), "entendu": heard, **fields}
    try:
        FILE.parent.mkdir(parents=True, exist_ok=True)
        if FILE.exists() and FILE.stat().st_size > MOST:
            kept = FILE.read_text().splitlines()
            FILE.write_text("\n".join(kept[len(kept) // 2:]) + "\n")
        with FILE.open("a") as f:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
        FILE.chmod(0o600)
    except OSError as exc:
        print("history:", exc, flush=True)
