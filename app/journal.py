"""L'historique de ce qui a été demandé à Apollo et de ce qu'il a fait, pour comprendre ses ratés.

Une ligne JSON par demande, sur ce PC seulement, sans le son. Ce qui se dit sans s'adresser à Apollo
n'y entre pas. Effacer le fichier efface l'historique.
"""
import json
import os
import time
from pathlib import Path

FILE = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "apollo/historique.jsonl"
MOST = 1_000_000  # octets ; au-delà on garde la moitié la plus récente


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
        print("historique:", exc, flush=True)
