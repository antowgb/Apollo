"""Les réglages : ~/.config/apollo/config.json s'il existe, sinon l'exemple livré avec le dépôt.

Rien de personnel ne vit dans le dépôt. APOLLO_CONFIG désigne un autre fichier (essais, evals).
"""
import json
import os
from pathlib import Path

HOME = Path.home()
EXAMPLE = Path(__file__).resolve().parent.parent / "cockpit" / "config.example.json"
USER = Path(os.environ.get("APOLLO_CONFIG") or
            Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config") / "apollo/config.json")


def load():
    for file in (USER, EXAMPLE):
        try:
            return json.loads(file.read_text())
        except FileNotFoundError:
            continue
        except (OSError, ValueError) as exc:  # une virgule en trop ne doit pas passer inaperçue
            print(f"réglages illisibles ({file}) : {exc}", flush=True)
    return {}


def save(cfg):
    """Toujours chez l'utilisateur : l'exemple du dépôt n'est jamais modifié."""
    USER.parent.mkdir(parents=True, exist_ok=True)
    tmp = USER.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n")
    tmp.replace(USER)


def projects_dir():
    """Le dossier qui contient les projets."""
    cfg = load()
    named = cfg.get("projects_dir") or next(iter(cfg.get("git", {}).get("repos", [])), "~/Projects")
    return Path(named).expanduser()
