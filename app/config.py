"""Settings: ~/.config/apollo/config.json if it exists, otherwise the example shipped with the repository.

Nothing personal lives in the repository. APOLLO_CONFIG points to another file (tests, evals).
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
        except (OSError, ValueError) as exc:  # an extra comma must not go unnoticed
            print(f"unreadable settings ({file}): {exc}", flush=True)
    return {}


def save(cfg):
    """Always in the user's folder: the repository example is never modified."""
    USER.parent.mkdir(parents=True, exist_ok=True)
    tmp = USER.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n")
    tmp.replace(USER)


def projects_dir():
    """The folder that contains the projects."""
    cfg = load()
    named = cfg.get("projects_dir") or next(iter(cfg.get("git", {}).get("repos", [])), "~/Projects")
    return Path(named).expanduser()
