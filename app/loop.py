"""La boucle d'agent : regarder, décider, agir, recommencer.

Elle ne sert que dans deux cas, parce que chaque tour coûte un appel au modèle :
  - la demande a une condition (« si Atlas ne tourne pas, lance-le ») ;
  - un fichier n'a pas été trouvé là où on l'attendait.

Le plan de départ sert d'autorisation. À chaque tour, le modèle choisit entre une lecture, une étape de ce
plan ou la fin, et le format de réponse ne lui laisse rien d'autre : ce qu'il lit en route ne peut pas
lui faire faire une action que la demande ne contenait pas.
"""
import re

import brain
import reflex
import tools

ROUNDS = 6
IF = re.compile(r"\b(?:si(?! (?:tu peux|tu veux|possible|ca te va))|s ils? (?!te plait|vous plait)|sinon|sauf si|selon|au cas ou|a moins que)\b")
FIND = ("open_file", "move", "rename")  # ce qui peut échouer faute de savoir où est le fichier


def reads(step):
    return tools.TOOLS[step["action"]].reads


def conditional(said, steps):
    """Une condition, et au moins une action qui en dépend. « Dis-moi si… » n'est qu'une question."""
    return bool(IF.search(reflex.flat(said))) and not all(reads(s) for s in steps)


def lost(step, text):
    return step["action"] in FIND and not step.get("file") and "Aucun fichier trouvé" in text


def key(step):
    return tuple(sorted((k, str(v)) for k, v in step.items() if v not in ("", False, None) and k not in ("file", "paths")))


def planned(step, allowed, retry=False):
    """L'étape du plan que le modèle a choisie, avec tous ses champs (le jour d'un fichier compris)."""
    free = ("source", "query") if retry else ()
    for original in allowed:
        if all(original.get(k, "") == v for k, v in step.items() if k not in free and v not in ("", None)):
            return {**original, **{k: step[k] for k in free if k in step}}
    return None


def pursue(said, allowed, run, context="", trace=(), decide=None, retry=False):
    """Rend (réussi, réponses, étapes faites, étape à confirmer).

    allowed : les étapes du plan encore possibles. run(étape) -> (réussi, texte).
    retry : l'étape a échoué faute de fichier ; elle peut repartir avec un autre dossier.
    """
    decide = decide or brain.decide
    trace, done, replies, seen, ok = list(trace), [], [], set(), True
    allowed = [dict(s) for s in allowed]
    for turn in range(ROUNDS):
        # Avant le premier résultat, il n'a le droit que de regarder.
        choices = allowed if trace else []
        step = decide(said, trace, choices, context, retry)
        if step is None:
            break
        if not reads(step):
            step = planned(step, choices, retry)
            if step is None:  # pas dans le plan : on ne le fait pas
                break
        if key(step) in seen:  # il tourne en rond
            break
        seen.add(key(step))
        question = tools.TOOLS[step["action"]].confirm
        question = question(step) if question else None
        if question:
            return True, replies + [question], done, step
        ok, text = run(step)
        trace.append((step, ok, text))
        done.append(step)
        if not reads(step):
            replies.append(text)
            if ok:
                allowed = [s for s in allowed if s["action"] != step["action"] or s.get("target") != step.get("target")]
                if retry or not allowed:
                    break
            elif not lost(step, text):
                break  # un vrai échec : on s'arrête et on le dit
    else:
        ok = bool(replies) and ok
    if not replies and trace:  # rien à faire : on dit ce qu'on a vu
        replies = [trace[-1][2]]
    return ok, replies, done, None
