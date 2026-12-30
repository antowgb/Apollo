"""La barre du bas : éléments disponibles, ceux affichés (clé « dock » des réglages) et leurs modifications."""
import json
import re

import apps
import config

BUILTIN = {
    "files": ("⌂", "FICHIERS", ("system", "files")),
    "terminal": ("❯", "TERMINAL", ("system", "terminal")),
    "mail": ("✉", "MAIL", ("web", "mail")),
    "calendar": ("▦", "AGENDA", ("web", "calendar")),
    "github": ("⎇", "GITHUB", ("web", "github")),
    "portfolio": ("◎", "PORTFOLIO", ("web", "portfolio")),
    "appstore": ("A", "APP STORE", ("web", "appstore")),
    "screenshot": ("⛶", "CAPTURE", ("system", "screenshot")),
    "monitor": ("∿", "MONITEUR", ("system", "monitor")),
    "settings": ("⚙", "RÉGLAGES", ("system", "settings")),
    "lock": ("⏻", "VERROU", ("system", "lock")),
    "reload": ("↻", "RECHARGER", ("reload", "")),
}
DEFAULT = [k for k in BUILTIN if k not in ("calendar", "monitor")]


def catalog(cfg):
    items = {k: {"id": k, "icon": i, "name": n, "do": d} for k, (i, n, d) in BUILTIN.items()
             if k != "portfolio" or "portfolio" in cfg.get("links", {})}
    for c in cfg.get("dock_custom", []):
        do = ("web.url", c["url"]) if "url" in c else ("app", c["app"])
        items[c["id"]] = {"id": c["id"], "icon": c["name"][:1].upper(), "name": c["name"].upper(), "do": do, "custom": True}
    return items


def state():
    cfg = config.load()
    items = catalog(cfg)
    shown = [k for k in cfg.get("dock", DEFAULT) if k in items]
    public = lambda k: {key: v for key, v in items[k].items() if key != "do"}
    return {"items": [public(k) for k in shown], "hidden": [public(k) for k in items if k not in shown]}


def target(item_id):
    item = catalog(config.load()).get(item_id)
    return item and item["do"]


def edit(arg):
    op, _, item_id = arg.partition(" ")
    cfg = config.load()
    items = catalog(cfg)
    if item_id not in items:
        return False, "Élément inconnu"
    shown = [k for k in cfg.get("dock", DEFAULT) if k in items]
    if op == "toggle":
        shown.remove(item_id) if item_id in shown else shown.append(item_id)
    elif op in ("left", "right") and item_id in shown:
        i = shown.index(item_id)
        j = max(0, min(len(shown) - 1, i + (1 if op == "right" else -1)))
        shown[i], shown[j] = shown[j], shown[i]
    elif op == "remove" and items[item_id].get("custom"):
        cfg["dock_custom"] = [c for c in cfg["dock_custom"] if c["id"] != item_id]
        shown = [k for k in shown if k != item_id]
    cfg["dock"] = shown
    config.save(cfg)
    return True, ""


def add(payload):
    data = json.loads(payload)
    name, wanted = data["name"].strip()[:16], data["target"].strip()
    if not name or not wanted:
        return False, "Il faut un nom et une adresse"
    entry = {"name": name}
    app = next((i for i, a in apps.installed().items() if a.get_display_name().lower() == wanted.lower()), None)
    if app:
        entry["app"] = app
    elif re.fullmatch(r"(https?://)?[\w-]+(\.[\w-]+)+(:\d+)?(/\S*)?", wanted):
        entry["url"] = wanted if "://" in wanted else "https://" + wanted
    else:
        return False, f"Ni une adresse ni une app installée : {wanted}"
    cfg = config.load()
    custom = cfg.setdefault("dock_custom", [])
    number = 1 + max((int(c["id"][1:]) for c in custom), default=0)
    entry["id"] = f"c{number}"
    shown = cfg.get("dock", DEFAULT)
    custom.append(entry)
    cfg["dock"] = [*shown, entry["id"]]
    config.save(cfg)
    return True, f"{name} ajouté à la barre"
