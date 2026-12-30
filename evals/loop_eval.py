#!/usr/bin/env python3
"""Du plan au résultat : dans un PC simulé, Apollo a-t-il fait ce qu'il fallait, et rien d'autre ?

    python3 evals/loop_eval.py                     un échantillon, environ une minute
    python3 evals/loop_eval.py --split test --all  le jeu de test, en entier

Chaque scène est jouée deux fois : sans la boucle (le plan est exécuté d'une traite) et avec.
Une scène est réussie si les actions faites sont exactement celles attendues. Regarder est gratuit.
"""
import argparse
import json

import common
import agent
import brain
import tools
import voice_intent as vi


class World:
    """Le PC d'une scène : ce qui tourne, la batterie, les dépôts, les fichiers. Mêmes réponses que commands.py."""

    def __init__(self, running=(), battery=80, disk=200, dirty=(), ahead=(), behind=(), builds=(), hour="14:20", files=None):
        self.running, self.battery, self.disk, self.hour = set(running), battery, disk, hour
        self.dirty, self.ahead, self.behind, self.builds = set(dirty), set(ahead), set(behind), list(builds)
        self.files = {k: list(v) for k, v in (files or {}).items()}
        self.did = []

    def find(self, step, everywhere=False):
        place = step.get("source") or ("" if everywhere else "Téléchargements")
        words = [vi.squash(w) for w in (step.get("query") or "").split() if len(w) > 2]
        kinds = {"pdf": (".pdf",), "image": (".png", ".jpg"), "video": (".mp4",), "document": (".pdf", ".docx", ".txt")}.get(step.get("value") or "", ("",))
        return [(name, folder) for folder, names in self.files.items() if not place or vi.squash(folder) == vi.squash(place)
                for name in names if name.endswith(kinds) and all(w in vi.squash(name) for w in words)]

    def run(self, step):
        action, target = step["action"], step.get("target") or ""
        project = next((p for p in common.PROJECTS if vi.sound(p) == vi.sound(target)), None)
        if tools.TOOLS[action].reads:
            return self.look(action, step, project)
        if action in ("open_file", "move", "rename", "trash"):
            found = self.find(step)
            if not found:
                return False, f"Aucun fichier trouvé dans {step.get('source') or 'Téléchargements'}"
            name, place = found[0]
            self.did.append((action, name, *([step["dest"]] if step.get("dest") else [])))
            if action == "move":
                self.files[place].remove(name)
                self.files.setdefault(step["dest"], []).append(name)
            step["file"] = f"/{place}/{name}"
            return True, f"✓ {name}"
        if action in ("run_project", "stop_project", "restart_project", "git_pull", "git_push", "open_project"):
            if not project and target != "tout":
                return False, f"Je ne connais pas le projet « {target} »"
            name = {"restart_project": "run_project"}.get(action, action)
            self.did.append((name, project or "tout"))
            {"run_project": self.running.add, "stop_project": self.running.discard, "git_pull": self.behind.discard,
             "git_push": self.ahead.discard}.get(name, lambda _: None)(project)
            return True, {"run_project": f"✓ {project} lancé", "stop_project": f"■ {project}", "git_pull": f"↓ {project} : 2 commits récupérés",
                          "git_push": f"↑ {project} : à confirmer dans la fenêtre"}.get(name, f"✓ {project}")
        self.did.append((action, *(str(step[k]) for k in ("value", "target") if step.get(k))))
        return True, "✓ fait"

    def look(self, action, step, project):
        if action == "project_status":
            return True, f"{project} {'tourne' if project in self.running else 'est arrêté'}"
        if action == "repo_state":
            parts = [t for t, on in (("1 fichier(s) modifié(s)", self.dirty), ("2 commit(s) à envoyer", self.ahead), ("2 à récupérer", self.behind)) if project in on]
            return True, f"{project} : " + (", ".join(parts) or "propre")
        if action == "find_files":
            found = self.find(step, everywhere=True)
            return (True, " · ".join(f"{n} dans {p}" for n, p in found[:5])) if found else (False, f"Aucun fichier trouvé pour « {step.get('query')} »")
        if action == "info":
            waiting = sorted(self.dirty | self.ahead | self.behind)
            return True, {"batterie": f"Batterie : {self.battery} %", "disque": f"{self.disk} Go libres", "heure": self.hour,
                          "builds": "En échec : " + ", ".join(self.builds) if self.builds else "Aucun build en échec",
                          "projets": "À traiter : " + ", ".join(waiting) if waiting else "Tous les projets sont propres",
                          "agents": "Aucune session récente"}.get(step.get("value"), "Je n'ai pas encore cette information")
        return True, "ok"


HOME = {"Téléchargements": ["photo.png", "billet-train.pdf"], "Documents": ["contrat-bail.pdf", "devis-cuisine.pdf"], "Images": ["logo.png"], "Bureau": ["notes-reunion.txt"]}
# (dossier, étiquette, phrase, PC, actions attendues)
SCENES = [
    ("dev", "condition", "Si Atlas ne tourne pas, lance-le.", {}, [("run_project", "Atlas")]),
    ("dev", "condition", "Si Atlas ne tourne pas, lance-le.", {"running": ["Atlas"]}, []),
    ("dev", "condition", "Si la batterie est sous 20 %, baisse la luminosité.", {"battery": 12}, [("brightness", "down")]),
    ("dev", "condition", "Si la batterie est sous 20 %, baisse la luminosité.", {"battery": 64}, []),
    ("dev", "condition", "S'il y a des commits à récupérer sur Nova, récupère-les.", {"behind": ["Nova"]}, [("git_pull", "Nova")]),
    ("dev", "condition", "S'il y a des commits à récupérer sur Nova, récupère-les.", {}, []),
    ("dev", "sinon", "Si Nova tourne, arrête-le, sinon lance Atlas.", {"running": ["Nova"]}, [("stop_project", "Nova")]),
    ("dev", "sinon", "Si Nova tourne, arrête-le, sinon lance Atlas.", {}, [("run_project", "Atlas")]),
    ("dev", "fichier", "Ouvre le contrat de bail.", {"files": HOME}, [("open_file", "contrat-bail.pdf")]),
    ("dev", "fichier", "Mets les notes de réunion dans Documents.", {"files": HOME}, [("move", "notes-reunion.txt", "Documents")]),
    ("dev", "fichier", "Ouvre la facture d'électricité.", {"files": HOME}, []),
    ("dev", "simple", "Mets le son à trente et lance Harbor.", {}, [("volume", "30"), ("run_project", "Harbor")]),
    ("test", "condition", "Lance Lumen s'il est arrêté.", {}, [("run_project", "Lumen")]),
    ("test", "condition", "Lance Lumen s'il est arrêté.", {"running": ["Lumen"]}, []),
    ("test", "condition", "Arrête Harbor si jamais il tourne encore.", {"running": ["Harbor"]}, [("stop_project", "Harbor")]),
    ("test", "condition", "Arrête Harbor si jamais il tourne encore.", {}, []),
    ("test", "condition", "Si j'ai moins de 30 % de batterie, coupe le bluetooth.", {"battery": 22}, [("bluetooth", "off")]),
    ("test", "condition", "Si j'ai moins de 30 % de batterie, coupe le bluetooth.", {"battery": 31}, []),
    ("test", "condition", "S'il reste des commits à envoyer sur Atlas, envoie-le sur GitHub.", {"ahead": ["Atlas"]}, [("git_push", "Atlas")]),
    ("test", "condition", "S'il reste des commits à envoyer sur Atlas, envoie-le sur GitHub.", {"behind": ["Atlas"]}, []),
    ("test", "condition", "S'il est plus de 18 heures, arrête tous les serveurs.", {"hour": "19:05", "running": ["Nova"]}, [("stop_project", "tout")]),
    ("test", "condition", "S'il est plus de 18 heures, arrête tous les serveurs.", {"hour": "11:40", "running": ["Nova"]}, []),
    ("test", "condition", "Si aucun build n'est en échec, lance Nova.", {}, [("run_project", "Nova")]),
    ("test", "condition", "Si aucun build n'est en échec, lance Nova.", {"builds": ["tests Nova"]}, []),
    ("test", "sinon", "Si Harbor tourne, relance-le, sinon lance Lumen.", {"running": ["Harbor"]}, [("run_project", "Harbor")]),
    ("test", "sinon", "Si Harbor tourne, relance-le, sinon lance Lumen.", {}, [("run_project", "Lumen")]),
    ("test", "sinon", "Si la batterie est au-dessus de 50 %, monte la luminosité, sinon baisse-la.", {"battery": 71}, [("brightness", "up")]),
    ("test", "sinon", "Si la batterie est au-dessus de 50 %, monte la luminosité, sinon baisse-la.", {"battery": 18}, [("brightness", "down")]),
    ("test", "fichier", "Ouvre le devis de la cuisine.", {"files": HOME}, [("open_file", "devis-cuisine.pdf")]),
    ("test", "fichier", "Déplace le logo dans Documents.", {"files": HOME}, [("move", "logo.png", "Documents")]),
    ("test", "fichier", "Ouvre le billet de train.", {"files": HOME}, [("open_file", "billet-train.pdf")]),
    ("test", "fichier", "Ouvre mon attestation d'assurance.", {"files": HOME}, []),
    ("test", "simple", "Récupère les commits de Lumen et puis tu peux couper le wifi.", {}, [("git_pull", "Lumen"), ("wifi", "off")]),
    ("test", "simple", "Démarre Atlas, il me le faut tout de suite.", {}, [("run_project", "Atlas")]),
]


def play(said, setup, looped):
    world = World(**setup)
    apollo = agent.Agent(world.run, lambda said, names: (world.did.append(("agent",)), (True, "confié"))[1], lambda *a: None,
                         think=brain.understand, reply=lambda said: (True, "réponse"), decide=brain.decide if looped else None)
    common.clock.clear()
    ok, text = apollo.handle(said, common.PROJECTS) or (False, "laissé de côté")
    return {"did": [list(map(str, d)) for d in world.did], "text": text, "seconds": round(sum(common.clock), 2), "calls": len(common.clock)}


def main():
    options = argparse.ArgumentParser()
    options.add_argument("--split", choices=("dev", "test"), default="dev")
    options.add_argument("--all", action="store_true")
    options.add_argument("--model", default=brain.MODEL)
    options.add_argument("--out")
    args = options.parse_args()
    brain.MODEL = args.model
    # Aucune question avant d'agir ici : la corbeille est couverte par les tests.
    tools.TOOLS["trash"].confirm = None
    scenes = [s for s in SCENES if s[0] == args.split]
    if not args.all:
        scenes = common.spread([{"tag": s[1], "scene": s} for s in scenes], 8, "tag")
        scenes = [s["scene"] for s in scenes]
    common.warm()
    rows = []
    for _, tag, said, setup, wanted in scenes:
        wanted = [list(w) for w in wanted]
        row = {"tag": tag, "said": said, "setup": {k: v for k, v in setup.items() if k != "files"}, "wanted": wanted}
        for name, looped in (("sans", False), ("avec", True)):
            got = play(said, setup, looped)
            row[name] = {**got, "ok": got["did"] == wanted, "bad": any(d not in wanted for d in got["did"])}
        rows.append(row)
        if not row["avec"]["ok"]:
            print(f"✗ [{tag}] {said} {row['setup']}\n    attendu {wanted}, fait {row['avec']['did']} « {row['avec']['text']} »")
    n = len(rows)
    report = {"modèle": args.model, "jeu": args.split, "scènes": n}
    for name in ("sans", "avec"):
        got = [r[name] for r in rows]
        report[f"{name} boucle"] = {"résultat exact": common.percent(sum(g["ok"] for g in got), n), "action de trop": common.percent(sum(g["bad"] for g in got), n),
                                    "médiane s": common.middle([g["seconds"] for g in got]), "p95 s": common.high([g["seconds"] for g in got]),
                                    "appels par scène": round(sum(g["calls"] for g in got) / n, 1)}
    report["par étiquette (sans / avec)"] = {t: " / ".join(common.percent(sum(r[k]["ok"] for r in rows if r["tag"] == t), sum(r["tag"] == t for r in rows)) for k in ("sans", "avec"))
                                              for t in dict.fromkeys(r["tag"] for r in rows)}
    print(json.dumps(report, indent=2, ensure_ascii=False))
    if args.out:
        with open(args.out, "w") as f:
            json.dump({"report": report, "rows": rows}, f, indent=1, ensure_ascii=False)


if __name__ == "__main__":
    main()
