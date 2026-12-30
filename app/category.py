"""La catégorie de chaque projet, devinée à partir de ses fichiers. La clé « categories » des réglages
({"nom du dossier": "Catégorie"}) a le dernier mot."""
import json
import re
from pathlib import Path

import config

ORDER = ["Apps iOS", "Finance", "Web", "Outils"]
FINANCE = re.compile(r"portfolio (analysis|tracking)|equit(y|ies)|crypto|trading|investment|stock market|bourse|valorisation", re.I)


def read(path):
    try:
        return path.read_text(errors="ignore")
    except OSError:
        return ""


def packages(root):
    """Dépendances déclarées à la racine et un niveau plus bas (web/, frontend/…)."""
    found = set()
    for f in [root / "package.json", *root.glob("*/package.json")]:
        if f.parent.name == "node_modules":
            continue
        try:
            data = json.loads(read(f))
            found |= {*data.get("dependencies", {}), *data.get("devDependencies", {})}
        except (ValueError, AttributeError, TypeError):
            pass
    return found


def guess(root):
    deps = packages(root)
    intro = read(root / "README.md")[:600]
    if deps & {"expo", "react-native"} or any(root.glob("*.xcodeproj")):
        return "Apps iOS"
    if FINANCE.search(intro):
        return "Finance"
    # Un outil qui fabrique des vidéos ou des images n'est pas un site, même avec une interface web.
    if "remotion" not in deps and (deps & {"next", "vite", "astro", "react", "vue", "svelte"}
                                   or (root / "index.html").exists() or (root / "web/index.html").exists()):
        return "Web"
    return "Outils"


def add(git):
    """Ajoute à chaque projet sa catégorie et son rang d'affichage."""
    chosen = config.load().get("categories", {})
    for repo in [r for key in ("repos", "attention", "clean") for r in (git or {}).get(key, [])]:
        repo["category"] = chosen.get(repo["name"]) or guess(Path(repo["path"]))
        repo["rank"] = ORDER.index(repo["category"]) if repo["category"] in ORDER else len(ORDER)
    return git
