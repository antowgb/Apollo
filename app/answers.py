"""Answering questions with facts only: what Apollo did (the history) and the state of the PC.

"Did you pull?" is read from the history, without a model. The rest goes to the local model, which may
only answer with what it is given. Questions come in French or English, answers are in English.
"""
import datetime
import json
import re

import brain
import control
import extras
import journal
import local
import reflex

DEEDS = [  # (words of the question, action, name)
    (r"\b(?:pull|pulled|commits?|recupere|a jour|mis a jour|fetch(?:ed)?|up to date|updated?)\b", "git_pull", "pull"),
    (r"\b(?:relance|restart|reboot)", "restart_project", "restart"),
    (r"\b(?:arrete|stop|coupe|ferme|close|kill|shut)", "stop_project", "stop"),
    (r"\b(?:lance|demarre|start|launch|run\b|ran\b)", "run_project", "launch"),
    (r"\b(?:deplace|range|move)", "move", "move"),
]


def recent(limit=40):
    try:
        lines = journal.FILE.read_text().splitlines()[-limit:]
        return [json.loads(line) for line in lines]
    except (OSError, ValueError):
        return []


def acted(entry):
    """A request that was carried out, not a question or an ignored sentence."""
    steps = entry.get("ordre")
    return isinstance(steps, list) and any(s.get("action") != "answer" for s in steps)


def ago(when):
    seconds = (datetime.datetime.now() - datetime.datetime.strptime(when, "%Y-%m-%d %H:%M:%S")).total_seconds()
    return "just now" if seconds < 60 else f"{int(seconds // 60)} min ago" if seconds < 3600 else f"at {when[11:16]}"


def deed(said):
    """The answer to "did you do X?", or None if the question is about something else."""
    text = reflex.flat(reflex.heard(said))
    if re.search(r"\b(?:c est (?:fait|bon)|tu viens de faire|tu as fait quoi|t as fait quoi|ca a marche|"
                 r"what did you (?:just )?do|what have you (?:just )?done|did you do (?:it|that)|is (?:it|that) done|did (?:it|that) work)\b", text):
        last = next((e for e in reversed(recent()) if acted(e)), None)
        if not last:
            return "I haven't done anything recently"
        verdict = ("" if re.search(r"\b(?:viens de|quoi|what)\b", text) else "Yes, " if last.get("ok") else "No, ")
        answer = f"{verdict}{ago(last['quand'])}: {last.get('reponse', '')}"
        return answer[:1].upper() + answer[1:]
    if not re.search(r"\b(?:t as|tu as|as tu|t es sur|tu es sur|c est sur|did you|have you|you did|are you sure)\b", text):
        return None
    if re.search(r"\b(?:push|pousse|envoye|sent\b|send\b)", text):
        sent = next((e for e in reversed(recent()) if isinstance(e.get("ordre"), list)
                     and any(s.get("action") == "git_push" for s in e["ordre"])), None)
        # The rest is decided in the window: do not claim it was sent.
        return f"I opened the push window {ago(sent['quand'])}; “project status” tells whether anything is left to push" if sent else "No, I haven't pushed recently"
    found = next(((action, name) for pattern, action, name in DEEDS if re.search(pattern, text)), None)
    if not found:
        return None
    action, name = found
    wanted = {action, "run_project"} if action == "restart_project" else {action}
    for entry in reversed(recent()):
        steps = entry.get("ordre") if isinstance(entry.get("ordre"), list) else []
        if any(s.get("action") in wanted for s in steps):
            told = entry.get("reponse", "")
            mark = {"git_pull": "↓", "stop_project": "■"}.get(action)  # only the part asked about
            told = next((part for part in told.split(" · ") if mark and part.startswith(mark)), told)
            return f"{'Yes' if entry.get('ok') else 'No'}, {ago(entry['quand'])}: {told}"
    return f"No, I haven't done a {name} recently"


def facts(data):
    lines = [f"Time: {datetime.datetime.now():%H:%M}"]
    done = [f"{ago(e['quand'])}: “{e['entendu']}” -> {e.get('reponse', '')}" for e in recent(20) if acted(e)]
    lines.append("Apollo's latest actions:\n" + ("\n".join(done) or "none"))
    lines.append("Running projects: " + (", ".join(e["name"] for e in local.entries() if control.running(e)) or "none"))
    git, sys_, state = data.get("git"), data.get("sys"), data.get("state") or {}
    if git:
        lines.append("Repositories needing attention: " + (", ".join(r["name"] for r in git["attention"][:8]) or "none"))
    if state.get("failed"):
        lines.append("Failing CI builds: " + ", ".join(f.get("workflow", "build") for f in state["failed"][:6]))
    models = (state.get("quota") or {}).get("models") or []
    if models:
        lines.append("Antigravity quota: " + ", ".join(f"{m['name']} {m['left']}%" for m in models[:4]))
    prs = (data.get("remote") or {}).get("prs") or {}
    if prs:
        names = {r["id"]: r["name"] for r in (git or {}).get("repos", [])}
        pr_lines = [f"{names.get(rid, rid)} #{p['number']} {p['title']}" for rid, items in prs.items() for p in items]
        if pr_lines:
            lines.append("Open PRs: " + ", ".join(pr_lines[:6]))
    if sys_:
        lines.append(f"Battery: {sys_['battery']['pct']}%")
    if data.get("disk"):
        lines.append(f"Free disk space: {data['disk']['free_gb']} GB")
    for a in state.get("agents", [])[:4]:
        lines.append(f"Agent {a['app']} on {a['project']}: {a['label']}")
    stats = data.get("stats") or {}
    sales = stats.get("sales")
    if sales:
        lines.append(f"App Store sales ({sales['from']} to {sales['to']}): {sales['week']} downloads (previous 7d: {sales['before']})")
    for a in stats.get("apps", [])[:8]:
        parts = []
        if a.get("impressions") is not None:
            parts.append(f"{a['impressions']} impr")
        if a.get("installs") is not None:
            parts.append(f"{a['installs']} installs")
        elif a.get("downloads"):
            parts.append(f"{a['downloads']} downloads")
        if a.get("conversion") is not None:
            parts.append(f"{a['conversion']}% conv")
        if a.get("rating"):
            parts.append(f"{a['rating']}★ ({a.get('reviews', 0)})")
        if parts:
            lines.append(f"App {a['name']}: {', '.join(parts)}")
    reminders = sorted(extras.pending(), key=lambda i: i["at"])
    if reminders:
        items = [f"{extras.moment(datetime.datetime.fromtimestamp(i['at']))} {i['text']}" for i in reminders[:5]]
        lines.append("Pending reminders: " + " · ".join(items))
    return "\n".join(lines)


def state(said, data):
    """What can be checked on the PC: a server, the battery. The model does not guess it."""
    text = reflex.flat(said)
    if re.search(r"\b(?:tourne|lance|demarre|marche|running|run|started|launched|up)\b", text) \
            and not re.match(r"(?:(?:et|alors|mais|and|so|but) )?(?:t as|tu as|as tu|did you|have you)\b", text):
        for e in local.entries():
            if re.search(rf"\b{re.escape(reflex.flat(e['name']))}\b", text):
                return f"Yes, {e['name']} is running" if control.running(e) else f"No, {e['name']} is stopped"
    if ("batterie" in text or "battery" in text) and data.get("sys"):
        return f"Battery at {data['sys']['battery']['pct']}%"
    return None


def reply(said, data):
    return True, state(said, data) or deed(said) or brain.answer(reflex.heard(said), facts(data))
