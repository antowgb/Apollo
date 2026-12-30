#!/usr/bin/env python3
"""Dernier passage de chaque GitHub Action des projets : on ne garde que les échecs."""
import datetime
import json
import os
import re
import subprocess

from cache import CACHE, hourly

FAILED = ("failure", "timed_out", "startup_failure")


def repos():
    try:
        with open(CACHE + "/repos.json", encoding="utf-8") as f:
            return [r for r in json.load(f)["repos"] if os.path.isdir(os.path.join(r["path"], ".github", "workflows"))]
    except (OSError, ValueError, KeyError):
        return []


def git(path, *args):
    return subprocess.run(["git", "-C", path, *args], capture_output=True, text=True, timeout=10).stdout.strip()


def build(found):
    failed = []
    for r in found:
        slug = re.search(r"github\.com[:/](.+?)(?:\.git)?$", git(r["path"], "remote", "get-url", "origin"))
        if not slug:
            continue
        branch = git(r["path"], "symbolic-ref", "--short", "refs/remotes/origin/HEAD").removeprefix("origin/") or r["branch"]
        out = subprocess.run(["gh", "run", "list", "-R", slug[1], "--branch", branch, "--limit", "20",
                              "--json", "workflowName,conclusion,status,url,createdAt"], capture_output=True, text=True, timeout=30)
        if out.returncode:
            continue
        seen = set()
        for run in json.loads(out.stdout):  # du plus récent au plus ancien
            if run["status"] != "completed" or run["conclusion"] in ("cancelled", "skipped") or run["workflowName"] in seen:
                continue
            seen.add(run["workflowName"])
            if run["conclusion"] in FAILED:
                when = datetime.datetime.fromisoformat(run["createdAt"].replace("Z", "+00:00")).timestamp()
                failed.append({"id": r["id"], "name": r["name"], "workflow": run["workflowName"], "url": run["url"], "when": when})
    return {"failed": failed}


def main():
    found = repos()
    # Un nouveau commit relance la vérification sans attendre l'heure.
    stamp = max((r.get("last_ts", 0) for r in found), default=0)
    print(json.dumps(hourly("ci", stamp, lambda: build(found)), ensure_ascii=False))


if __name__ == "__main__":
    main()
