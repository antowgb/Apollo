"""Les projets lancés en un clic : la clé « local » des réglages, puis ceux reconnus dans le dossier des projets."""
import json
import os
import re
import subprocess
from pathlib import Path

import config

PROJECTS = config.projects_dir()
# Des agents et des éditeurs travaillent dans un projet et écoutent un port : ce ne sont pas ses serveurs.
AGENTS = {"claude", "codex", "gemini", "antigravity", "agy", "language_server", "code"}


def entry(name, folder, command, port=None, path="", needs=()):
    """`port` : la page à ouvrir. `needs` : autres ports que la commande occupe et qui doivent être libres."""
    return {"name": name, "dir": folder, "command": command, "port": port, "path": path, "needs": list(needs)}


def entries():
    cfg = config.load()
    listed = [entry(e["name"], e.get("dir", e["name"]), e["command"], e.get("port"), e.get("path", ""), e.get("needs", ()))
              for e in cfg.get("local", [])]
    if cfg.get("local_autodetect", True):
        listed += found_projects({e["dir"] for e in listed})
    return [e for e in listed if (PROJECTS / e["dir"]).is_dir()]


def found_projects(known):
    """Un projet ajouté au dossier apparaît tout seul s'il dit comment se lancer (Expo, ou `npm run dev`)."""
    found = []
    for f in sorted(PROJECTS.glob("*/package.json")):
        name = f.parent.name
        if name in known or not (f.parent / ".git").exists():
            continue
        try:
            data = json.loads(f.read_text())
            deps = {**data.get("dependencies", {}), **data.get("devDependencies", {})}
            if "expo" in deps:
                found.append(entry(name, name, "npm start"))
            elif "dev" in data.get("scripts", {}):
                found.append(entry(name, name, "npm run dev", 3000 if "next" in deps else 5173 if "vite" in deps else None))
        except (OSError, ValueError, TypeError, AttributeError):
            pass
    return found


def is_agent(pid):
    """Vrai pour un agent ou un éditeur, lancé directement ou par node, python…"""
    try:
        names = [Path(f"/proc/{pid}/comm").read_text().strip()]
        names += [os.path.basename(a.decode(errors="ignore")) for a in Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")[:2]]
    except OSError:
        return False
    return any(n in AGENTS for n in names)


def listening():
    """[(port, dossier du programme qui écoute)] pour les programmes de l'utilisateur."""
    out = subprocess.run(["ss", "-ltnpH"], capture_output=True, text=True, timeout=5).stdout
    found = []
    for line in out.splitlines():
        port = int(line.split()[3].rsplit(":", 1)[1])
        for pid in re.findall(r"pid=(\d+)", line) or [""]:
            try:
                # Sans dossier, le port reste compté comme pris mais n'appartient à aucun projet.
                cwd = os.readlink(f"/proc/{pid}/cwd") if pid and not is_agent(pid) else ""
            except OSError:
                cwd = ""
            found.append((port, cwd))
    return found


def ports_of(e, found):
    root = str(PROJECTS / e["dir"])
    return sorted({port for port, cwd in found if cwd == root or cwd.startswith(root + "/")})


def url_of(e, ports):
    """La page à ouvrir : le port prévu s'il écoute, sinon celui qu'a pris le serveur."""
    if not e["port"]:
        return ""
    port = e["port"] if e["port"] in ports else (ports[0] if ports else e["port"])
    return f"http://127.0.0.1:{port}{e['path']}"


def status():
    found = listening()
    return [{"name": e["name"], "running": bool(ports_of(e, found))} for e in entries()]
