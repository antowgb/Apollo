"""Répondre aux questions, avec les faits seulement : ce qu'Apollo a fait (l'historique) et l'état du PC.

« T'as bien pull ? » se lit dans l'historique, sans modèle. Le reste va au modèle local, qui n'a le droit
de répondre qu'avec ce qu'on lui donne.
"""
import datetime
import json
import re

import brain
import control
import journal
import local
import reflex

DEEDS = [  # (mots de la question, action, nom)
    (r"\b(?:pull|commits?|recupere|a jour|mis a jour)\b", "git_pull", "pull"),
    (r"\brelance", "restart_project", "relance"),
    (r"\b(?:arrete|stoppe|coupe|ferme)", "stop_project", "arrêt"),
    (r"\b(?:lance|demarre)", "run_project", "lancement"),
    (r"\b(?:deplace|range)", "move", "déplacement"),
]


def recent(limit=40):
    try:
        lines = journal.FILE.read_text().splitlines()[-limit:]
        return [json.loads(line) for line in lines]
    except (OSError, ValueError):
        return []


def acted(entry):
    """Une demande exécutée, pas une question ni une phrase laissée de côté."""
    steps = entry.get("ordre")
    return isinstance(steps, list) and any(s.get("action") != "answer" for s in steps)


def ago(when):
    seconds = (datetime.datetime.now() - datetime.datetime.strptime(when, "%Y-%m-%d %H:%M:%S")).total_seconds()
    return "à l'instant" if seconds < 60 else f"il y a {int(seconds // 60)} min" if seconds < 3600 else f"à {when[11:16]}"


def deed(said):
    """La réponse à « tu as fait X ? », ou None si la question porte sur autre chose."""
    text = reflex.flat(reflex.heard(said))
    if re.search(r"\b(?:c est (?:fait|bon)|tu viens de faire|tu as fait quoi|t as fait quoi|ca a marche)\b", text):
        last = next((e for e in reversed(recent()) if acted(e)), None)
        if not last:
            return "Je n'ai rien fait récemment"
        verdict = ("" if "viens de" in text or "quoi" in text else "Oui, " if last.get("ok") else "Non, ")
        return f"{verdict}{ago(last['quand'])} : {last.get('reponse', '')}"
    if not re.search(r"\b(?:t as|tu as|as tu|t es sur|tu es sur|c est sur)\b", text):
        return None
    if re.search(r"\b(?:push|pousse|envoye)", text):
        sent = next((e for e in reversed(recent()) if isinstance(e.get("ordre"), list)
                     and any(s.get("action") == "git_push" for s in e["ordre"])), None)
        # La suite se décide dans la fenêtre : on ne prétend pas que c'est parti.
        return f"J'ai ouvert la fenêtre d'envoi {ago(sent['quand'])} ; « état du projet » dit s'il reste à envoyer" if sent else "Non, je n'ai pas fait de push récemment"
    found = next(((action, name) for pattern, action, name in DEEDS if re.search(pattern, text)), None)
    if not found:
        return None
    action, name = found
    wanted = {action, "run_project"} if action == "restart_project" else {action}
    for entry in reversed(recent()):
        steps = entry.get("ordre") if isinstance(entry.get("ordre"), list) else []
        if any(s.get("action") in wanted for s in steps):
            told = entry.get("reponse", "")
            mark = {"git_pull": "↓", "stop_project": "■"}.get(action)  # seulement la partie demandée
            told = next((part for part in told.split(" · ") if mark and part.startswith(mark)), told)
            return f"{'Oui' if entry.get('ok') else 'Non'}, {ago(entry['quand'])} : {told}"
    return f"Non, je n'ai pas fait de {name} récemment"


def facts(data):
    lines = [f"Heure : {datetime.datetime.now():%H:%M}"]
    done = [f"{ago(e['quand'])} : « {e['entendu']} » -> {e.get('reponse', '')}" for e in recent(20) if acted(e)]
    lines.append("Dernières actions d'Apollo :\n" + ("\n".join(done) or "aucune"))
    lines.append("Projets qui tournent : " + (", ".join(e["name"] for e in local.entries() if control.running(e)) or "aucun"))
    git, sys_, state = data.get("git"), data.get("sys"), data.get("state") or {}
    if git:
        lines.append("Dépôts à traiter : " + (", ".join(r["name"] for r in git["attention"][:8]) or "aucun"))
    if sys_:
        lines.append(f"Batterie : {sys_['battery']['pct']} %")
    if data.get("disk"):
        lines.append(f"Disque libre : {data['disk']['free_gb']} Go")
    for a in state.get("agents", [])[:4]:
        lines.append(f"Agent {a['app']} sur {a['project']} : {a['label']}")
    return "\n".join(lines)


def state(said, data):
    """Ce qui se vérifie sur le PC : un serveur, la batterie. Le modèle ne le devine pas."""
    text = reflex.flat(said)
    if re.search(r"\b(?:tourne|lance|demarre|marche)\b", text) and not re.match(r"(?:(?:et|alors|mais) )?(?:t as|tu as|as tu)\b", text):
        for e in local.entries():
            if re.search(rf"\b{re.escape(reflex.flat(e['name']))}\b", text):
                return f"Oui, {e['name']} tourne" if control.running(e) else f"Non, {e['name']} est arrêté"
    if "batterie" in text and data.get("sys"):
        return f"Batterie à {data['sys']['battery']['pct']} %"
    return None


def reply(said, data):
    return True, state(said, data) or deed(said) or brain.answer(reflex.heard(said), facts(data))
