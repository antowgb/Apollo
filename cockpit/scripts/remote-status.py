#!/usr/bin/env python3
"""Ce qui attend sur GitHub : `git fetch` de chaque projet (les fichiers ne bougent pas) et les pull
requests ouvertes. Une fois par heure."""
import concurrent.futures
import json
import os
import re
import subprocess

from cache import CACHE, hourly

ENV = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_SSH_COMMAND": "ssh -o BatchMode=yes"}  # jamais de question


def repos():
    try:
        with open(CACHE + "/repos.json", encoding="utf-8") as f:
            return [r for r in json.load(f)["repos"] if r.get("has_upstream")]
    except (OSError, ValueError, KeyError):
        return []


def run(*args, timeout=30):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout, env=ENV)
    except (OSError, subprocess.TimeoutExpired):
        return None


def fetch(repo):
    done = run("git", "-C", repo["path"], "fetch", "--quiet", "--prune")
    return bool(done) and done.returncode == 0


def pull_requests(found):
    out = run("gh", "search", "prs", "--owner", "@me", "--state", "open", "--limit", "100", "--json", "repository,number,title,url")
    if not out or out.returncode:
        return None
    ids = {}
    for r in found:
        url = run("git", "-C", r["path"], "remote", "get-url", "origin")
        slug = url and re.search(r"github\.com[:/](.+?)(?:\.git)?$", url.stdout.strip())
        if slug:
            ids[slug[1].lower()] = r["id"]
    prs = {}
    for pr in json.loads(out.stdout):
        key = ids.get(pr["repository"]["nameWithOwner"].lower())
        if key:
            prs.setdefault(key, []).append({"number": pr["number"], "title": pr["title"], "url": pr["url"]})
    return prs


def build(found):
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        fetched = list(pool.map(fetch, found))
    prs = pull_requests(found)
    if not any(fetched) and prs is None:
        return None  # hors ligne : réessayer bientôt
    return {"prs": prs or {}}


def main():
    found = repos()
    data = hourly("remote", len(found), lambda: build(found)) if found else {}
    print(json.dumps({"prs": {}, **data}, ensure_ascii=False))


if __name__ == "__main__":
    main()
