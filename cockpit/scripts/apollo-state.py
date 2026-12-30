#!/usr/bin/env python3
"""Date en français, sessions des agents, builds en échec et quota."""
import datetime
import glob
import json
import os
import re
import time

import antigravity

HOME = os.path.expanduser("~")
CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME", HOME + "/.cache"), "cockpit")
JOURS = ["LUNDI", "MARDI", "MERCREDI", "JEUDI", "VENDREDI", "SAMEDI", "DIMANCHE"]
MOIS = ["JANVIER", "FÉVRIER", "MARS", "AVRIL", "MAI", "JUIN", "JUILLET", "AOÛT", "SEPTEMBRE", "OCTOBRE", "NOVEMBRE", "DÉCEMBRE"]


def lines(path, size=200_000):
    """Lignes JSON de la fin d'un journal de session."""
    with open(path, "rb") as f:
        f.seek(max(0, os.path.getsize(path) - size))
        for raw in f.read().splitlines():
            try:
                yield json.loads(raw)
            except ValueError:
                continue


def project(cwd):
    if "scratch-workspaces" in cwd:
        return "Sans dossier"
    return os.path.basename(cwd.rstrip("/")) or "?"


def question(content):
    """Ce que Claude demande : la question posée, sinon la dernière phrase interrogative."""
    if isinstance(content, str):
        content = [{"type": "text", "text": content}]
    for b in reversed([b for b in content or [] if isinstance(b, dict)]):
        if b.get("name") == "AskUserQuestion":
            asked = (b.get("input") or {}).get("questions") or [{}]
            return asked[0].get("question", "")
        if b.get("type") == "text":
            text = re.sub(r"\[([^\]]*)\]\([^)]*\)|[*`#>]+", r"\1", b.get("text") or "")
            # Seulement si le message se termine par une question : une question citée plus haut n'en est pas une.
            last = ([p.strip() for p in text.split("\n") if p.strip()] or [""])[-1]
            return re.split(r"(?<=[.!?])\s+", last)[-1] if last.endswith("?") else ""
    return ""


def claude_session(path, age):
    cwd, state, title, asked = "", None, "", ""
    for e in lines(path):
        cwd = e.get("cwd") or cwd
        kind = e.get("type")
        title = e.get("customTitle") or e.get("aiTitle") or title
        if kind not in ("user", "assistant") or e.get("isSidechain"):
            continue
        msg = e.get("message") or {}
        asks = any(isinstance(b, dict) and b.get("name") == "AskUserQuestion" for b in msg.get("content") or [])
        state = "wait" if kind == "assistant" and (asks or msg.get("stop_reason") == "end_turn") else "run"
        if kind == "user":
            asked = ""
        else:
            asked = question(msg.get("content")) or asked
    if not cwd or not state:
        return None
    if state == "run" and age > 180:
        state = "idle"
    return {"app": "CLAUDE", "project": project(cwd), "state": state, "title": title, "question": asked if state == "wait" else ""}


def codex_session(path, age):
    with open(path, "rb") as f:
        head = f.readline()
    try:
        cwd = json.loads(head)["payload"]["cwd"]
    except (ValueError, KeyError, TypeError):
        return None
    state = "run"
    for e in lines(path):
        kind = (e.get("payload") or {}).get("type")
        if kind in ("task_complete", "turn_aborted"):
            state = "wait"
        elif kind == "task_started":
            state = "run"
    if state == "run" and age > 180:
        state = "idle"
    return {"app": "CODEX", "project": project(cwd), "state": state}


def desktop_sessions():
    """Les discussions de l'application Claude, par identifiant de journal : pour rouvrir la bonne."""
    out = {}
    for path in glob.glob(HOME + "/.config/Claude/claude-code-sessions/*/*/local_*.json"):
        try:
            with open(path, encoding="utf-8") as f:
                r = json.load(f)
            out[r["cliSessionId"]] = r
        except (OSError, ValueError, KeyError):
            continue
    return out


def sessions():
    now, found, desktop = time.time(), [], desktop_sessions()
    for pattern, read in ((HOME + "/.claude/projects/*/*.jsonl", claude_session),
                          (HOME + "/.codex/sessions/**/*.jsonl", codex_session)):
        for path in glob.glob(pattern, recursive=True):
            try:
                age = now - os.path.getmtime(path)
                if age < 12 * 3600:
                    found.append((age, read, path))
            except OSError:
                continue
    out, seen = [], set()
    for age, read, path in sorted(found, key=lambda x: x[0]):
        try:
            s = read(path, age)
        except OSError:
            continue
        if not s:
            continue
        record = desktop.get(os.path.basename(path).removesuffix(".jsonl")) or {}
        if record.get("isArchived") or (s["app"], s["project"]) in seen:
            continue
        seen.add((s["app"], s["project"]))
        s["id"] = record.get("sessionId", "")
        s["title"] = record.get("title") or s.get("title") or s["project"]
        s["age"] = int(age)
        s["label"] = {"run": "en cours", "wait": "à toi", "idle": "en pause"}[s["state"]]
        s["ago"] = "maintenant" if age < 90 else f"{int(age // 60)} min" if age < 3600 else f"{int(age // 3600)} h"
        out.append(s)
        if len(out) == 3:
            break
    main = antigravity.sessions()
    for s in main:
        age = s["age"]
        s["label"] = {"run": "en cours", "wait": "à toi", "idle": "terminé"}[s["state"]]
        s["ago"] = "maintenant" if age < 90 else f"{age // 60} min" if age < 3600 else f"{age // 3600} h" if age < 86400 else f"{age // 86400} j"
    # Les actifs en tête (au travail ou qui t'attendent), Antigravity en premier parmi eux, puis les autres.
    order = lambda s: (s["state"] == "idle", s["app"] != "ANTIGRAVITY", s["age"])
    return sorted(main + out, key=order)[:5]


RECENT = 3 * 86400  # un échec plus vieux ne concerne plus rien d'actif


def broken():
    """Builds GitHub en échec ces derniers jours."""
    try:
        with open(CACHE + "/ci.json", encoding="utf-8") as f:
            failed = json.load(f)["failed"]
    except (OSError, ValueError, KeyError):
        return []
    return [f for f in failed if time.time() - f.get("when", 0) < RECENT]


def main():
    today = datetime.date.today()
    agents = sessions()
    print(json.dumps({"date": f"{JOURS[today.weekday()]} {today.day} {MOIS[today.month - 1]}",
                      "agents": agents, "failed": broken(), "quota": antigravity.quota()}, ensure_ascii=False))


if __name__ == "__main__":
    main()
