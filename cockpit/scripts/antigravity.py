"""Antigravity, lu sur ce PC : les discussions, et le quota restant quand l'application est ouverte."""
import datetime
import glob
import json
import os
import re
import sqlite3
import time
import urllib.parse
import urllib.request

from cache import CACHE

DATA = os.path.expanduser("~/.gemini/antigravity")


def stamp(text):
    """« 2026-12-28 06:10:18.906056545+00:00 » ou « 2026-12-28T06:10:18Z » en secondes."""
    text = re.sub(r"(\.\d{6})\d+", r"\1", text).replace("Z", "+00:00")
    return datetime.datetime.fromisoformat(text).timestamp()


def sessions(limit=3):
    out = []
    try:
        db = sqlite3.connect(f"file:{DATA}/conversation_summaries.db?mode=ro", uri=True, timeout=1)
        rows = db.execute("select title, preview, not_fully_idle, last_modified_time, workspace_uris "
                          "from conversation_summaries where nesting_depth = 0 and killed = 0 "
                          "order by last_modified_time desc limit ?", (limit,)).fetchall()
        db.close()
    except sqlite3.Error:
        return out
    for title, preview, busy, when, uris in rows:
        try:
            age = time.time() - stamp(when)
            uri = (json.loads(uris or "[]") or [""])[0]
        except ValueError:
            continue
        project = os.path.basename(urllib.parse.unquote(uri).rstrip("/")) or "Sans dossier"
        state = "run" if busy and age < 900 else "wait" if age < 4 * 3600 else "idle"
        out.append({"app": "ANTIGRAVITY", "project": project, "state": state, "age": int(age), "id": "",
                    "title": title or preview.strip().split("\n")[0][:60] or project, "question": ""})
    return out


def ask():
    """Interroge le serveur local d'Antigravity (127.0.0.1) avec le jeton qu'il écrit pour ses propres clients."""
    for path in glob.glob(DATA + "/daemon/hub_*.json"):
        try:
            with open(path, encoding="utf-8") as f:
                hub = json.load(f)
            os.kill(int(hub["pid"]), 0)
            req = urllib.request.Request(
                f"http://127.0.0.1:{int(hub['httpPort'])}/exa.language_server_pb.LanguageServerService/GetUserStatus",
                data=b"{}", headers={"Content-Type": "application/json", "Connect-Protocol-Version": "1",
                                     "X-Codeium-Csrf-Token": hub["csrfToken"]})
            with urllib.request.urlopen(req, timeout=4) as r:
                data = json.load(r)
            models = []
            for m in data["userStatus"]["cascadeModelConfigData"]["clientModelConfigs"]:
                q = m.get("quotaInfo") or {}
                if q:
                    models.append({"name": m.get("label", "?"), "left": round(100 * q.get("remainingFraction", 0)),
                                   "reset": stamp(q["resetTime"]) if q.get("resetTime") else 0})
            if models:
                return models
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return []


def quota():
    """Le quota le plus entamé en premier. Application fermée : la dernière valeur connue."""
    path = CACHE + "/quota.json"
    models = ask()
    if models:
        result = {"models": sorted(models, key=lambda m: m["left"]), "at": time.time()}
        os.makedirs(CACHE, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False)
        return result
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"models": [], "at": 0}
