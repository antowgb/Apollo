"""Le modèle local (Ollama, 127.0.0.1) découpe une demande en étapes. Il ne fait rien lui-même :
il choisit dans la liste fermée de tools.py, que commands.py vérifie avant d'agir."""
import json
import os
import re
import threading
import urllib.request

import tools
import voice_intent

URL = os.environ.get("APOLLO_OLLAMA", "http://127.0.0.1:11434") + "/api/chat"
MODEL = os.environ.get("APOLLO_MODEL", "qwen3.5:4b")

SYSTEM = """Tu découpes la demande de l'utilisateur (français, transcrite à la voix) en étapes, dans l'ordre. Réponds en JSON.
Une seule étape si la demande ne contient qu'une action. N'ajoute jamais d'étape qui n'est pas demandée.
Écris seulement les champs utiles.
Outils :
{tools}
Dossiers : Téléchargements, Documents, Images, Vidéos, Musique, Bureau, ou le nom d'un projet.
N'invente jamais un nom de fichier ou de dossier qui n'est pas dit.
La transcription écrit parfois « poule » ou « pool » pour « pull » (git_pull). N'oublie aucune étape demandée.
Le contexte dit de quoi on parlait : « le », « la », « ce projet » renvoient à lui.
Exemples :
« arrête Atlas, récupère les commits et relance » {"steps":[{"action":"stop_project","target":"Atlas"},{"action":"git_pull","target":"Atlas"},{"action":"run_project","target":"Atlas"}]}
« déplace le dernier PDF dans Documents » {"steps":[{"action":"move","value":"pdf","source":"Téléchargements","dest":"Documents"}]}
« combien de téléchargements de mes applis » {"steps":[{"action":"info","value":"apps"}]}
« dans dix minutes faudra que j'appelle Paul » {"steps":[{"action":"remind","value":"600","query":"appeler Paul"}]}
Projets connus : {projects}."""


def ask(body, timeout):
    request = urllib.request.Request(URL, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as answer:
        return json.load(answer)


def warm():
    """Charge le modèle pendant qu'on parle encore."""
    def load():
        try:
            ask({"model": MODEL, "messages": [], "keep_alive": "5m"}, 60)
        except (OSError, ValueError):
            pass

    threading.Thread(target=load, daemon=True).start()


def understand(said, projects, context=""):
    system = SYSTEM.replace("{tools}", tools.guide()).replace("{projects}", ", ".join(projects))
    user = f"Contexte : {context}\nDemande : {said}" if context else said
    answer = ask({"model": MODEL, "stream": False, "think": False, "format": tools.schema(), "keep_alive": "5m",
                  "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 400},
                  "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}, 90)
    steps = [check(step, said) for step in json.loads(answer["message"]["content"])["steps"][:5]]
    return [{"action": "unknown"}] if sprayed(steps, said) else steps


def sprayed(steps, said):
    """La même action sur plusieurs projets dont aucun n'est dit : le modèle a brodé sur un bruit."""
    targets = {s["target"] for s in steps if s.get("target")}
    if len(targets) < 2 or len({s["action"] for s in steps}) > 1 or re.search(r"\b(tous|toutes|tout|chaque)\b", said, re.I):
        return False
    heard = voice_intent.sound(said)
    return not any(voice_intent.sound(t) in heard for t in targets)


DECIDE = """Tu exécutes une demande étape par étape. À chaque tour, choisis UNE action, en JSON.
- Il manque un fait pour décider : regarde (project_status, repo_state, info, find_files).
- La condition est remplie d'après les résultats : fais l'étape prévue.
- La condition n'est pas remplie, ou tout est fait : finish.
Ne refais jamais une action déjà faite. Ne te fie qu'aux résultats.
Pour savoir si un projet tourne : project_status, jamais repo_state. repo_state dit s'il reste des fichiers modifiés, des commits à envoyer ou à récupérer.
info donne heure, batterie, disque, agents, projets, builds. find_files dit dans quel dossier est un fichier.
Quel outil pour quelle condition :
« si X tourne », « s'il est arrêté » -> project_status de X
« s'il y a des commits », « s'il reste à envoyer », « si c'est modifié » -> repo_state de X
« si la batterie… » -> info batterie ; « s'il est tard » -> info heure ; « si un build a échoué » -> info builds"""


def decide(said, trace, allowed, context="", retry=False, projects=()):
    """Un tour de boucle : l'étape suivante, ou None quand c'est fini."""
    lines = [f"Demande : {said}"]
    if context:
        lines.append(f"Contexte : {context}")
    lines.append("Résultats :\n" + ("\n".join(f"- {brief(s)} -> {'' if ok else 'ÉCHEC : '}{text}" for s, ok, text in trace) or "aucun, regarde d'abord"))
    if allowed:
        lines.append("Étapes prévues, à faire seulement si la condition est remplie :\n" + "\n".join("- " + brief(s) for s in allowed))
    if retry:
        lines.append("Le fichier n'était pas là. Trouve où il est avec find_files, puis refais l'étape avec source=le bon dossier.")
    answer = ask({"model": MODEL, "stream": False, "think": False, "format": tools.choices(allowed, projects, retry), "keep_alive": "5m",
                  "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 120},
                  "messages": [{"role": "system", "content": DECIDE}, {"role": "user", "content": "\n".join(lines)}]}, 90)
    step = json.loads(answer["message"]["content"])
    return None if step["action"] == "finish" else step


def brief(step):
    return json.dumps({k: v for k, v in step.items() if v not in ("", None, False) and k not in ("file", "paths")}, ensure_ascii=False)


ANSWER = """Tu es Apollo, l'assistant de cet ordinateur. Réponds à la question de l'utilisateur en français, en une phrase de vingt mots au plus,
sans politesse, en le tutoyant, et seulement sur ce qui est demandé. Uniquement avec les faits ci-dessous ; s'ils ne suffisent pas, réponds « Je ne sais pas »."""


def answer(said, facts):
    reply = ask({"model": MODEL, "stream": False, "think": False, "keep_alive": "5m",
                 "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 90},
                 "messages": [{"role": "system", "content": ANSWER}, {"role": "user", "content": f"{facts}\n\nQuestion : {said}"}]}, 90)
    return reply["message"]["content"].strip() or "Je ne sais pas"


def check(step, said):
    """Ce que le modèle ne décide pas seul : toucher à plusieurs fichiers, ou à une autre date."""
    if step.get("all") and not re.search(r"\b(tous|toutes|les|mes)\b", said, re.I):
        step["all"] = False
    if step.get("action") in ("move", "trash") and re.search(r"\b(tous|toutes)\b", said, re.I):
        step["all"] = True
    if step.get("action") in ("move", "trash", "open_file", "rename"):
        if re.search(r"\bcaptures?\b", said, re.I):
            step.update(source="Captures", value="image", query="")
        day = re.search(r"\b(avant.hier|hier|aujourd.?hui)\b", said, re.I)
        step["day"] = day.group(1).lower() if day else ""
    return step
