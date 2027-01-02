"""Small services: timers and reminders, calculations, search, repository status, closing an app."""
import ast
import datetime
import json
import operator
import os
import re
import subprocess
import threading
import urllib.parse
from pathlib import Path

from gi.repository import GLib

import actions
import collect
import commands
import config
import notice
import voice_intent

FILE = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "apollo/rappels.json"
SITES = {"gmail": "https://mail.google.com", "youtube": "https://www.youtube.com", "github": "https://github.com",
         "agenda": "https://calendar.google.com", "calendar": "https://calendar.google.com", "drive": "https://drive.google.com", "google": "https://www.google.com",
         "app store connect": "https://appstoreconnect.apple.com", "linkedin": "https://www.linkedin.com"}
HELP = ("Projects: start, stop, restart, pull, push · Files: open, move, trash · PC: sound, brightness, Wi-Fi · "
        "Timer, reminder, calculation, search · Tasks: Antigravity")
OPERATORS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


def pending():
    try:
        return json.loads(FILE.read_text())
    except (OSError, ValueError):
        return []


def save(items):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps(items, ensure_ascii=False))


def arm(item):
    """GLib's countdown stops while the PC is suspended: come back and check the time."""
    def wait():
        left = item["at"] - datetime.datetime.now().timestamp()
        GLib.timeout_add_seconds(max(1, min(15, int(left) + 1)), ring)

    def ring():
        if datetime.datetime.now().timestamp() < item["at"]:
            if item in pending():
                wait()
            return False
        items = pending()
        if item in items:  # not cancelled in the meantime
            items.remove(item)
            save(items)
            notice.alarm(item["text"])
        return False

    wait()


def restore():
    """At startup: pending reminders resume; those that passed in the meantime ring right away."""
    for item in pending():
        arm(item)


def when(value):
    """"600" (seconds), "15:30" or "+1 9:00" (tomorrow) → the moment."""
    now = datetime.datetime.now()
    if ":" in value:
        days, _, clock = value.strip().rpartition(" ")
        hour, minute = (int(x) for x in clock.split(":"))
        at = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if days:
            return at + datetime.timedelta(days=int(days))
        return at if at > now else at + datetime.timedelta(days=1)
    return now + datetime.timedelta(seconds=int(value))


def moment(at):
    """"09:00", preceded by the day if it is not today."""
    days = (at.date() - datetime.date.today()).days
    day = "" if days <= 0 else "tomorrow " if days == 1 else f"{at:%b} {at.day} "
    return f"{day}{at:%H:%M}"


def remind(c):
    try:
        at = when(c["value"])
    except (ValueError, OverflowError):
        return False, "In how long?"
    text = c["query"].strip() or "Timer finished"
    if not actions.DRY():
        item = {"at": at.timestamp(), "text": text}
        save(pending() + [item])
        arm(item)
    return True, f"⏰ {moment(at)}" + (f" · {c['query']}" if c["query"] else "")


def reminders(c):
    items = sorted(pending(), key=lambda i: i["at"])
    if c["value"] == "cancel":
        if not actions.DRY():
            save([])
        return True, f"{len(items)} reminder{'' if len(items) == 1 else 's'} cancelled"
    if not items:
        return True, "No pending reminders"
    return True, " · ".join(f"{moment(datetime.datetime.fromtimestamp(i['at']))} {i['text']}" for i in items[:5])


def evaluate(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in OPERATORS:
        return OPERATORS[type(node.op)](evaluate(node.left), evaluate(node.right))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return -evaluate(node.operand)
    raise ValueError("calculation")


def calculate(c):
    try:
        result = evaluate(ast.parse(c["value"], mode="eval").body)
    except (SyntaxError, ValueError, ZeroDivisionError, RecursionError):
        return False, "I could not calculate that"
    return True, "= " + f"{round(result, 2):,}".removesuffix(".0")


def search(c):
    query = c["query"].strip()
    if not query:
        return False, "Search for what?"
    return actions.open_uri("https://www.google.com/search?q=" + urllib.parse.quote_plus(query), f"🔎 {query}")


def configured_sites():
    links = config.load().get("links", {})
    return {k.lower(): (v["url"], tuple(v.get("titles", ()))) for k, v in links.items() if isinstance(v, dict) and v.get("url")}


def open_site(c):
    key = c["target"].lower()
    custom = configured_sites().get(key)
    if custom:
        return actions.web(custom[0], f"✓ {c['target']}", custom[1])
    url = SITES.get(key)
    return actions.web(url, f"✓ {c['target']}") if url else (False, f"I do not know the site {c['target']}")


def take_note(c):
    text = c["query"].strip()
    if not text:
        return False, "What should I note?"
    if actions.DRY():
        return True, f"DRY note {text}"
    import notes

    cfg = notes.settings()
    path = notes.capture(text, cfg)
    threading.Thread(target=notes.file, args=(path, text, cfg), daemon=True).start()
    return True, "✓ Note saved"


def repo_state(c):
    repo = commands.repo(c["target"] or c["query"])
    if not repo:
        return False, f"No repository “{c['target']}”"
    out = subprocess.run(["git", "-C", repo["path"], "status", "-sb", "--porcelain"], capture_output=True, text=True,
                         timeout=10).stdout.splitlines()
    if not out:
        return False, f"{repo['name']}: unreadable repository"
    changed = len(out) - 1
    ahead, behind = re.search(r"ahead (\d+)", out[0]), re.search(r"behind (\d+)", out[0])
    parts = [f"{changed} changed file{'' if changed == 1 else 's'}" if changed else "",
             f"{ahead[1]} commit{'' if ahead[1] == '1' else 's'} to push" if ahead else "", f"{behind[1]} to pull" if behind else ""]
    return True, f"{repo['name']}: " + (", ".join(p for p in parts if p) or "clean")


def close_app(c):
    wanted = voice_intent.squash(c["target"])
    found = [w for w in (collect.windows() or {}).get("windows", [])
             if wanted and wanted in voice_intent.squash(w.get("name", "") + w.get("app", ""))]
    if not found:
        return False, f"{c['target']} is not open"
    if actions.DRY():
        return True, f"DRY close {len(found)} window(s)"
    try:
        for w in found:
            collect.bus_call("org.gnome.Shell", "/org/apollo/Windows", "org.apollo.Windows", "Close",
                             GLib.Variant("(u)", (w["id"],)))
    except GLib.Error:
        return False, "Closing a window requires logging out and back in"
    return True, f"✕ {c['target']}"


def help_(_):
    return True, HELP
