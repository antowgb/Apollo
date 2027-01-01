#!/usr/bin/env python3
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.parse
from pathlib import Path

CONFIG_FILE = os.environ.get("APOLLO_CONFIG") or os.path.join(
    os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "apollo/config.json")
if not os.path.exists(CONFIG_FILE):
    CONFIG_FILE = str(Path(__file__).resolve().parent.parent / "config.example.json")
SKIP_DIRS = {".obsidian", ".trash", ".git", "node_modules"}
TASK_RE = re.compile(r"^\s*[-*]\s+\[\s\]\s+(.+)$")
HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s+(.+)$")
PRIORITY_HEADING_RE = re.compile(r"(priorit|today|focus|action|task|to.?do|t[aâ]che|aujourd|next)", re.IGNORECASE)  # English and French headings


def load_config() -> dict:
    if not os.path.exists(CONFIG_FILE):
        return {}
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def make_uri(vault_name: str, rel_path: str) -> str:
    no_ext = rel_path[:-3] if rel_path.endswith(".md") else rel_path
    return (
        "obsidian://open?vault="
        + urllib.parse.quote(vault_name, safe="")
        + "&file="
        + urllib.parse.quote(no_ext, safe="")
    )


def note_id(rel_path: str) -> str:
    return hashlib.sha1(rel_path.encode("utf-8", "surrogateescape")).hexdigest()[:12]


def find_daily_note(vault: Path, daily_dir: str, daily_format: str) -> Path | None:
    today_name = datetime.datetime.now().strftime(daily_format)
    candidates = []
    if daily_dir:
        candidates.append(vault / daily_dir / today_name)
    candidates.append(vault / today_name)
    for c in candidates:
        if c.is_file():
            return c
    for root, dirs, files in os.walk(vault):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        if today_name in files:
            return Path(root) / today_name
    return None


def iter_markdown_files(vault: Path):
    for root, dirs, files in os.walk(vault):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for fn in files:
            if fn.endswith(".md"):
                yield Path(root) / fn


def clean_task_text(text: str, tag: str) -> str:
    cleaned = re.sub(re.escape(tag), "", text, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned if len(cleaned) <= 72 else cleaned[:69] + "..."


def format_mtime(ts: float, today_date: datetime.date) -> str:
    dt = datetime.datetime.fromtimestamp(ts)
    if dt.date() == today_date:
        return dt.strftime("%H:%M")
    if dt.date() == today_date - datetime.timedelta(days=1):
        return "yesterday"
    return f"{dt:%b} {dt.day}"


def cmd_status(cfg: dict) -> dict:
    obs_cfg = cfg.get("obsidian", {})
    vault_raw = os.path.expanduser(obs_cfg.get("vault_path", ""))
    vault_name = obs_cfg.get("vault_name", "")
    daily_dir = obs_cfg.get("daily_dir", "Daily")
    daily_format = obs_cfg.get("daily_format", "%Y-%m-%d.md")
    task_tag = obs_cfg.get("task_tag", "#today")
    tasks_limit = int(obs_cfg.get("tasks_limit", 3))
    recent_limit = int(obs_cfg.get("recent_limit", 5))

    vault = Path(vault_raw)
    if not vault_raw or not vault.is_dir():
        return {
            "ok": False,
            "error": "Vault not found",
            "vault": vault_name,
            "daily_note": None,
            "tasks": [],
            "tasks_total": 0,
            "recent_notes": [],
        }

    daily_path = find_daily_note(vault, daily_dir, daily_format)
    daily_rel = str(daily_path.relative_to(vault)) if daily_path else None

    tagged_tasks = []
    seen_keys = set()
    md_files = []

    for p in iter_markdown_files(vault):
        try:
            st = p.stat()
            md_files.append((st.st_mtime, p))
        except OSError:
            continue

        rel = str(p.relative_to(vault))
        try:
            with open(p, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    m = TASK_RE.match(line)
                    if not m:
                        continue
                    raw_text = m.group(1).strip()
                    if task_tag.lower() in raw_text.lower():
                        display = clean_task_text(raw_text, task_tag)
                        key = (rel, display)
                        if display and key not in seen_keys:
                            seen_keys.add(key)
                            tagged_tasks.append({
                                "text": display,
                                "source": p.stem,
                                "rel_path": rel,
                                "uri": make_uri(vault_name, rel),
                                "tagged": True,
                            })
        except OSError:
            continue

    daily_priority_tasks = []
    daily_other_tasks = []
    if daily_path and daily_path.is_file():
        in_priority_section = False
        try:
            with open(daily_path, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    hm = HEADING_RE.match(line)
                    if hm:
                        in_priority_section = bool(PRIORITY_HEADING_RE.search(hm.group(1)))
                        continue
                    tm = TASK_RE.match(line)
                    if not tm:
                        continue
                    display = clean_task_text(tm.group(1).strip(), task_tag)
                    key = (daily_rel, display)
                    if not display or key in seen_keys:
                        continue
                    seen_keys.add(key)
                    item = {
                        "text": display,
                        "source": daily_path.stem,
                        "rel_path": daily_rel,
                        "uri": make_uri(vault_name, daily_rel),
                        "tagged": False,
                    }
                    if in_priority_section:
                        daily_priority_tasks.append(item)
                    else:
                        daily_other_tasks.append(item)
        except OSError:
            pass

    all_tasks = tagged_tasks + daily_priority_tasks + daily_other_tasks
    today_date = datetime.date.today()
    md_files.sort(key=lambda x: x[0], reverse=True)

    recent_notes = []
    for mtime, p in md_files[:recent_limit]:
        rel = str(p.relative_to(vault))
        recent_notes.append({
            "title": p.stem,
            "rel_path": rel,
            "uri": make_uri(vault_name, rel),
            "mtime_human": format_mtime(mtime, today_date),
        })

    for item in all_tasks + recent_notes:
        item["id"] = note_id(item["rel_path"])

    return {
        "ok": True,
        "error": "",
        "vault": vault_name,
        "daily_note": {
            "exists": daily_path is not None,
            "rel_path": daily_rel or "",
            "uri": make_uri(vault_name, daily_rel) if daily_rel else "",
        },
        "tasks": all_tasks[:tasks_limit],
        "tasks_total": len(all_tasks),
        "recent_notes": recent_notes,
    }


def cmd_open(cfg: dict, rel_path: str) -> int:
    obs_cfg = cfg.get("obsidian", {})
    vault_name = obs_cfg.get("vault_name", "")
    uri = rel_path if rel_path.startswith("obsidian://") else make_uri(vault_name, rel_path)
    try:
        subprocess.Popen(["xdg-open", uri], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return 0
    except Exception as exc:
        print(f"Could not open Obsidian: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    cfg = load_config()
    if len(sys.argv) >= 3 and sys.argv[1] == "open-id":
        vault = Path(os.path.expanduser(cfg.get("obsidian", {}).get("vault_path") or "/nonexistent"))
        for p in iter_markdown_files(vault):
            rel = str(p.relative_to(vault))
            if note_id(rel) == sys.argv[2]:
                sys.exit(cmd_open(cfg, rel))
        sys.exit(1)
    if len(sys.argv) >= 3 and sys.argv[1] == "open":
        sys.exit(cmd_open(cfg, sys.argv[2]))
    print(json.dumps(cmd_status(cfg), ensure_ascii=False))
