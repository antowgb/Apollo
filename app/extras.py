"""Les petits services : minuteurs et rappels, calculs, recherche, état d'un dépôt, fermer une application."""
import ast
import datetime
import json
import operator
import os
import re
import subprocess
import urllib.parse
from pathlib import Path

from gi.repository import GLib

import actions
import collect
import notice
import voice_intent

FILE = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "apollo/rappels.json"
SITES = {"gmail": "https://mail.google.com", "youtube": "https://www.youtube.com", "github": "https://github.com",
         "agenda": "https://calendar.google.com", "drive": "https://drive.google.com", "google": "https://www.google.com",
         "app store connect": "https://appstoreconnect.apple.com", "linkedin": "https://www.linkedin.com"}
HELP = ("Projets : lance, arrête, relance, pull, push · Fichiers : ouvre, déplace, jette · PC : son, lumière, Wi-Fi · "
        "Minuteur, rappel, calcul, recherche · Tâches : Antigravity")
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
    """Le compte à rebours de GLib s'arrête pendant la veille du PC : on revient regarder l'heure."""
    def wait():
        left = item["at"] - datetime.datetime.now().timestamp()
        GLib.timeout_add_seconds(max(1, min(15, int(left) + 1)), ring)

    def ring():
        if datetime.datetime.now().timestamp() < item["at"]:
            if item in pending():
                wait()
            return False
        items = pending()
        if item in items:  # pas annulé entre-temps
            items.remove(item)
            save(items)
            notice.alarm(item["text"])
        return False

    wait()


def restore():
    """Au démarrage : les rappels en attente reprennent ; ceux passés entre-temps sonnent tout de suite."""
    for item in pending():
        arm(item)


def when(value):
    """« 600 » (secondes), « 15:30 » ou « +1 9:00 » (demain) → l'instant."""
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
    """« 09:00 », précédé du jour si ce n'est pas aujourd'hui."""
    days = (at.date() - datetime.date.today()).days
    day = "" if days <= 0 else "demain " if days == 1 else f"{at:%d/%m} "
    return f"{day}{at:%H:%M}"


def remind(c):
    try:
        at = when(c["value"])
    except (ValueError, OverflowError):
        return False, "Dans combien de temps ?"
    text = c["query"].strip() or "Minuteur terminé"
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
        return True, f"{len(items)} rappel(s) annulé(s)"
    if not items:
        return True, "Aucun rappel en attente"
    return True, " · ".join(f"{moment(datetime.datetime.fromtimestamp(i['at']))} {i['text']}" for i in items[:5])


def evaluate(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in OPERATORS:
        return OPERATORS[type(node.op)](evaluate(node.left), evaluate(node.right))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return -evaluate(node.operand)
    raise ValueError("calcul")


def calculate(c):
    try:
        result = evaluate(ast.parse(c["value"], mode="eval").body)
    except (SyntaxError, ValueError, ZeroDivisionError, RecursionError):
        return False, "Je n'ai pas su calculer"
    shown = f"{round(result, 2):,}".replace(",", " ").replace(".", ",")
    return True, "= " + shown.removesuffix(",0")


def search(c):
    query = c["query"].strip()
    if not query:
        return False, "Chercher quoi ?"
    return actions.open_uri("https://www.google.com/search?q=" + urllib.parse.quote_plus(query), f"🔎 {query}")


def open_site(c):
    url = SITES.get(c["target"].lower())
    return actions.web(url, f"✓ {c['target']}") if url else (False, f"Je ne connais pas le site {c['target']}")


def repo_state(c):
    name = voice_intent.sound(c["target"] or c["query"])
    repo = next((r for r in actions.repos() if voice_intent.sound(r["name"]) == name), None)
    if not repo:
        return False, f"Pas de dépôt « {c['target']} »"
    out = subprocess.run(["git", "-C", repo["path"], "status", "-sb", "--porcelain"], capture_output=True, text=True,
                         timeout=10).stdout.splitlines()
    if not out:
        return False, f"{repo['name']} : dépôt illisible"
    changed = len(out) - 1
    ahead, behind = re.search(r"ahead (\d+)", out[0]), re.search(r"behind (\d+)", out[0])
    parts = [f"{changed} fichier(s) modifié(s)" if changed else "",
             f"{ahead[1]} commit(s) à envoyer" if ahead else "", f"{behind[1]} à récupérer" if behind else ""]
    return True, f"{repo['name']} : " + (", ".join(p for p in parts if p) or "propre")


def close_app(c):
    wanted = voice_intent.squash(c["target"])
    found = [w for w in (collect.windows() or {}).get("windows", [])
             if wanted and wanted in voice_intent.squash(w.get("name", "") + w.get("app", ""))]
    if not found:
        return False, f"{c['target']} n'est pas ouvert"
    if actions.DRY():
        return True, f"DRY fermer {len(found)} fenêtre(s)"
    try:
        for w in found:
            collect.bus_call("org.gnome.Shell", "/org/apollo/Windows", "org.apollo.Windows", "Close",
                             GLib.Variant("(u)", (w["id"],)))
    except GLib.Error:
        return False, "Fermer une fenêtre demande de rouvrir ta session"
    return True, f"✕ {c['target']}"


def help_(_):
    return True, HELP
