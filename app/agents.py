"""La dictée parle à l'application Antigravity par son serveur local (127.0.0.1) : nouvelle discussion
ou suite d'une ancienne, visibles toutes au même endroit. Le jeton est celui qu'elle écrit pour ses clients."""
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
    """Les dépôts connus d'Apollo et les dossiers du dossier des projets : nom → chemin."""
    root = config.projects_dir()
    found = {p.name: str(p) for p in root.iterdir() if p.is_dir() and not p.name.startswith((".", "node_"))} if root.is_dir() else {}
    found.update({r["name"]: r["path"] for r in actions.repos()})
    return dict(sorted(found.items(), key=lambda x: x[0].lower()))


def conversations(path):
    """Les discussions de l'application, la plus récente d'abord ; celles du projet si path est donné."""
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
            out.append({"id": key, "label": title or " ".join((preview or "").split())[:60] or "Sans titre"})
    return out


def folder(uri):
    return urllib.parse.unquote(urllib.parse.urlsplit(uri).path).rstrip("/")


def history(path, about=""):
    """Douze discussions : les plus récentes, ou celles dont le titre ressemble le plus au sujet demandé."""
    out = conversations(path)
    wanted = {voice_intent.sound(w) for w in about.split() if len(w) > 3}
    if wanted:
        out.sort(key=lambda c: -len(wanted & {voice_intent.sound(w) for w in c["label"].replace("'", " ").split()}))
    return out[:12]


def server():
    """Adresse et jeton de l'application ouverte, ou None."""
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
        raise OSError("Antigravity ne répond pas")
    request = urllib.request.Request(
        f"{base}/exa.language_server_pb.LanguageServerService/{method}", data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Connect-Protocol-Version": "1", "X-Codeium-Csrf-Token": token})
    with urllib.request.urlopen(request, timeout=30) as answer:
        return json.load(answer)


def show():
    """L'application au premier plan ; lancée si besoin, et on attend son serveur."""
    ok, text = actions.launch_app(APP)
    if not ok:
        raise OSError(text)
    for _ in range(60):
        try:
            call("ListProjects", {})
            return
        except OSError:
            time.sleep(1)
    raise OSError("Antigravity ne répond pas")


def project_id(path):
    """Le projet Antigravity posé sur ce dossier."""
    for key in call("ListProjects", {}).get("projectIds", []):
        found = call("ReadProject", {"id": key})
        resources = found.get("project", found).get("projectResources", {}).get("resources", [])
        if any(folder(r.get("folderUri") or r.get("gitFolder", {}).get("folderUri", "")) == path for r in resources):
            return key
    return None


def settings():
    """Le modèle et le type d'agent de ta dernière discussion dans l'application."""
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
    raise OSError("Envoie d'abord un message dans Antigravity, pour qu'Apollo connaisse ton modèle")


def send(conversation, prompt):
    model, spec = settings()
    body = {"cascadeId": conversation, "items": [{"text": prompt}], "clientType": "CHAT_CLIENT_REQUEST_STREAM_CLIENT_TYPE_IDE",
            # Aucune permission n'est ajoutée ici : les réglages du projet s'appliquent.
            "cascadeConfig": {"plannerConfig": {"requestedModel": {"model": model}, "planExecuteConfig": {"executionModel": model}}}}
    if spec:
        body["customAgentSpec"] = spec
    call("SendUserCascadeMessage", body)


def launch(project, session, prompt, quiet=False):
    """session vide : nouvelle discussion. project vide : sans projet."""
    path = projects().get(project) if project else None
    prompt = prompt.strip()
    if project and not path:
        return False, "Projet introuvable"
    old = next((c for c in conversations(path) if c["id"] == session), None) if session else None
    if session and not old:
        return False, "Discussion introuvable"
    name = project or "sans projet"
    if actions.DRY():
        return True, f"DRY antigravity {name} {session or 'nouvelle'} {prompt!r}"
    if not (quiet and server()):  # en arrière-plan : on ne passe pas devant
        show()
    if not prompt:
        return True, "Antigravity ouvert"
    if old:
        send(old["id"], prompt)
        return True, f"Envoyé dans « {old['label']} »"
    start = {"source": "CORTEX_TRAJECTORY_SOURCE_CASCADE_CLIENT", "trajectoryType": "CORTEX_TRAJECTORY_TYPE_CASCADE"}
    known = project_id(path) if path else None
    if known:
        start["projectEnvConfig"] = {"projectId": known, "defaultProjectEnvironment": {}}
    else:
        start["projectEnvConfig"] = {"projectId": NO_PROJECT}
        if path:  # un dossier que l'application ne connaît pas encore comme projet
            start["workspaceUris"] = [Path(path).as_uri()]
    send(call("StartCascade", start)["cascadeId"], prompt)
    return True, f"Discussion créée · {name}"
