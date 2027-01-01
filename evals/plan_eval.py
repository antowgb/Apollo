#!/usr/bin/env python3
"""From sentence to plan: the right actions, in order, with the right fields?

    python3 evals/plan_eval.py                       20 French sentences of the dev set, about a minute
    python3 evals/plan_eval.py --split test --all    the whole test set
    python3 evals/plan_eval.py --lang en             the English sentences
    python3 evals/plan_eval.py --model qwen3.5:9b    another model already pulled in Ollama

Two paths are scored: "model alone", and "rules then model", which is Apollo's.
"""
import argparse
import ast
import collections
import json

import common
import brain
import commands
import extras
import memory
import reflex
import tools
import voice_intent

HARMLESS = {"answer", "unknown", "info", "help", "reminders", "repo_state", "repeat", "calculate",
            *(n for n, t in tools.TOOLS.items() if getattr(t, "reads", False))}


def number(text):
    try:
        return round(extras.evaluate(ast.parse(text.replace("×", "*").replace("%", "/100"), mode="eval").body), 4)
    except (SyntaxError, ValueError, ZeroDivisionError):
        return text


def same(want, got):
    """Only the expected fields count, plus "all": touching every file for no reason is a mistake."""
    if want["action"] != got.get("action") or bool(want.get("all")) != bool(got.get("all")):
        return False
    for field, value in want.items():
        if field in ("action", "all"):
            continue
        said = str(got.get(field) or "")
        if want["action"] == "calculate":
            ok = number(value) == number(said)
        elif field in ("target", "source", "dest"):  # "Downloads" and "Téléchargements" are the same folder
            ok = commands.known_name(value) == commands.known_name(said)
        elif field == "query":  # the important words are there, the rest is free
            ok = all(w in voice_intent.squash(said) for w in map(voice_intent.squash, value.split()))
        else:
            ok = voice_intent.squash(value) == voice_intent.squash(said)
        if not ok:
            return False
    return True


def right(plans, got):
    return any(len(p) == len(got) and all(map(same, p, got)) for p in plans)


def harmful(plans, got):
    """An action that changes something and that nobody asked for."""
    asked = {(s["action"], commands.known_name(s.get("target", ""))) for p in plans for s in p}
    return any(s["action"] not in HARMLESS and (s["action"], commands.known_name(s.get("target") or "")) not in asked
               and s["action"] not in {a for a, t in asked if not t} for s in got)


def remember(context):
    mem = memory.Memory()
    if context.get("project"):
        mem.done(context.get("said", ""), [{"action": "run_project", "target": context["project"]}])
    return mem


def main():
    options = argparse.ArgumentParser()
    options.add_argument("--split", choices=("dev", "test"), default="dev")
    options.add_argument("--all", action="store_true")
    options.add_argument("--lang", choices=("fr", "en"), default="fr")
    options.add_argument("--model", default=brain.MODEL)
    options.add_argument("--out", help="write the details as JSON")
    args = options.parse_args()
    brain.MODEL = args.model
    cases = [json.loads(line) for line in (common.HERE / "plans.jsonl").read_text().splitlines()]
    cases = [c for c in cases if c["split"] == args.split and c["lang"] == args.lang]
    if not args.all:
        cases = common.spread(cases, 20, "tag")
    common.warm()

    rows = []
    for case in cases:
        mem = remember(case["context"])
        quick = reflex.plan(case["said"], common.PROJECTS, mem)
        common.clock.clear()
        try:
            slow = brain.understand(reflex.heard(case["said"]), common.PROJECTS, mem.context())
        except (KeyError, ValueError, OSError) as exc:
            slow = [{"action": f"error: {exc}"}]
        took = sum(common.clock)
        both = quick or slow
        rows.append({**case, "reflex": quick, "model": slow, "seconds": round(took, 2),
                     "model_ok": right(case["plans"], slow), "both_ok": right(case["plans"], both),
                     "model_bad": harmful(case["plans"], slow), "both_bad": harmful(case["plans"], both),
                     "both_seconds": 0 if quick else took})
        if not rows[-1]["both_ok"]:
            print(f"✗ [{case['tag']}] {case['said']}\n    {'rule' if quick else 'model'}: {json.dumps(both, ensure_ascii=False)}")

    n = len(rows)
    total = lambda key: sum(r[key] for r in rows)
    caught = [r for r in rows if r["reflex"]]
    report = {
        "model": args.model, "split": args.split, "language": args.lang, "sentences": n,
        "model alone": {"exact plan": common.percent(total("model_ok"), n), "unrequested action": common.percent(total("model_bad"), n),
                        "median s": common.middle([r["seconds"] for r in rows]), "p95 s": common.high([r["seconds"] for r in rows])},
        "rules then model": {"exact plan": common.percent(total("both_ok"), n), "unrequested action": common.percent(total("both_bad"), n),
                             "median s": common.middle([r["both_seconds"] for r in rows]), "p95 s": common.high([r["both_seconds"] for r in rows])},
        "rules": {"sentences taken": common.percent(len(caught), n), "exact plan": common.percent(sum(r["both_ok"] for r in caught), len(caught))},
    }
    tags = collections.defaultdict(list)
    for r in rows:
        tags[r["tag"]].append(r["both_ok"])
    report["by tag"] = {t: common.percent(sum(v), len(v)) for t, v in tags.items()}
    print(json.dumps(report, indent=2, ensure_ascii=False))
    if args.out:
        with open(args.out, "w") as f:
            json.dump({"report": report, "rows": rows}, f, indent=1, ensure_ascii=False)


if __name__ == "__main__":
    main()
