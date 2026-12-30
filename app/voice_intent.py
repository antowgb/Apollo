"""Ce qui a été dit : « Antigravity » s'il est dit, le projet, nouvelle discussion ou reprise, puis le prompt.

Le début de la phrase donne les ordres ; le reste est le prompt, mot pour mot. Le projet peut aussi
être nommé plus loin (« … dans Lumen »). S'il n'est pas dit, il n'y en a pas.
"""
import difflib
import re
import unicodedata

ANTIGRAVITY = ("antigravity", "anti gravity", "antigravite", "anti gravite", "anti-gravity")
RESUME = ("reprends", "reprend", "reprendre", "continue", "continuer", "derniere", "ancienne")
ORDERS = ("lance", "lancer", "ouvre", "ouvrir", "demarre", "nouvelle", "nouveau", "nouvel", "discussion", "conversation",
          "session", "demande") + RESUME
FILLERS = ("apollo", "hey", "ok", "une", "un", "la", "le", "les", "ma", "mon", "sur", "avec", "dans", "de", "du", "d",
           "a", "l", "projet", "agent", "et", "pour", "lui", "dis", "dire", "que", "moi", "stp", "s", "il", "te",
           "plait", "peux", "tu")
# Ce qui annonce un projet en cours de phrase, du plus sûr au moins sûr.
MARKS = (("projet",), ("dans",), ("sur",), ("pour", "a", "au"))


def plain(text):
    return "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c))


def squash(text):
    return re.sub(r"[^a-z0-9]", "", plain(text))


def sound(text):
    """Une écriture grossièrement phonétique : « Lumène » et « Lumen » se ressemblent."""
    text = squash(text).replace("qu", "k").replace("ph", "f").replace("y", "i")
    return re.sub(r"(.)\1+", r"\1", re.sub(r"c(?![eih])", "k", text))


def closest(said, names, cutoff):
    """names : écriture sonore → nom du projet."""
    key = sound(said)
    if key in names:
        return names[key]
    close = difflib.get_close_matches(key, names, 1, cutoff) if len(key) > 3 else []
    return names[close[0]] if close else None


def mentioned(words, names):
    """« dans Lumen », « sur le projet app finder » : le projet nommé après un mot qui l'annonce."""
    for marks in MARKS:
        for i, (_, _, word) in enumerate(words):
            if word not in marks:
                continue
            j = i + 1
            while j < len(words) and words[j][2] in ("le", "la", "l", "mon", "ma", "projet", "appli", "application"):
                j += 1
            for size in (3, 2, 1):
                chunk = words[j:j + size]
                if len(chunk) == size:
                    name = closest("".join(w for _, _, w in chunk), names, 0.8 if size == 1 else 0.86)
                    if name:
                        return name
    return None


def parse(text, projects):
    """projects : noms des dossiers. Rend {project, unknown, resume, about, prompt}."""
    text = text.strip()
    words = [(m.start(), m.end(), plain(m.group())) for m in re.finditer(r"[^\W_]+", text)]
    names = {sound(p): p for p in projects if sound(p)}
    agent = {squash(a) for a in ANTIGRAVITY}
    found = {"project": None, "unknown": "", "resume": False, "about": "", "prompt": text}
    i, end, ordered = 0, 0, False
    if words and words[0][2] in ("hey", "ok", "dis"):
        i = 1
    # « Apollo, lance… » : on appelle Apollo, ce n'est pas le projet du même nom.
    if len(words) > i + 1 and words[i][2] == "apollo" and (words[i + 1][2] in ORDERS or words[i + 1][2] in agent):
        i, end = i + 1, words[i][1]
    while i < len(words):
        for size in (1, 2, 3):  # « anti gravité », « app finder »
            chunk = words[i:i + size]
            if len(chunk) < size:
                continue
            said = "".join(w for _, _, w in chunk)
            if said in agent:
                ordered = True
                break
            name = closest(said, names, 0.82)
            if not found["project"] and name and (ordered or end == 0 and i == 0):
                found["project"], ordered = name, True
                break
        else:
            size, word = 1, words[i][2]
            if word in ORDERS:
                ordered = True
                found["resume"] = found["resume"] or word in RESUME
            elif word in FILLERS:
                i += 1
                continue
            else:
                break
        i += size
        end = words[i - 1][1]
    if ordered:
        rest = text[end:].lstrip(" \t,.;:!?-—")
        rest = re.sub(r"^(et |pour |puis )?((demande|dis)[- ](lui )?(de |d'|que )?)", "", rest, flags=re.I)
        rest = re.sub(r"^(et |puis )", "", rest, flags=re.I)
        rest = re.sub(r"^(de |d'|d’|que )", "", rest, flags=re.I)
        if found["resume"]:  # « reprends la discussion à propos du fond d'écran, … »
            topic = re.match(r"(?:celle )?(?:à propos (?:de |d['’]|du |des )|qui parle (?:de |d['’]|du |des )|sur (?:le |la |les |l['’])?)([^,.;:!?]+)[,.;:!?]*\s*", rest, re.I)
            if topic:
                found["about"], rest = topic.group(1).strip(), rest[topic.end():]
        found["prompt"] = rest[:1].upper() + rest[1:]
    if not found["project"]:
        found["project"] = mentioned(words, names)
    if not found["project"]:  # un projet annoncé mais pas reconnu : on demande au lieu de deviner
        unknown = re.search(r"\b(?:dans|sur) (?:le |mon )?projet ([\w-]+)", text, re.I)
        found["unknown"] = unknown.group(1) if unknown else ""
    return found
