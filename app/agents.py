"""Dictation talks to the Antigravity app through its local server (127.0.0.1): a new conversation
or the continuation of an old one, all visible in the same place. The token is the one it writes for its clients."""
import glob
import json
import os
import sqlite3
import time
import urllib.parse
import urllib.request
from pathlib import Path

import actions
import config
import voice_intent

HOME = Path.home()
DATA = HOME / ".gemini/antigravity"
APP = "antigravity.desktop"
NO_PROJECT = "outside-of-project"


def projects():
    """The repositories Apollo knows and the folders of the projects folder: name → path."""
    root = config.projects_dir()
    found = {p.name: str(p) for p in root.iterdir() if p.is_dir() and not p.name.startswith((".", "node_"))} if root.is_dir() else {}
    found.update({r["name"]: r["path"] for r in actions.repos()})
    return dict(sorted(found.items(), key=lambda x: x[0].lower()))


def conversations(path):
    """The app's conversations, most recent first; those of the project if path is given."""
    try:
        db = sqlite3.connect(f"file:{DATA}/conversation_summaries.db?mode=ro", uri=True, timeout=1)
        rows = db.execute("select conversation_id, title, preview, workspace_uris from conversation_summaries "
                          "where nesting_depth = 0 and killed = 0 order by last_modified_time desc").fetchall()
        db.close()
    except sqlite3.Error:
        return []
    out = []
    for key, title, preview, uris in rows:
        try:
            cwd = folder((json.loads(uris or "[]") or [""])[0])
        except ValueError:
            cwd = ""
        if path is None or cwd == path:
            out.append({"id": key, "label": title or " ".join((preview or "").split())[:60] or "Untitled"})
    return out


def folder(uri):
    return urllib.parse.unquote(urllib.parse.urlsplit(uri).path).rstrip("/")


def history(path, about=""):
    """Twelve conversations: the most recent, or those whose title is closest to the requested topic."""
    out = conversations(path)
    wanted = {voice_intent.sound(w) for w in about.split() if len(w) > 3}
    if wanted:
        out.sort(key=lambda c: -len(wanted & {voice_intent.sound(w) for w in c["label"].replace("'", " ").split()}))
    return out[:12]


def server():
    """Address and token of the running app, or None."""
    for file in glob.glob(str(DATA / "daemon/hub_*.json")):
        try:
            hub = json.loads(Path(file).read_text())
            os.kill(int(hub["pid"]), 0)
            return f"http://127.0.0.1:{int(hub['httpPort'])}", hub["csrfToken"]
        except (OSError, ValueError, KeyError):
            continue
    return None


def call(method, body):
    base, token = server() or (None, None)
    if not base:
        raise OSError("Antigravity is not responding")
    request = urllib.request.Request(
        f"{base}/exa.language_server_pb.LanguageServerService/{method}", data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Connect-Protocol-Version": "1", "X-Codeium-Csrf-Token": token})
    with urllib.request.urlopen(request, timeout=30) as answer:
        return json.load(answer)


def show():
    """Brings the app to the front; starts it if needed and waits for its server."""
    ok, text = actions.launch_app(APP)
    if not ok:
        raise OSError(text)
    for _ in range(60):
        try:
            call("ListProjects", {})
            return
        except OSError:
            time.sleep(1)
    raise OSError("Antigravity is not responding")


def project_id(path):
    """The Antigravity project set on this folder."""
    for key in call("ListProjects", {}).get("projectIds", []):
        found = call("ReadProject", {"id": key})
        resources = found.get("project", found).get("projectResources", {}).get("resources", [])
        if any(folder(r.get("folderUri") or r.get("gitFolder", {}).get("folderUri", "")) == path for r in resources):
            return key
    return None


def settings():
    """The model and agent type of your last conversation in the app."""
    for conversation in conversations(None)[:15]:
        try:
            steps = call("GetCascadeTrajectorySteps", {"cascadeId": conversation["id"]}).get("steps", [])
        except OSError:
            continue
        for step in reversed(steps):
            said = step.get("userInput", {})
            planner = said.get("userConfig", {}).get("plannerConfig", {})
            model = planner.get("requestedModel", {}).get("model") or planner.get("planModel")
            if model:
                return model, said.get("userAgentSpec")
    raise OSError("Send a message in Antigravity first, so Apollo knows which model you use")


def send(conversation, prompt):
    model, spec = settings()
    body = {"cascadeId": conversation, "items": [{"text": prompt}], "clientType": "CHAT_CLIENT_REQUEST_STREAM_CLIENT_TYPE_IDE",
            # No permission is added here: the project's settings apply.
            "cascadeConfig": {"plannerConfig": {"requestedModel": {"model": model}, "planExecuteConfig": {"executionModel": model}}}}
    if spec:
        body["customAgentSpec"] = spec
    call("SendUserCascadeMessage", body)


def launch(project, session, prompt, quiet=False):
    """Empty session: new conversation. Empty project: no project."""
    path = projects().get(project) if project else None
    prompt = prompt.strip()
    if project and not path:
        return False, "Project not found"
    old = next((c for c in conversations(path) if c["id"] == session), None) if session else None
    if session and not old:
        return False, "Conversation not found"
    name = project or "no project"
    if actions.DRY():
        return True, f"DRY antigravity {name} {session or 'new'} {prompt!r}"
    if not (quiet and server()):  # in the background: do not come to the front
        show()
    if not prompt:
        return True, "Antigravity opened"
    if old:
        send(old["id"], prompt)
        return True, f"Sent to “{old['label']}”"
    start = {"source": "CORTEX_TRAJECTORY_SOURCE_CASCADE_CLIENT", "trajectoryType": "CORTEX_TRAJECTORY_TYPE_CASCADE"}
    known = project_id(path) if path else None
    if known:
        start["projectEnvConfig"] = {"projectId": known, "defaultProjectEnvironment": {}}
    else:
        start["projectEnvConfig"] = {"projectId": NO_PROJECT}
        if path:  # a folder the app does not know as a project yet
            start["workspaceUris"] = [Path(path).as_uri()]
    send(call("StartCascade", start)["cascadeId"], prompt)
    return True, f"Conversation created · {name}"
