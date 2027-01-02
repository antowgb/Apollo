"""What Apollo does itself, without opening useless windows.

Files: only inside the home folder, never hidden folders, nothing is overwritten or deleted for good
(trash), and the last move can be undone.
"""
import datetime
import json
import os
import re
import shutil
import subprocess
import urllib.parse
from pathlib import Path

from gi.repository import Gio, GLib

import actions
import agents
import apps
import collect
import control
import local
import voice_intent

HOME = Path.home()
JOURNAL = Path(os.environ.get("XDG_CACHE_HOME", HOME / ".cache")) / "cockpit/undo.json"
MOST = 200 # beyond that, too much for a sentence said on the fly
TYPES = {"pdf": "pdf", "image": "png jpg jpeg webp gif heic svg", "video": "mp4 mov mkv webm",
         "audio": "mp3 wav m4a ogg flac", "document": "pdf doc docx odt txt md xlsx pptx csv"}


def special(kind, fallback):
    return Path(GLib.get_user_special_dir(kind) or HOME / fallback)


# English names of the known folders → their internal key.
ALIASES = {"downloads": "telechargements", "pictures": "images", "music": "musique", "desktop": "bureau", "screenshots": "captures"}


def known_name(name):
    """A folder name as said ("my Downloads folder", "mes images") → the key in folders()."""
    name = re.sub(r"^(?:mes|les|my|the) | folder$", "", name.strip(), flags=re.I)
    key = voice_intent.squash(name)
    return ALIASES.get(key, key)


def folders():
    d = GLib.UserDirectory
    found = {"telechargements": special(d.DIRECTORY_DOWNLOAD, "Downloads"), "documents": special(d.DIRECTORY_DOCUMENTS, "Documents"),
             "images": special(d.DIRECTORY_PICTURES, "Pictures"), "videos": special(d.DIRECTORY_VIDEOS, "Videos"),
             "musique": special(d.DIRECTORY_MUSIC, "Music"), "bureau": special(d.DIRECTORY_DESKTOP, "Desktop")}
    shots = found["images"]
    found["captures"] = next((shots / n for n in ("Screenshots", "Captures d’écran", "Captures d'écran") if (shots / n).is_dir()), shots)
    return {**{voice_intent.squash(n): Path(p) for n, p in agents.projects().items()}, **found}


def folder(name, default=None):
    """A folder named by voice: a known one, or a subfolder of a known one."""
    if not name.strip():
        return default
    if any(p.startswith(".") for p in re.split(r"[/\\]", name.strip())):
        raise ValueError("I don't touch that folder")
    known = folders()
    parts = [p for p in re.split(r"[/\\]| dans | de | in | of ", name.strip()) if p]
    for base_name, rest in ((parts[-1], parts[:-1][::-1]), (parts[0], parts[1:])):
        base = known.get(known_name(base_name))
        if base:
            for part in rest:
                child = next((c for c in base.iterdir() if c.is_dir() and voice_intent.squash(c.name) == voice_intent.squash(part)), None)
                base = child or base / Path(part).name
            return safe(base)
    wanted = voice_intent.squash(name)
    for base in (p for p in known.values() if p.is_dir()):
        child = next((c for c in base.iterdir() if c.is_dir() and voice_intent.squash(c.name) == wanted), None)
        if child:
            return safe(child)
    raise ValueError(f"I don't know the folder “{name}”")


def safe(path):
    """Inside the home folder, without going through a hidden folder."""
    real = path.resolve()
    if not real.is_relative_to(HOME) or any(p.startswith(".") for p in real.relative_to(HOME).parts):
        raise ValueError("I don't touch that folder")
    return real


def files(source, query, kind, several, day="", place=None):
    """The files meant, most recent first. Without "all", only one."""
    place = place or folder(source, folders()["telechargements"])
    suffixes = TYPES.get(kind, kind).split()
    words = [voice_intent.squash(w) for w in query.split()]
    words = [w for w in words if len(w) > 1 and w not in ("le", "la", "les", "dernier", "derniere", "fichier", "fichiers", "tous", "mes", "un", "une", "de", "du", "hier", "aujourdhui",
                                           "the", "my", "an", "last", "latest", "file", "files", "all", "of", "from", "in", "yesterday", "today")]
    found = [f for f in place.iterdir() if f.is_file() and not f.name.startswith(".")
             and (not suffixes or f.suffix.lower().lstrip(".") in suffixes)
             and all(w in voice_intent.squash(f.name) for w in words)]
    if day:
        back = 2 if day.startswith("avant") else 1 if day == "hier" else 0
        wanted = datetime.date.today() - datetime.timedelta(days=back)
        found = [f for f in found if datetime.date.fromtimestamp(f.stat().st_mtime) == wanted]
    found.sort(key=lambda f: f.stat().st_mtime, reverse=True)
    if not found:
        raise ValueError(f"No file found in {place.name}")
    if several:
        if not words and not suffixes:
            raise ValueError("Tell me which files: a name or a type")
        if len(found) > MOST:
            raise ValueError(f"{len(found)} files: be more specific, that is too many at once")
        return found
    return found[:1]


def label(found):
    return found[0].name if len(found) == 1 else f"{len(found)} files"


def relocate(pairs):
    """Moves without overwriting anything, and records how to go back."""
    taken = [t.name for _, t in pairs if t.exists()]
    if taken:
        raise ValueError(f"“{taken[0]}” already exists there: nothing was touched")
    done = []
    for origin, target in pairs:
        shutil.move(str(origin), str(target))
        done.append([str(origin), str(target)])
        JOURNAL.parent.mkdir(parents=True, exist_ok=True)
        JOURNAL.write_text(json.dumps(done))


def done(result, what):
    """The reply as a keyword; on failure, the reason."""
    ok, text = result
    return ok, f"✓ {what}" if ok and not text.startswith("DRY") else text


def open_project(c):
    name = c["target"] or c["query"]
    repos = {voice_intent.sound(n): (n, p) for n, p in agents.projects().items() if voice_intent.sound(n)}
    found = voice_intent.closest(name, repos, 0.82)
    if not found:
        return False, f"I don't know the project “{name}”"
    name, path = found
    if c["value"] == "antigravity":
        return done(actions.launch_app(agents.APP), name)
    if c["value"] == "claude":
        return done(actions.claude("claude://code/new?folder=" + urllib.parse.quote(path), f"New Claude discussion in {name}"), name)
    if c["value"] == "github":
        found_repo = repo(name)
        if not found_repo:
            return False, f"No repository “{name}”"
        return done(actions.project("github", found_repo["id"]), f"{name} on GitHub")
    if c["value"] == "terminal":
        return done(actions.spawn(["ptyxis", "--new-window", "-T", f"Apollo · {name}", "-d", path], name), name)
    return done(actions.open_uri(path, name), name)


def start_session(_):
    return actions.session("")


def project(name):
    entries = {}
    for entry in local.entries():
        for label in (entry["dir"], entry["name"]):
            key = voice_intent.sound(label)
            if key:
                entries[key] = entry
    return voice_intent.closest(name, entries, 0.82)


def repo(name):
    repos = {voice_intent.sound(r["name"]): r for r in actions.repos() if voice_intent.sound(r["name"])}
    return voice_intent.closest(name, repos, 0.82)


def stop_project(c):
    name = c["target"] or c["query"]
    if name in ("tout", ""):
        if actions.DRY():
            return True, "DRY stop everything"
        stopped = [e["name"] for e in local.entries() if control.running(e) and control.stop(e)]
        return True, f"■ {', '.join(stopped)}" if stopped else "Nothing is running"
    entry = project(name)
    if not entry:
        return False, f"I don't know the project “{name}”"
    if actions.DRY():
        return True, f"DRY stop {entry['name']}"
    # Already stopped is the wanted result: the rest of the chain must still happen.
    return True, f"■ {entry['name']}" if control.stop(entry) else f"{entry['name']} is not running"


def project_status(c):
    entry = project(c["target"] or c["query"])
    if not entry:
        return False, f"I don't know the project “{c['target']}”"
    return True, f"{entry['name']} is {'running' if control.running(entry) else 'stopped'}"


def find_files(c):
    """Where is that file: in the folder said, otherwise in all known folders."""
    places = [folder(c["source"])] if c["source"].strip() else [p for n, p in folders().items() if p.is_dir()]
    found = []
    for place in dict.fromkeys(places):
        try:
            found += [(f.name, place.name) for f in files("", c["query"], c["value"], False, place=place)]
        except (ValueError, OSError):
            continue
    if not found:
        return False, f"No file found for “{c['query'] or c['value']}”"
    return True, " · ".join(f"{name} in {place}" for name, place in found[:5])


def restart_project(c):
    stopped = stop_project(c)
    if not project(c["target"] or c["query"]):
        return stopped
    return run_project(c)


def run_project(c):
    entry = project(c["target"] or c["query"])
    if not entry:
        return False, f"I don't know how to start “{c['target']}”"
    if actions.DRY():
        return True, f"DRY start {entry['name']}: {entry['command']}"
    return done(actions.start_local(entry["name"]), f"{entry['name']} started")


def open_folder(c):
    name = voice_intent.squash(c["target"])
    path = HOME if name in ("gestionnairedefichiers", "dossierpersonnel", "filemanager", "homefolder", "home") else folder(c["target"])
    return done(actions.open_uri(str(path), path.name), path.name)


def open_app(c):
    wanted = voice_intent.squash(c["target"] or c["query"])
    listed = [(voice_intent.squash(a.get_display_name()), i) for i, a in apps.installed().items()]
    found = next((i for n, i in listed if n == wanted), None) or next((i for n, i in listed if wanted and wanted in n), None)
    if not found and project(c["target"] or c["query"]):  # "the Atlas app": it is one of the projects
        return run_project(c)
    return done(actions.launch_app(found), c["target"]) if found else (False, f"I can't find the application “{c['target']}”")


def open_file(c):
    found = [Path(c["file"])] if c.get("file") else files(c["source"], c["query"] or c["target"], c["value"], False, c.get("day", ""))
    c["file"] = str(found[0])
    return done(actions.open_uri(str(found[0]), found[0].name), found[0].name)


def move(c):
    if not c["dest"].strip():
        return False, "To which folder?"
    found = files(c["source"], c["query"] or c["target"], c["value"], c["all"], c.get("day", ""))
    dest = folder(c["dest"])
    if not dest.is_dir():
        return False, f"The folder “{c['dest']}” does not exist"
    if actions.DRY():
        c["file"] = str(dest / found[0].name)
        return True, f"DRY {label(found)} → {dest}"
    relocate([(f, dest / f.name) for f in found])
    c["file"] = str(dest / found[0].name)
    return True, f"✓ {label(found)} → {dest.name}"


def rename(c):
    new = Path(c["dest"].strip()).name
    if not new or new.startswith("."):
        return False, "What new name?"
    old = files(c["source"], c["query"] or c["target"], c["value"], False, c.get("day", ""))[0]
    target = old.with_name(new if Path(new).suffix else new + old.suffix)
    if actions.DRY():
        return True, f"DRY {old.name} → {target.name}"
    relocate([(old, target)])
    c["file"] = str(target)
    return True, f"✓ {old.name} → {target.name}"


def trash(c):
    found = ([Path(p) for p in c["paths"]] if c.get("paths") else
             files(c["source"], c["query"] or c["target"], c["value"], c["all"], c.get("day", "")))
    if actions.DRY():
        return True, f"DRY trash {label(found)}"
    for f in found:
        Gio.File.new_for_path(str(f)).trash(None)
    return True, f"✓ {label(found)} → trash"


def undo(_):
    try:
        done = json.loads(JOURNAL.read_text())
    except (OSError, ValueError):
        return False, "Nothing to undo"
    if actions.DRY():
        return True, f"DRY undo {len(done)}"
    for origin, target in reversed(done):
        if Path(target).exists() and not Path(origin).exists():
            shutil.move(target, origin)
    JOURNAL.unlink()
    return True, "✓ Put back"


def run_quiet(argv, text):
    if actions.DRY():
        return True, "DRY " + " ".join(argv)
    done = subprocess.run(argv, capture_output=True, timeout=15)
    return (True, text) if done.returncode == 0 else (False, f"Failed: {text}")


def volume(c):
    value = c["value"].strip().rstrip("%")
    sink = "@DEFAULT_AUDIO_SINK@"
    if value in ("mute", "unmute"):
        return run_quiet(["wpctl", "set-mute", sink, "1" if value == "mute" else "0"], "✓ Sound muted" if value == "mute" else "✓ Sound back on")
    step = {"up": "10%+", "down": "10%-"}.get(value) or (f"{min(int(value), 100)}%" if value.isdigit() else None)
    return run_quiet(["wpctl", "set-volume", "-l", "1.0", sink, step], f"✓ Volume {dict(up='+', down='−').get(value, value + ' %')}") if step else (False, "What volume?")


def brightness(c):
    step = {"up": "StepUp", "down": "StepDown"}.get(c["value"])
    if not step:
        return False, "Brighter or dimmer?"
    return run_quiet(["gdbus", "call", "--session", "--dest", "org.gnome.SettingsDaemon.Power", "--object-path",
                      "/org/gnome/SettingsDaemon/Power", "--method", f"org.gnome.SettingsDaemon.Power.Screen.{step}"], f"✓ Brightness {'+' if c['value'] == 'up' else '−'}")


def media(c):
    command = {"play": "Play", "pause": "Pause", "next": "Next", "previous": "Previous"}.get(c["value"], "PlayPause")
    names = collect.bus_call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "ListNames")[0]
    player = next((n for n in names if n.startswith("org.mpris.MediaPlayer2.")), None)
    if not player:
        return False, "Nothing is playing"
    if not actions.DRY():
        collect.bus_call(player, "/org/mpris/MediaPlayer2", "org.mpris.MediaPlayer2.Player", command)
    return True, "✓ " + {"Next": "⏭", "Previous": "⏮", "Play": "▶", "Pause": "⏸"}.get(command, "⏯")


def wifi(c):
    on = c["value"] != "off"
    return run_quiet(["nmcli", "radio", "wifi", "on" if on else "off"], f"✓ Wi-Fi {'on' if on else 'off'}")


def bluetooth(c):
    on = c["value"] != "off"
    return run_quiet(["bluetoothctl", "power", "on" if on else "off"], f"✓ Bluetooth {'on' if on else 'off'}")


def info(c, data):
    topic, state = c["value"], data.get("state") or {}
    if topic == "heure":
        return True, datetime.datetime.now().strftime("%H:%M")
    if topic == "batterie" and data.get("sys"):
        return True, f"Battery: {data['sys']['battery']['pct']}% · {data['sys']['battery']['eta']}"
    if topic == "disque" and data.get("disk"):
        return True, f"{data['disk']['free_gb']} GB free"
    if topic == "agents":
        return True, " · ".join(f"{a['app'].title()} {a['project']}: {a['label']}" for a in state.get("agents", [])[:4]) or "No recent session"
    if topic == "projets" and data.get("git"):
        waiting = [r["name"] for r in data["git"]["attention"]]
        return True, "Needs attention: " + ", ".join(waiting[:8]) if waiting else "All projects are clean"
    if topic == "builds":
        return True, "Failing: " + ", ".join(f.get("workflow", "build") for f in state["failed"]) if state.get("failed") else "No failing build"
    if topic == "quota" and state.get("quota", {}).get("models"):
        low = state["quota"]["models"][0]
        return True, f"Lowest quota: {low['name']}, {low['left']}%"
    if topic == "apps" and data.get("stats"):
        sales = data["stats"].get("sales")
        return True, f"{sales['week']} downloads over 7 days" if sales else f"{len(data['stats']['apps'])} apps tracked"
    return False, "I don't have that information yet"


def lock(_):
    return actions.run("system", "lock")


def screenshot(_):
    return actions.screenshot()


def git_pull(c):
    found = repo(c["target"] or c["query"])
    if not found:
        return False, f"No repository “{c['target']}”"
    head = lambda: subprocess.run(["git", "-C", found["path"], "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    before = head()
    ok, text = actions.project("pull", found["id"])
    if not ok or text.startswith("DRY"):
        return ok, text
    count = subprocess.run(["git", "-C", found["path"], "rev-list", "--count", f"{before}..HEAD"],
                           capture_output=True, text=True).stdout.strip()
    if count in ("", "0"):
        return True, f"↓ {found['name']}: nothing new"
    return True, f"↓ {found['name']}: {count} commit{'s' if count != '1' else ''} pulled"


def git_push(c):
    """Commit then push, after the window that shows what is going out."""
    found = repo(c["target"] or c["query"])
    if not found:
        return False, f"No repository “{c['target']}”"
    ok, text = actions.project("ship", found["id"])
    return ok, f"↑ {found['name']}: confirm in the window" if ok and not text.startswith("DRY") else text


def trash_question(c):
    """Several files at once: ask first, and exactly those will be trashed."""
    command = fill(c)
    found = files(command["source"], command["query"] or command["target"], command["value"], command["all"], command.get("day", ""))
    if len(found) < 2:
        return None
    c["paths"] = [str(f) for f in found]
    return f"{len(found)} files → trash? yes / no"


def fill(command):
    return {"target": "", "query": "", "source": "", "dest": "", "value": "", "all": False, **command}


def run(step, data):
    """(succeeded, short reply) for a step. The file touched is recorded in the step, for "open it"."""
    import tools
    command = fill(step)
    try:
        if command["action"] == "info":
            return info(command, data)
        ok, text = tools.TOOLS[command["action"]].run(command)
        if command.get("file"):
            step["file"] = command["file"]
        return ok, text
    except (ValueError, KeyError, OSError, GLib.Error, subprocess.TimeoutExpired) as exc:
        return False, str(exc)
