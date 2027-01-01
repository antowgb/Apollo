"""The local model (Ollama, 127.0.0.1) splits a request into steps. It does nothing itself:
it picks from the closed list in tools.py, which commands.py checks before acting."""
import json
import os
import re
import threading
import urllib.request

import tools
import voice_intent

URL = os.environ.get("APOLLO_OLLAMA", "http://127.0.0.1:11434") + "/api/chat"
MODEL = os.environ.get("APOLLO_MODEL", "qwen3.5:4b")

SYSTEM = """You split the user's request (French or English, transcribed from voice) into steps, in order. Answer in JSON.
A single step if the request holds a single action. Never add a step that was not asked for.
Write only the useful fields. Copy names and words from the request exactly as said: never translate them.
Tools:
{tools}
Folders: Téléchargements (Downloads), Documents, Images (Pictures), Vidéos (Videos), Musique (Music), Bureau (Desktop), or a project name.
Never make up a file or folder name that was not said.
The transcription sometimes writes "poule" or "pool" for "pull" (git_pull). Do not forget any step that was asked for.
The context says what was being talked about: "le", "la", "ce projet", "it", "that project" refer to it.
Examples:
"arrête Atlas, récupère les commits et relance" {"steps":[{"action":"stop_project","target":"Atlas"},{"action":"git_pull","target":"Atlas"},{"action":"run_project","target":"Atlas"}]}
"déplace le dernier PDF dans Documents" {"steps":[{"action":"move","value":"pdf","source":"Téléchargements","dest":"Documents"}]}
"combien de téléchargements de mes applis" {"steps":[{"action":"info","value":"apps"}]}
"dans dix minutes faudra que j'appelle Paul" {"steps":[{"action":"remind","value":"600","query":"appeler Paul"}]}
"stop Atlas, grab the new commits and start it again" {"steps":[{"action":"stop_project","target":"Atlas"},{"action":"git_pull","target":"Atlas"},{"action":"run_project","target":"Atlas"}]}
"move the latest PDF to Documents" {"steps":[{"action":"move","value":"pdf","source":"Downloads","dest":"Documents"}]}
"I have to call Paul in ten minutes" {"steps":[{"action":"remind","value":"600","query":"call Paul"}]}
Known projects: {projects}."""


def ask(body, timeout):
    request = urllib.request.Request(URL, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as answer:
        return json.load(answer)


def warm():
    """Loads the model while the user is still talking."""
    def load():
        try:
            ask({"model": MODEL, "messages": [], "keep_alive": "5m"}, 60)
        except (OSError, ValueError):
            pass

    threading.Thread(target=load, daemon=True).start()


def understand(said, projects, context=""):
    system = SYSTEM.replace("{tools}", tools.guide()).replace("{projects}", ", ".join(projects))
    user = f"Context: {context}\nRequest: {said}" if context else said
    answer = ask({"model": MODEL, "stream": False, "think": False, "format": tools.schema(), "keep_alive": "5m",
                  "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 400},
                  "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}, 90)
    steps = [check(step, said) for step in json.loads(answer["message"]["content"])["steps"][:5]]
    return [{"action": "unknown"}] if sprayed(steps, said) else steps


def sprayed(steps, said):
    """The same action on several projects none of which was said: the model embroidered on noise."""
    targets = {s["target"] for s in steps if s.get("target")}
    if len(targets) < 2 or len({s["action"] for s in steps}) > 1 or re.search(r"\b(tous|toutes|tout|chaque|all|every|each|everything)\b", said, re.I):
        return False
    heard = voice_intent.sound(said)
    return not any(voice_intent.sound(t) in heard for t in targets)


DECIDE = """You carry out a request one step at a time. The request is in French or English. At each turn, pick ONE action, in JSON.
- A fact is missing to decide: look (project_status, repo_state, info, find_files).
- The condition is met according to the results: do the planned step.
- The condition is not met, or everything is done: finish.
Never redo an action already done. Trust only the results.
To know whether a project is running: project_status, never repo_state. repo_state says whether there are modified files, commits to push or to pull.
info gives value=heure (time), batterie (battery), disque (disk), agents, projets (projects), builds. find_files says which folder a file is in.
Which tool for which condition:
"si X tourne", "s'il est arrêté", "if X is running", "if it is stopped" -> project_status of X
"s'il y a des commits", "s'il reste à envoyer", "si c'est modifié", "if there are commits", "if something is left to push", "if it is modified" -> repo_state of X
"si la batterie…", "if the battery…" -> info batterie ; "s'il est tard", "if it is late" -> info heure ; "si un build a échoué", "if a build failed" -> info builds"""


def decide(said, trace, allowed, context="", retry=False, projects=()):
    """One turn of the loop: the next step, or None when finished."""
    lines = [f"Request: {said}"]
    if context:
        lines.append(f"Context: {context}")
    lines.append("Results:\n" + ("\n".join(f"- {brief(s)} -> {'' if ok else 'FAILED: '}{text}" for s, ok, text in trace) or "none, look first"))
    if allowed:
        lines.append("Planned steps, to do only if the condition is met:\n" + "\n".join("- " + brief(s) for s in allowed))
    if retry:
        lines.append("The file was not there. Find where it is with find_files, then redo the step with source=the right folder.")
    answer = ask({"model": MODEL, "stream": False, "think": False, "format": tools.choices(allowed, projects, retry), "keep_alive": "5m",
                  "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 120},
                  "messages": [{"role": "system", "content": DECIDE}, {"role": "user", "content": "\n".join(lines)}]}, 90)
    step = json.loads(answer["message"]["content"])
    return None if step["action"] == "finish" else step


def brief(step):
    return json.dumps({k: v for k, v in step.items() if v not in ("", None, False) and k not in ("file", "paths")}, ensure_ascii=False)


ANSWER = """You are Apollo, this computer's assistant. The user's question is in French or English. Always answer in English,
in one sentence of twenty words at most, without pleasantries, only about what is asked. Use only the facts below;
if they are not enough, answer "I don't know"."""


def answer(said, facts):
    reply = ask({"model": MODEL, "stream": False, "think": False, "keep_alive": "5m",
                 "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 90},
                 "messages": [{"role": "system", "content": ANSWER}, {"role": "user", "content": f"{facts}\n\nQuestion: {said}"}]}, 90)
    return reply["message"]["content"].strip() or "I don't know"


# "all right", "at all" and "that's all" say nothing about files.
EVERY = r"\b(?:tous|toutes|every|(?<!at )(?<!that's )all(?! right))\b"
PLURAL = r"\b(?:les|mes|my|these|those)\b|\bthe (?!(?:last|latest) )\w+s\b"
DAYS = {"day before yesterday": "avant-hier", "yesterday": "hier", "today": "aujourd'hui"}


def check(step, said):
    """What the model does not decide alone: touching several files, or another date."""
    if step.get("all") and not (re.search(EVERY, said, re.I) or re.search(PLURAL, said, re.I)):
        step["all"] = False
    if step.get("action") in ("move", "trash") and re.search(EVERY, said, re.I):
        step["all"] = True
    if step.get("action") == "stop_project" and str(step.get("target", "")).lower() in ("all", "everything"):
        step["target"] = "tout"
    if step.get("action") in ("move", "trash", "open_file", "rename"):
        if re.search(r"\b(?:captures?|screen ?shots?)\b", said, re.I):
            step.update(source="Captures", value="image", query="")
        day = re.search(r"\b(avant.hier|hier|aujourd.?hui|day before yesterday|yesterday|today)\b", said, re.I)
        step["day"] = DAYS.get(day.group(1).lower(), day.group(1).lower()) if day else ""
    return step
