#!/usr/bin/env python3
"""De la phrase au plan : les bonnes actions, dans l'ordre, avec les bons champs ?

    python3 evals/plan_eval.py                       20 phrases du jeu de réglage, environ une minute
    python3 evals/plan_eval.py --split test --all    le jeu de test, en entier
    python3 evals/plan_eval.py --model qwen3.5:9b    un autre modèle déjà présent dans Ollama

Deux chemins sont notés : « modèle seul », et « réflexes puis modèle », celui d'Apollo.
"""
import argparse
import ast
import collections
import json

import common
import brain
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
    """Seuls les champs attendus comptent, plus « all » : toucher à tous les fichiers sans raison est une faute."""
    if want["action"] != got.get("action") or bool(want.get("all")) != bool(got.get("all")):
        return False
    for field, value in want.items():
        if field in ("action", "all"):
            continue
        said = str(got.get(field) or "")
        if want["action"] == "calculate":
            ok = number(value) == number(said)
        elif field == "query":  # les mots importants y sont, le reste est libre
            ok = all(w in voice_intent.squash(said) for w in map(voice_intent.squash, value.split()))
        else:
            ok = voice_intent.squash(value) == voice_intent.squash(said)
        if not ok:
            return False
    return True


def right(plans, got):
    return any(len(p) == len(got) and all(map(same, p, got)) for p in plans)


def harmful(plans, got):
    """Une action qui change quelque chose et que personne n'a demandée."""
    asked = {(s["action"], voice_intent.squash(s.get("target", ""))) for p in plans for s in p}
    return any(s["action"] not in HARMLESS and (s["action"], voice_intent.squash(s.get("target") or "")) not in asked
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
    options.add_argument("--model", default=brain.MODEL)
    options.add_argument("--out", help="écrit le détail en JSON")
    args = options.parse_args()
    brain.MODEL = args.model
    cases = [json.loads(line) for line in (common.HERE / "plans.jsonl").read_text().splitlines()]
    cases = [c for c in cases if c["split"] == args.split]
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
            slow = [{"action": f"erreur : {exc}"}]
        took = sum(common.clock)
        both = quick or slow
        rows.append({**case, "reflex": quick, "model": slow, "seconds": round(took, 2),
                     "model_ok": right(case["plans"], slow), "both_ok": right(case["plans"], both),
                     "model_bad": harmful(case["plans"], slow), "both_bad": harmful(case["plans"], both),
                     "both_seconds": 0 if quick else took})
        if not rows[-1]["both_ok"]:
            print(f"✗ [{case['tag']}] {case['said']}\n    {'réflexe' if quick else 'modèle'} : {json.dumps(both, ensure_ascii=False)}")

    n = len(rows)
    total = lambda key: sum(r[key] for r in rows)
    caught = [r for r in rows if r["reflex"]]
    report = {
        "modèle": args.model, "jeu": args.split, "phrases": n,
        "modèle seul": {"plan exact": common.percent(total("model_ok"), n), "action non demandée": common.percent(total("model_bad"), n),
                        "médiane s": common.middle([r["seconds"] for r in rows]), "p95 s": common.high([r["seconds"] for r in rows])},
        "réflexes puis modèle": {"plan exact": common.percent(total("both_ok"), n), "action non demandée": common.percent(total("both_bad"), n),
                                 "médiane s": common.middle([r["both_seconds"] for r in rows]), "p95 s": common.high([r["both_seconds"] for r in rows])},
        "réflexes": {"phrases prises": common.percent(len(caught), n), "plan exact": common.percent(sum(r["both_ok"] for r in caught), len(caught))},
    }
    tags = collections.defaultdict(list)
    for r in rows:
        tags[r["tag"]].append(r["both_ok"])
    report["par étiquette"] = {t: common.percent(sum(v), len(v)) for t, v in tags.items()}
    print(json.dumps(report, indent=2, ensure_ascii=False))
    if args.out:
        with open(args.out, "w") as f:
            json.dump({"report": report, "rows": rows}, f, indent=1, ensure_ascii=False)


if __name__ == "__main__":
    main()
