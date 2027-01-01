"""The category of each project, guessed from its files. The "categories" settings key
({"folder name": "Category"}) has the last word."""
import json
import re
from pathlib import Path

import config

ORDER = ["iOS Apps", "Finance", "Web", "Tools"]
OLD_NAMES = {"Apps iOS": "iOS Apps", "Outils": "Tools"}  # French names still found in existing settings
FINANCE = re.compile(r"portfolio (analysis|tracking)|equit(y|ies)|crypto|trading|investment|stock market|bourse|valorisation", re.I)


def read(path):
    try:
        return path.read_text(errors="ignore")
    except OSError:
        return ""


def packages(root):
    """Dependencies declared at the root and one level below (web/, frontend/…)."""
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
        return "iOS Apps"
    if FINANCE.search(intro):
        return "Finance"
    # A tool that makes videos or images is not a website, even with a web interface.
    if "remotion" not in deps and (deps & {"next", "vite", "astro", "react", "vue", "svelte"}
                                   or (root / "index.html").exists() or (root / "web/index.html").exists()):
        return "Web"
    return "Tools"


def add(git):
    """Adds to each project its category and display rank."""
    chosen = config.load().get("categories", {})
    for repo in [r for key in ("repos", "attention", "clean") for r in (git or {}).get(key, [])]:
        named = chosen.get(repo["name"])
        repo["category"] = OLD_NAMES.get(named, named) or guess(Path(repo["path"]))
        repo["rank"] = ORDER.index(repo["category"]) if repo["category"] in ORDER else len(ORDER)
    return git
