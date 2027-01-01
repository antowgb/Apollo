#!/usr/bin/env python3
"""Date, agent sessions, failed builds and quota."""
import datetime
import glob
import json
import os
import re
import time

import antigravity

HOME = os.path.expanduser("~")
CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME", HOME + "/.cache"), "cockpit")
DAYS = ["MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY"]
MONTHS = ["JANUARY", "FEBRUARY", "MARCH", "APRIL", "MAY", "JUNE", "JULY", "AUGUST", "SEPTEMBER", "OCTOBER", "NOVEMBER", "DECEMBER"]


def lines(path, size=200_000):
    """JSON lines from the end of a session log."""
    with open(path, "rb") as f:
        f.seek(max(0, os.path.getsize(path) - size))
        for raw in f.read().splitlines():
            try:
                yield json.loads(raw)
            except ValueError:
                continue


def project(cwd):
    if "scratch-workspaces" in cwd:
        return "No folder"
    return os.path.basename(cwd.rstrip("/")) or "?"


def question(content):
    """What Claude is asking: the question asked, otherwise the last interrogative sentence."""
    if isinstance(content, str):
        content = [{"type": "text", "text": content}]
    for b in reversed([b for b in content or [] if isinstance(b, dict)]):
        if b.get("name") == "AskUserQuestion":
            asked = (b.get("input") or {}).get("questions") or [{}]
            return asked[0].get("question", "")
        if b.get("type") == "text":
            text = re.sub(r"\[([^\]]*)\]\([^)]*\)|[*`#>]+", r"\1", b.get("text") or "")
            # Only if the message ends with a question: a question quoted earlier is not one.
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
    """The Claude app's conversations, by log identifier: to reopen the right one."""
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
        s["label"] = {"run": "running", "wait": "your turn", "idle": "paused"}[s["state"]]
        s["ago"] = "now" if age < 90 else f"{int(age // 60)} min" if age < 3600 else f"{int(age // 3600)} h"
        out.append(s)
        if len(out) == 3:
            break
    main = antigravity.sessions()
    for s in main:
        age = s["age"]
        s["label"] = {"run": "running", "wait": "your turn", "idle": "done"}[s["state"]]
        s["ago"] = "now" if age < 90 else f"{age // 60} min" if age < 3600 else f"{age // 3600} h" if age < 86400 else f"{age // 86400} d"
    # Active ones first (working or waiting for you), Antigravity first among them, then the others.
    order = lambda s: (s["state"] == "idle", s["app"] != "ANTIGRAVITY", s["age"])
    return sorted(main + out, key=order)[:5]


RECENT = 3 * 86400  # an older failure no longer concerns anything active


def broken():
    """GitHub builds that failed in the last few days."""
    try:
        with open(CACHE + "/ci.json", encoding="utf-8") as f:
            failed = json.load(f)["failed"]
    except (OSError, ValueError, KeyError):
        return []
    return [f for f in failed if time.time() - f.get("when", 0) < RECENT]


def main():
    today = datetime.date.today()
    agents = sessions()
    print(json.dumps({"date": f"{DAYS[today.weekday()]}, {MONTHS[today.month - 1]} {today.day}",
                      "agents": agents, "failed": broken(), "quota": antigravity.quota()}, ensure_ascii=False))


if __name__ == "__main__":
    main()
