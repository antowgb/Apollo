"""Tout ce qu'un clic peut faire. APOLLO_DRY=1 décrit l'action sans la lancer."""
import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.parse
from pathlib import Path

from gi.repository import Gdk, Gio, GLib

import apps
import collect
import config
import control
import local
import runner
import dock

HOME = Path.home()
SCRIPTS = collect.SCRIPTS
CACHE = Path(os.environ.get("XDG_CACHE_HOME", HOME / ".cache")) / "cockpit"
DRY = lambda: bool(os.environ.get("APOLLO_DRY"))  # noqa: E731


def repos():
    try:
        return json.loads((CACHE / "repos.json").read_text())["repos"]
    except (OSError, ValueError, KeyError):
        return []


def expect_window():
    """La prochaine fenêtre qui s'ouvre sera agrandie par l'extension GNOME."""
    try:
        collect.bus_call("org.gnome.Shell", "/org/apollo/Windows", "org.apollo.Windows", "ExpectWindow")
    except GLib.Error:
        pass  # extension absente, ou pas encore rechargée


def spawn(argv, label, maximize=True):
    if not shutil.which(argv[0]) and not os.access(argv[0], os.X_OK):
        return False, f"Introuvable : {argv[0]}"
    if DRY():
        return True, "DRY " + json.dumps(argv, ensure_ascii=False)
    folder = os.path.isdir(argv[-1]) and argv[0] == "xdg-open"  # les dossiers gardent leur taille habituelle
    if maximize and not folder and (argv[0] in ("google-chrome", "xdg-open", "gnome-text-editor", "gnome-control-center") or "obsidian" in argv[0]):
        expect_window()
    subprocess.Popen(argv, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return True, label


def launch_app(app_id):
    app = apps.installed().get(app_id)
    if not app:
        return False, f"Application introuvable : {app_id}"
    if DRY():
        return True, f"DRY app {app_id} -> {app.get_commandline()}"

    if focus(lambda w: w["app"] == app_id):
        return True, ""

    def go():
        context = Gdk.Display.get_default().get_app_launch_context()
        context.set_timestamp(Gdk.CURRENT_TIME)
        if "ptyxis" not in app_id.lower():  # un terminal garde sa taille
            expect_window()
        try:
            app.launch([], context)
        except GLib.Error as exc:
            print("lancement:", exc.message, flush=True)
        return False

    GLib.idle_add(go)
    return True, f"Ouverture de {app.get_display_name()}"


def focus(match):
    """Revient sur la première fenêtre ouverte qui convient (et sur son bureau)."""
    found = next((w for w in (collect.windows() or {}).get("windows", []) if match(w)), None)
    if not found:
        return False
    if not DRY():
        window(str(found["id"]))
    return True


def browser_window(match=lambda w: True):
    """Une fenêtre à onglets du navigateur par défaut, la dernière utilisée d'abord."""
    default = Gio.AppInfo.get_default_for_uri_scheme("https")
    name = default.get_id() if default else ""
    # Les fenêtres « application » de Chrome (chrome-…) n'ont pas d'onglets.
    return focus(lambda w: w["app"] == name and not w.get("wm", "").startswith("chrome-") and match(w))


def web(url, label, titles=()):
    """Un onglet dans la fenêtre du navigateur déjà ouverte ; une fenêtre s'il n'y en a pas."""
    if titles and browser_window(lambda w: any(t in w["title"] for t in titles)):
        return True, ""  # la page est déjà à l'écran
    return open_uri(url, label)


def open_uri(uri, label):
    # Passer la fenêtre devant avant : c'est elle qui reçoit l'onglet.
    reused = uri.startswith(("http://", "https://")) and browser_window()
    return spawn(["xdg-open", uri], label, maximize=not reused)


CLAUDE = "com.anthropic.Claude.desktop"


def claude(url, label):
    """Ouvre un lien claude:// puis amène la fenêtre de Claude devant."""
    app = apps.installed().get(CLAUDE)
    if not app:
        return False, "Claude n'est pas installé"
    if DRY():
        return True, f"DRY claude {url}"

    def go():
        context = Gdk.Display.get_default().get_app_launch_context()
        context.set_timestamp(Gdk.CURRENT_TIME)
        try:
            app.launch_uris([url], context)
        except GLib.Error as exc:
            print("lancement:", exc.message, flush=True)
        GLib.timeout_add(700, lambda: focus(lambda w: w["app"] == CLAUDE) and False)
        return False

    GLib.idle_add(go)
    return True, label


def claude_open(session_id):
    """La discussion demandée ; sans identifiant connu, simplement l'application."""
    if not re.fullmatch(r"local_[A-Za-z0-9-]{1,64}", session_id):
        return launch_app(CLAUDE)
    return claude(f"claude://code/continue?session={session_id}&source=desktop_action", "Discussion ouverte dans Claude")


def pull(path, name):
    """Récupère les commits, en avance rapide seulement : jamais de fusion ni de fichier écrasé."""
    if DRY():
        return True, f"DRY pull {name}"
    try:
        done = subprocess.run(["git", "-C", path, "pull", "--ff-only"], capture_output=True, text=True, timeout=60,
                              env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_SSH_COMMAND": "ssh -o BatchMode=yes", "LC_ALL": "C"})
    except (OSError, subprocess.TimeoutExpired):
        return False, f"{name} : GitHub ne répond pas"
    if done.returncode == 0:
        return True, f"{name} est à jour"
    why = done.stderr.lower()
    if "would be overwritten" in why:
        return False, f"{name} : tes fichiers modifiés seraient écrasés, rien n'a été fait"
    if "fast-forward" in why or "divergent" in why:
        return False, f"{name} : tu as aussi des commits locaux, rien n'a été fait"
    return False, f"{name} : récupération impossible, rien n'a été fait"


def project(kind, repo_id):
    repo = next((r for r in repos() if r["id"] == repo_id), None)
    if not repo or not os.path.isdir(repo["path"]):
        return False, "Projet introuvable"
    path, name = repo["path"], repo["name"]
    if kind == "ship":
        return spawn([str(SCRIPTS / "git-quick-ship.sh"), "--id", repo_id], f"Relecture de {name}")
    if kind == "pull":
        return pull(path, name)
    title = f"Apollo · {name}"
    if kind == "antigravity":
        return launch_app("antigravity.desktop")
    if kind == "claude":
        return claude("claude://code/new?folder=" + urllib.parse.quote(path), f"Nouvelle discussion Claude dans {name}")
    if kind == "terminal" and focus(lambda w: w["title"] == title):
        return True, ""
    if kind == "files" and focus(lambda w: "Nautilus" in w["app"] and w["title"] == os.path.basename(path)):
        return True, ""
    if kind == "terminal":
        return spawn(["ptyxis", "--new-window", "-T", title, "-d", path], f"Terminal dans {name}")
    if kind == "files":
        return open_uri(path, f"Dossier {name}")
    if kind == "github":
        url = subprocess.run(["git", "-C", path, "remote", "get-url", "origin"], capture_output=True, text=True).stdout.strip()
        url = url.replace("git@github.com:", "https://github.com/").removesuffix(".git")
        if not url.startswith("https://"):
            return False, f"{name} n'a pas de dépôt en ligne"
        return web(url, f"{name} sur GitHub", (path.rsplit("/", 1)[-1] + " ·", "/" + name))
    return False, "Action inconnue"


def start_local(name):
    """Un projet local : s'il tourne, on l'affiche ; sinon on le lance et on ouvre sa page quand il répond."""
    e = next((x for x in local.entries() if x["name"] == name), None)
    if not e:
        return False, "Projet introuvable"
    title = f"Apollo · {name} (local)"
    found = local.listening()
    ports = local.ports_of(e, found)
    if ports:
        if e["port"]:
            return web(local.url_of(e, ports), name)
        return (True, "") if focus(lambda w: w["title"] == title) else (True, f"{name} tourne déjà")
    busy = next((p for p in [e["port"], *e.get("needs", [])] if p and any(port == p for port, _ in found)), None)
    if busy:
        return False, f"{name} : le port {busy} est déjà pris, arrête d'abord l'autre programme"
    # Un terminal déjà ouvert pour ce projet reprend ; sinon un onglet à côté des autres, ou une fenêtre.
    if control.busy(e):
        return True, f"{name} tourne déjà"
    if control.terminal(e) and not DRY():
        control.order(e, "run")
        done = True, f"Relancement de {name}"
    else:
        where = "--tab" if control.any_terminal() else "--new-window"
        done = spawn(["ptyxis", where, "-T", title, "-d", str(local.PROJECTS / e["dir"]), "--",
                      "python3", runner.__file__, control.slug(e), e["command"]], f"Lancement de {name}")
    if done[0] and e["port"] and not DRY():
        threading.Thread(target=open_when_ready, args=(e,), daemon=True).start()
    return done


def open_when_ready(e):
    for _ in range(300):  # dix minutes : le premier lancement peut devoir tout construire
        time.sleep(2)
        ports = local.ports_of(e, local.listening())
        if ports:
            time.sleep(1)
            web(local.url_of(e, ports), e["name"])
            collect.refresh()
            return


def note(rel_id):
    focus(lambda w: "obsidian" in w["app"].lower())
    return spawn([str(SCRIPTS / "obsidian-sync.py"), "open-id", rel_id], "Note ouverte dans Obsidian")


def download(name):
    folder = Path(GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD) or HOME / "Downloads")
    path = folder / Path(name).name
    return open_uri(str(path), f"Ouverture de {path.name}") if path.exists() else (False, "Fichier disparu")


def kill(arg):
    kind, _, value = arg.partition(" ")
    if not value.isdigit():
        return False, "Processus inconnu"
    script = ["sys-status.sh", "kill-port"] if kind == "port" else ["ops-status.sh", "proc-kill"]
    return spawn([str(SCRIPTS / script[0]), script[1], value], "")


def port(number):
    return web(f"http://localhost:{int(number)}/", f"localhost:{int(number)}") if number.isdigit() else (False, "Port invalide")


def window(number):
    if not number.isdigit():
        return False, "Fenêtre inconnue"
    if DRY():
        return True, f"DRY fenêtre {number}"
    collect.bus_call("org.gnome.Shell", "/org/apollo/Windows", "org.apollo.Windows", "Activate",
                     GLib.Variant("(u)", (int(number),)))
    return True, ""


def screenshot():
    """Outil de capture de GNOME. L'appel doit venir d'un processus qui reste connecté."""
    if DRY():
        return True, "DRY capture d'écran (portail)"
    collect.bus_call("org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop",
                     "org.freedesktop.portal.Screenshot", "Screenshot",
                     GLib.Variant("(sa{sv})", ("", {"interactive": GLib.Variant("b", True)})))
    return True, ""


def monitor():
    for app_id, app in apps.installed().items():
        if any(k in app_id.lower() for k in ("systemmonitor", "system-monitor", "resources", "usage")):
            return launch_app(app_id)
    return spawn(["ptyxis", "--new-window", "--", "top"], "Moniteur système")


def session(_):
    """« Démarrer ma journée » : les applications choisies dans les réglages."""
    wanted = config.load().get("session", [])
    results = [launch_app(a) for a in wanted]
    good = sum(1 for ok, _ in results if ok)
    if DRY():
        return all(ok for ok, _ in results), " | ".join(t for _, t in results)
    return good == len(wanted), f"Session : {good}/{len(wanted)} applications lancées"


WEB = {"github": ("https://github.com/", ("GitHub",)), 
       "mail": ("https://mail.google.com/", ("Gmail", "- Mail")), "calendar": ("https://calendar.google.com/", ("Agenda",)),
       "appstore": ("https://appstoreconnect.apple.com/", ("App Store Connect",)),
       **{k: (v["url"], tuple(v.get("titles", ()))) for k, v in config.load().get("links", {}).items()}}
SYSTEM_APPS = {"files": "org.gnome.Nautilus.desktop", "terminal": "org.gnome.Ptyxis.desktop", "settings": "org.gnome.Settings.desktop"}
SYSTEM = {"files": (["xdg-open", str(HOME)], "Fichiers"),
          "projects": (["xdg-open", str(config.projects_dir())], "Dossier des projets"),
          "downloads": (["xdg-open", str(HOME / "Downloads")], "Téléchargements"),
          "terminal": (["ptyxis", "--new-window"], "Nouveau terminal"),
          "settings": (["gnome-control-center"], "Paramètres"),
          "lock": (["loginctl", "lock-session"], "Écran verrouillé")}


def run(name, arg):
    try:
        if name == "claude.open":
            return claude_open(arg)
        if name == "app":
            return launch_app(arg)
        if name.startswith("project."):
            return project(name.split(".", 1)[1], arg)
        if name == "web":
            return web(WEB[arg][0], arg.title(), WEB[arg][1]) if arg in WEB else (False, "Lien inconnu")
        if name == "system" and arg == "screenshot":
            return screenshot()
        if name == "system" and arg == "monitor":
            return monitor()
        if name == "system" and arg in SYSTEM_APPS:
            return launch_app(SYSTEM_APPS[arg])
        if name == "system":
            return spawn(*SYSTEM[arg]) if arg in SYSTEM else (False, "Action inconnue")
        if name == "dock":
            found = dock.target(arg)
            return run(*found) if found else (False, "Élément inconnu")
        if name == "web.url":
            return web(arg, urllib.parse.urlsplit(arg).netloc)
        if name == "dock.edit":
            return dock.edit(arg)
        if name == "dock.add":
            return dock.add(arg)
        if name == "search.web":
            return open_uri("https://duckduckgo.com/?q=" + urllib.parse.quote_plus(arg), "Recherche web")
        handler = {"note": note, "download": download, 
                   "kill": kill, "port": port, "session": session, "window": window, "keys": keys, "local": start_local}.get(name)
        return handler(arg) if handler else (False, f"Action inconnue : {name}")
    except Exception as exc:
        return False, str(exc)


def keys(_):
    """Ouvre le fichier des clés dans l'éditeur de texte."""
    path = str(HOME / ".config/apollo/keys.json")
    if shutil.which("gnome-text-editor"):
        return spawn(["gnome-text-editor", path], "Fichier des clés ouvert")
    return open_uri(path, "Fichier des clés ouvert")


def search(query):
    q = query.strip().lower()
    if not q:
        return []
    out = []
    for app_id, app in apps.installed().items():
        name = app.get_display_name()
        if q in name.lower():
            out.append({"kind": "APP", "label": name, "act": "app", "arg": app_id, "rank": 0 if name.lower().startswith(q) else 1})
    for r in repos():
        if q in r["name"].lower():
            out.append({"kind": "PROJET", "label": r["name"], "act": "project.files", "arg": r["id"], "rank": 0 if r["name"].lower().startswith(q) else 1})
    for key, (_, label) in SYSTEM.items():
        if q in label.lower() and key != "lock":
            out.append({"kind": "PC", "label": label, "act": "system", "arg": key, "rank": 2})
    for key in WEB:
        if q in key:
            out.append({"kind": "WEB", "label": key.title(), "act": "web", "arg": key, "rank": 2})
    out.sort(key=lambda x: (x["rank"], x["label"].lower()))
    out = out[:6]
    out.append({"kind": "WEB", "label": f"Chercher « {query.strip()} »", "act": "search.web", "arg": query.strip()})
    return out
