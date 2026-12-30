"""Ce qui se passe sur le PC, relevé à trois cadences."""
import json
import os
import subprocess
import threading
import time
from pathlib import Path

from gi.repository import Gio, GLib

import local

import apps
import category
import dock

SCRIPTS = Path(__file__).resolve().parent.parent / "cockpit" / "scripts"
HOME = Path.home()
_wake = threading.Event()
_back = threading.Event()
_away = False


def set_away(value):
    """Apollo est caché : on relève beaucoup moins. Au retour, tout est rafraîchi aussitôt."""
    global _away
    if _away and not value:
        _back.set()
        _wake.set()
    _away = value


def script(name, *args, timeout=20):
    try:
        out = subprocess.run([str(SCRIPTS / name), *args], capture_output=True, text=True, timeout=timeout).stdout
        return json.loads(out)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def bus_call(name, path, interface, method, params=None):
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    return bus.call_sync(name, path, interface, method, params, None, Gio.DBusCallFlags.NONE, 800, None).unpack()


def windows():
    """Fenêtres ouvertes, si l'extension GNOME d'Apollo est active ; sinon None."""
    try:
        data = bus_call("org.gnome.Shell", "/org/apollo/Windows", "org.apollo.Windows", "List")[0]
        return json.loads(data)
    except (GLib.Error, ValueError):
        return None


def disk():
    s = os.statvfs(HOME)
    total, free = s.f_blocks * s.f_frsize, s.f_bavail * s.f_frsize
    return {"pct": round(100 * (total - free) / total), "free_gb": round(free / 1e9)}


def git_status():
    return category.add(script("git-status.sh"))


FAST = {"sys": lambda: script("sys-status.sh"), "windows": windows}
MEDIUM = {"apps": apps.snapshot, "dock": dock.state, "state": lambda: script("apollo-state.py"), "local": local.status}
SLOW = {"git": git_status, "notes": lambda: script("obsidian-sync.py"),
        "disk": disk}
# Réseau : les scripts gardent leur résultat une heure, et tournent à part pour ne rien retarder.
NETWORK = {"stats": lambda: script("stats.py", timeout=120), "ci": lambda: script("ci-status.py", timeout=120),
           "remote": lambda: script("remote-status.py", timeout=200)}


CACHE = Path(os.environ.get("XDG_CACHE_HOME", HOME / ".cache")) / "cockpit"


def repo_paths():
    try:
        return [r["path"] for r in json.loads((CACHE / "repos.json").read_text())["repos"]]
    except (OSError, ValueError, KeyError):
        return []


def git_signature(paths):
    """Dates des fichiers que Git touche lors d'un commit, d'un push, d'un pull ou d'un changement
    de branche. Quelques lectures de dates, sans lancer Git."""
    seen = []
    for path in paths:
        git = Path(path) / ".git"
        try:
            if git.is_file():  # copie de travail liée (worktree)
                git = (git.parent / git.read_text().split(":", 1)[1].strip()).resolve()
            common = git
            if (git / "commondir").exists():
                common = (git / (git / "commondir").read_text().strip()).resolve()
        except (OSError, IndexError):
            continue
        files = [git / "HEAD", git / "logs" / "HEAD", common / "packed-refs", common / "FETCH_HEAD"]
        for folder, _, names in os.walk(common / "refs"):
            files += [Path(folder), *(Path(folder) / n for n in names)]
        for file in files:
            try:
                seen.append((str(file), file.stat().st_mtime_ns))
            except OSError:
                pass
    return hash(tuple(seen))


def watch_git(push):
    """Après un commit ou un push, la liste des projets se met à jour en quelques secondes."""
    last = None
    while True:
        now = git_signature(repo_paths())
        if last is not None and now != last:
            data = git_status()
            if data:
                push("git", data)
                push("state", script("apollo-state.py"))
            now = git_signature(repo_paths())
        last = now
        time.sleep(3)


def start(push):
    def loop(tasks, period):
        while True:
            for key, task in tasks.items():
                try:
                    push(key, task())
                except Exception as exc:  # une source en panne ne doit pas arrêter les autres
                    print(f"collecte {key}: {exc}", flush=True)
            if tasks is FAST:
                _back.wait(period * 6 if _away else period)
                _back.clear()
            else:
                _wake.wait(period * 4 if _away else period)
                _wake.clear()

    for tasks, period in ((FAST, 5), (MEDIUM, 20), (SLOW, 120), (NETWORK, 60)):
        threading.Thread(target=loop, args=(tasks, period), daemon=True).start()
    threading.Thread(target=watch_git, args=(push,), daemon=True).start()


def refresh():
    _wake.set()
