"""Les ordres courts et sans ambiguïté, reconnus sans modèle : ils partent dès la fin de la phrase.

Toute la phrase doit correspondre. Au moindre mot en trop, c'est le modèle local qui décide (et « terminé »).
"""
import re
import unicodedata

import apps
import local
import voice_intent

WAKE = re.compile(r"^\W*(?:(?:h?[ée]y?|et|ok|dis|salut)\W+)?(?:apol+o+n?|[aà] pol+o)\b[\s,.;:!?…-]*", re.I)
FOLDERS = r"(telechargements|documents|images|videos|musique|bureau)"
TYPES = {"pdf": "pdf", "image": "image", "images": "image", "photo": "image", "photos": "image", "video": "video",
         "videos": "video", "document": "document", "documents": "document", "fichier": "", "fichiers": ""}


# Début d'une demande adressée à Apollo pendant la conversation : le reste est laissé de côté.
VERB = re.compile(r"(?:(?:tu peux|peux tu|est ce que tu peux) )?(?:me )?(?:ouvre|lance|demarre|relance|arrete|stoppe|ferme|deplace|mets|range|renomme|"
                  r"retiens|cherche|trouve|montre|donne|dis|quel|quelle|quels|combien|monte|baisse|coupe|active|verrouille|"
                  r"prends|fais|remets|supprime|rappelle|ferme|quitte|calcule|repete|redis|minuteur|timer|aide|annule|va sur|jette|envoie|corrige|demande|nouvelle|reprends|recupere|pull|poule|push|pousse|commit|refais|recommence|encore)\b")
CLOSE = re.compile(r"(?:(?:ok|non) )?(?:termine[rz]?|c est termine|j ai (?:fini|termine)|merci(?: apollo| beaucoup| c est tout| c est bon)?|c est (?:bon|tout)(?: merci)?|stop ecoute|"
                   r"arrete (?:d ecouter|l ecoute)|au revoir|tais toi)")
OPEN = re.compile(r"(?:reste avec moi|(?:passe en )?mode (?:conversation|continu)|ecoute(?: moi)? en continu)")


def addressed(said, projects):
    """Pendant la conversation : une phrase courte qui contient une demande, où qu'elle soit."""
    if question(said):
        return len(said.split()) <= 12
    text = lean(flat(heard(said)))
    words = text.split()
    return bool(VERB.match(text) or (len(words) <= 16 and any(VERB.match(" ".join(words[i:])) for i in range(len(words)))))


def order(action, **fields):
    return {"action": action, **fields}


# Ce qu'on met devant un ordre en parlant, et les formes d'un verbe que la transcription rend.
FILLER = re.compile(r"^(?:(?:euh|alors|non|et|ok|okay|oui|bon|bah|ben|maintenant|ensuite|puis|apres|du coup|vas y|apollo|"
                    r"s il te plait|stp|est ce que tu peux|tu peux|tu pourrais|peux tu|je veux que tu|il faut|en fait|tu|me|moi)(?: |$))+")
FORMS = {"arreter": "arrete", "arretes": "arrete", "stopper": "stoppe", "lancer": "lance", "lances": "lance",
         "relancer": "relance", "relances": "relance", "redemarrer": "redemarre", "demarrer": "demarre", "ouvrir": "ouvre",
         "ouvres": "ouvre", "recuperer": "recupere", "recuperes": "recupere", "fermer": "ferme"}


# Une demande à rédiger ou à réfléchir attend « terminé » ; le reste part après un silence.
WRITING = re.compile(r"(?:demande|nouvelle|nouvel|reprends la discussion|continue la discussion|antigravity|corrige|code|ecris|redige|"
                     r"cree|ajoute|modifie|implemente|analyse|explique|resume|traduis|cherche|fais moi|peux tu ecrire)\b")
UNFINISHED = re.compile(r"(?:,|\b(?:et|puis|de|du|des|dans|le|la|les|un|une|sur|pour|avec|a|que|ensuite|apres))\s*[.…]*$", re.I)


def waits(said):
    """Vrai si la phrase n'a pas l'air finie, ou si elle se rédige : un silence ne suffit pas."""
    return bool(UNFINISHED.search(said.strip()) or WRITING.match(lean(flat(said))))


QUESTION = re.compile(r"(?:(?:et|alors|mais|du coup|euh|non|ok) )*(?:t as|tu as|as tu|est ce|c est (?:fait|bon)|qu est ce|qu as tu|"
                      r"quoi|quel|quels|quelle|quelles|combien|pourquoi|comment|ou en |il y a|y a t il|ca (?:tourne|marche))\b")
REQUEST = re.compile(r"\b(?:tu peux|peux tu|tu pourrais|pourrais tu|tu veux bien)\b")


def question(said):
    text = flat(said)
    if REQUEST.search(text):
        return False
    return bool(QUESTION.match(text)) or said.rstrip().endswith("?")


def heard(said):
    """Les mots que la transcription confond : « poule » pour « pull »."""
    said = re.sub(r"\b(lance|lancer|ouvre|ouvrir|ferme|fermer|relance)( moi)? (?:cloud|claud|clode|claude)\b(?! code)",
                  r"\1\2 Claude", said, flags=re.I)
    return re.sub(r"\b(?:poule|poules|poul[eé]e?|pool|pooler|poul)(?!\w)", "pull", said, flags=re.I)


def lean(text):
    """L'ordre sans ses mots d'amorce : « non, et tu peux relancer » devient « relance »."""
    text = " ".join(FORMS.get(word, word) for word in FILLER.sub("", text).split())
    return re.sub(r"(?: d abord| avant| pour commencer)+$", "", text)


def flat(text):
    text = "".join(c for c in unicodedata.normalize("NFD", WAKE.sub("", text).lower()) if not unicodedata.combining(c))
    text = " ".join(re.findall(r"[a-z0-9]+", text))
    return re.sub(r"^(?:euh |alors |s il te plait |stp )+|(?: s il te plait| stp| merci)+$", "", text)


UP, DOWN = r"(?:monte|augmente|plus de|plus)", r"(?:baisse|diminue|moins de|moins)"
SOME = r"(?: un peu)?(?: (?:le|la|de))?"
RULES = [
    (rf"(?:{UP}){SOME} (?:son|volume)|(?:le )?(?:son|volume) plus(?: fort)?", order("volume", value="up")),
    (rf"(?:{DOWN}){SOME} (?:son|volume)|(?:le )?(?:son|volume) moins(?: fort)?", order("volume", value="down")),
    (r"coupe le son|muet|silence", order("volume", value="mute")),
    (r"(?:retablis|remets|reactive) le son", order("volume", value="unmute")),
    (rf"(?:{UP}){SOME} (?:luminosite|lumiere)|(?:la )?(?:luminosite|lumiere) plus", order("brightness", value="up")),
    (rf"(?:{DOWN}){SOME} (?:luminosite|lumiere)|(?:la )?(?:luminosite|lumiere) moins", order("brightness", value="down")),
    (r"(?:mets )?(?:(?:la )?(?:musique|video) )?(?:en )?pause", order("media", value="pause")),
    (r"lecture|play|(?:mets|relance|remets) la musique", order("media", value="play")),
    (r"(?:arrete|stoppe|coupe) (?:la )?(?:musique|chanson|video|lecture)", order("media", value="pause")),
    (r"(?:reprends|continue) (?:la )?(?:musique|chanson|video|lecture)", order("media", value="play")),
    (r"(?:(?:chanson|musique|morceau|titre) )?suivante?", order("media", value="next")),
    (r"(?:(?:chanson|musique|morceau|titre) )?precedente?", order("media", value="previous")),
    (r"(?:coupe|desactive|eteins) le (wi ?fi)|wi ?fi off", order("wifi", value="off")),
    (r"(?:active|allume|remets) le (wi ?fi)|wi ?fi on", order("wifi", value="on")),
    (r"(?:coupe|desactive|eteins) le bluetooth|bluetooth off", order("bluetooth", value="off")),
    (r"(?:active|allume) le bluetooth|bluetooth on", order("bluetooth", value="on")),
    (r"(?:mets )?(?:(?:le )?(?:son|volume) )?(?:un peu )?plus fort", order("volume", value="up")),
    (r"(?:mets )?(?:(?:le )?(?:son|volume) )?(?:un peu )?moins fort", order("volume", value="down")),
    (r"(?:(?:chanson|musique|morceau|titre) )?(?:d apres|suivant)", order("media", value="next")),
    (r"(?:(?:chanson|musique|morceau|titre) )?(?:d avant|precedent)", order("media", value="previous")),
    (r"(?:combien (?:il )?(?:me )?reste(?: t il)? de|il (?:me )?reste combien de) batterie", order("info", value="batterie")),
    (r"(?:annule (?:ca )?)?(?:remets|remet) (?:ca |le |la |les )?en place", order("undo")),
    (r"verrouille(?: (?:l |mon )?(?:ordi|ordinateur|ecran|pc))?", order("lock")),
    (r"(?:(?:prends|fais) (?:une )?)?capture(?: d ecran)?", order("screenshot")),
    (r"(?:il est )?quelle heure(?: est il)?|(?:l )?heure", order("info", value="heure")),
    (r"(?:niveau de )?(?:la )?batterie", order("info", value="batterie")),
    (r"(?:l )?espace(?: disque)?|(?:le )?disque", order("info", value="disque")),
    (r"(?:(?:quel|quels) )?agents?(?: m attend(?:ent)?)?", order("info", value="agents")),
    (r"(?:les )?builds?", order("info", value="builds")),
    (r"(?:les )?projets", order("info", value="projets")),
    (r"(?:remets|remet) (?:le |la |les )?en place|annule le deplacement", order("undo")),
]


RUN = re.compile(r"(?:(lance|demarre|execute|ouvre)(?: moi)? )?(?:(?:le|la|l) )?(?:(simulateur|simulation|serveur|preview|apercu) )?"
                 r"(?:(?:de|d|du) )?(?:(?:le )?projet )?(.+?)(?: (simulateur|en local))?")


def running(text):
    """« lance Atlas », « le simulateur de Atlas », « Atlas en local » : le projet à démarrer."""
    found = RUN.fullmatch(text)
    if not found:
        return None
    verb, thing, name, after = found.groups()
    if not (thing or after or verb in ("lance", "demarre", "execute")):
        return None
    wanted = voice_intent.sound(name)
    entry = next((e for e in local.entries() if wanted in (voice_intent.sound(e["name"]), voice_intent.sound(e["dir"]))), None)
    return order("run_project", target=entry["name"]) if entry else None


STOP = re.compile(r"(arrete|arreter|arretes|stop|stoppe|stopper|coupe|ferme|tue|kill|eteins|relance|redemarre)(?: moi)?(?: (le|la|l|les|ca))?"
                  r"(?: (?:simulateur|simulation|serveur|preview|apercu|projet|appli|application))?(?: (?:de|d|du))?(?: (.+?))?")


def stopping(text, last):
    """« arrête Atlas », « stoppe le simulateur », « relance-le » : sans nom, le dernier projet lancé."""
    found = STOP.fullmatch(text)
    if not found:
        return None
    verb, _, name = found.groups()
    action = "restart_project" if verb in ("relance", "redemarre") else "stop_project"
    if name in ("tout", "tous les serveurs", "tous les projets"):
        return order("stop_project", target="tout")
    if name in (None, "le", "la", "ca"):
        return order(action, target=last) if last else None
    wanted = voice_intent.sound(name)
    entry = next((e for e in local.entries() if wanted in (voice_intent.sound(e["name"]), voice_intent.sound(e["dir"]))), None)
    return order(action, target=entry["name"]) if entry else None


YES = re.compile(r"(?:oui|ouais|ok|vas y|confirme|d accord|oui vas y|oui c est bon)")
NO = re.compile(r"(?:non|annule|laisse|laisse tomber|non merci|surtout pas)")
AGAIN = re.compile(r"(?:encore(?: une fois)?|refais(?: le| la)?|recommence|pareil|la meme chose)")
IT = re.compile(r"ouvre(?: moi)? (?:le|la|ca)")
THEN = re.compile(r"\s*(?:,|\bpuis\b|\bensuite\b|\bet\b(?:\s+(?:puis|apr[eè]s|ensuite)\b)?)\s*|\s+(?=(?:pull|relance)\b)", re.I)


def plan(said, projects, mem):
    """Les étapes reconnues sans modèle, ou None. Une phrase à plusieurs verbes doit l'être en entier."""
    # « commit et push » est un seul geste.
    said = re.sub(r"(?i)\b(?:commit|comite)s? (?:et|puis) (?=push|pousse)", "", heard(said))
    text = flat(said)
    if mem.pending():
        if YES.fullmatch(text):
            return [order("yes")]
        if NO.fullmatch(text):
            return [order("no")]
    text = lean(text)
    if re.fullmatch(r"(?:repete|redis|tu as dit quoi|t as dit quoi|pardon|comment)", text):
        return [order("repeat")]
    if AGAIN.fullmatch(text):
        return [order("again")]
    if IT.fullmatch(text):
        if mem.file:
            return [order("open_file", value="", file=mem.file)]
        return [order("open_project", target=mem.project, value="dossier")] if mem.project else None
    if question(said):
        known = match(said, projects, mem.project)
        return [known if known and known["action"] in ("info", "calculate", "help", "reminders", "repo_state") else order("answer")]
    whole = match(said, projects, mem.project)
    if whole:
        return [whole]
    parts = [p for p in THEN.split(WAKE.sub("", said).strip(" .!?")) if p and lean(flat(p))]  # « non, » ne compte pas
    if len(parts) < 2:
        return None
    steps, last = [], mem.project
    for part in parts:
        step = match(part, projects, last)
        if not step:
            return None
        if step["action"].endswith("_project") or step["action"].startswith("git_"):
            last = step.get("target") or last
        steps.append(step)
    return steps


def pulling(text, last):
    text = "pull" if re.fullmatch(r"(?:fais|lance) (?:un |le )?(?:pull|poule|pool)", text) else text
    found = re.fullmatch(r"(?:recupere|pull|poule|pool|poul|tire|mets a jour)(?: les)?(?: derniers)?(?: (?:commits?|comm?ites?|comit|changements|modifications|tout le (?:repo|depot)|le (?:repo|depot)|tout))?(?: (?:de|d|du|pour))?(?: (.+?))?", text)
    if not found or (text.startswith("mets a jour") and not found[1]):
        return None
    if not found[1]:
        return order("git_pull", target=last) if last else None
    wanted = voice_intent.sound(found[1])
    entry = next((e for e in local.entries() if wanted in (voice_intent.sound(e["name"]), voice_intent.sound(e["dir"]))), None)
    return order("git_pull", target=entry["name"]) if entry else None


def pushing(text, projects, last):
    """« push Atlas », « commit et push », « envoie Atlas sur GitHub » : la fenêtre d'envoi s'ouvre."""
    found = re.fullmatch(r"(?:fais (?:un |le )?)?(push|pousse|commit|comite|envoie)(?: (?:le |les )?(?:commits?|changements|modifications|tout))?"
                         r"(?: (?:de|d|du|pour))?(?: (.+?))??( sur (?:git ?hub|git))?", text)
    if not found or (found[1] == "envoie" and not found[3]):  # « envoie » seul peut viser autre chose
        return None
    if not found[2]:
        return order("git_push", target=last) if last else None
    wanted = voice_intent.sound(found[2])
    project = next((p for p in projects if voice_intent.sound(p) == wanted), None)
    return order("git_push", target=project) if project else None


NUMBERS = {"un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7, "huit": 8, "neuf": 9, "dix": 10,
           "quinze": 15, "vingt": 20, "trente": 30, "quarante cinq": 45}
AMOUNT = r"(\d+|" + "|".join(NUMBERS) + r")"
UNITS = {"seconde": 1, "minute": 60, "heure": 3600}


def seconds(amount, unit):
    return int(amount if amount.isdigit() else NUMBERS[amount]) * UNITS[unit.rstrip("s")]


def reminding(said, text):
    """« minuteur 10 minutes », « rappelle-moi dans 20 minutes d'appeler Paul », « à 15h30 »."""
    timer = re.fullmatch(rf"(?:(?:mets|lance|demarre) )?(?:un )?(?:minuteur|timer|chrono)(?: de| pour| dans)? {AMOUNT} (secondes?|minutes?|heures?)", text)
    if timer:
        return order("remind", value=str(seconds(timer[1], timer[2])))
    later = re.fullmatch(rf"rappelle (?:(.+?) )?dans {AMOUNT} (secondes?|minutes?|heures?)(?: (.+))?", text)
    at = re.fullmatch(r"rappelle (?:(.+?) )?a (\d{1,2}) ?(?:h|heures?) ?(\d{2})?(?: (.+))?", text)
    if not later and not at:
        return None
    # Le texte du rappel garde les accents : on le reprend dans la phrase dite.
    words = re.sub(r"(?i)^.*?rappelle(?:[- ]moi)?\s*", "", WAKE.sub("", said))
    days, evening = 0, False
    if later:
        value = str(seconds(later[2], later[3]))
        words = re.sub(r"(?i)\s*\bdans\s+\S+\s+(?:secondes?|minutes?|heures?)\b", "", words)
    else:
        # « demain » ne compte comme date que collé à l'heure : « la réunion de demain » reste du texte.
        day = r"(?:(apr[eè]s[- ]demain|demain)(?:\s+(matin|soir))?)"
        moment = re.search(rf"(?i)(?:\b{day}\s+)?(?<!\w)[àa]\s+\d{{1,2}}\s*h(?:eures?)?(?:\s*\d{{2}})?(?:\s+{day}\b)?", words)
        hour = int(at[2])
        if moment:
            named = moment[1] or moment[3]
            days = 0 if not named else 2 if named.lower().startswith("apr") else 1
            evening = (moment[2] or moment[4] or "").lower() == "soir"
            words = words[:moment.start()] + " " + words[moment.end():]
        hour += 12 if evening and hour < 12 else 0
        value = (f"+{days} " if days else "") + f"{hour}:{at[3] or '00'}"
    words = " ".join(words.split())
    words = re.sub(r"(?i)^(?:de |d['’]|que |qu['’])", "", words).strip(" .!")
    return order("remind", value=value, query=words, slow=bool(words))


def calculating(said):
    """« combien font 15 fois 240 », « 20 % de 350 »."""
    text = WAKE.sub("", said).lower().replace(",", ".").strip(" .?!")
    found = re.fullmatch(r"(?:(?:combien (?:font|fait|ça fait)|calcule|ça fait combien)\s+)?([\d .%+\-*/x×÷()]*(?:(?:fois|plus|moins|divisé par|multiplié par|pour ?cent de|% de)[\d .%+\-*/x×÷()]*)+|[\d .()]+[+*/x×÷\-][\d .+*/x×÷()\-]+)(?:\s*(?:ça fait combien|égale? combien))?", text)
    if not found:
        return None
    expression = found[1]
    for word, sign in (("divisé par", "/"), ("multiplié par", "*"), ("fois", "*"), ("plus", "+"), ("moins", "-"),
                       ("×", "*"), ("÷", "/"), ("x", "*")):
        expression = expression.replace(word, sign)
    expression = re.sub(r"(?:pour ?cent|%)\s*de", "/100*", expression)
    expression = re.sub(r"(?<=\d) (?=\d{3}\b)", "", expression).strip()
    return order("calculate", value=expression) if re.search(r"\d\s*[+*/\-]\s*[\d(]", expression) else None


def services(said, text, projects, last):
    found = reminding(said, text) or calculating(said)
    if found:
        return found
    if re.fullmatch(r"(?:(?:quels sont |liste )?(?:mes |les )?rappels|mes minuteurs)", text):
        return order("reminders")
    if re.fullmatch(r"(?:annule|supprime|arrete) (?:le |les |mes |mon )?(?:minuteur|rappels?|timer)s?", text):
        return order("reminders", value="cancel")
    if re.fullmatch(r"(?:aide|(?:qu est ce que|que|tu) (?:tu )?sais faire(?: quoi)?|tu peux faire quoi|qu est ce que je peux (?:te )?(?:dire|demander))", text):
        return order("help")
    query = re.match(r"(?i)\W*(?:apollo\W+)?(?:cherche|recherche|googl\w*)\s+(.+?)\s+sur\s+(?:internet|google|le web)\W*$|"
                     r"\W*(?:apollo\W+)?(?:cherche|recherche)\s+sur\s+(?:internet|google|le web)\s+(.+?)\W*$", said)
    if query:
        return order("search", query=query[1] or query[2], slow=True)
    site = re.fullmatch(r"(?:ouvre|va sur|lance) (?:moi )?(?:mon |ma |le |l )?(gmail|youtube|github|agenda|drive|google|app store connect|linkedin)", text)
    if site:
        return order("open_site", target=site[1])
    state = re.fullmatch(r"(?:(?:donne )?(?:l )?(?:etat|statut|status)(?: git)?(?: de| d| du)?|git status(?: de)?) ?(.*)", text)
    if state:
        wanted = voice_intent.sound(state[1]) if state[1] else voice_intent.sound(last)
        project = next((p for p in projects if voice_intent.sound(p) == wanted), None)
        return order("repo_state", target=project) if project else None
    closing = re.fullmatch(r"(?:ferme|quitte) (?:l application |l appli )?(.+)", text)
    if closing and not any(voice_intent.sound(p) == voice_intent.sound(closing[1]) for p in projects):
        wanted = voice_intent.squash(closing[1])
        app = next((i.get_display_name() for i in apps.installed().values() if wanted in voice_intent.squash(i.get_display_name())), None)
        return order("close_app", target=app) if app and len(wanted) > 3 else None
    return None


def match(said, projects, last=""):
    """La commande, ou None. « hold » : attendre « terminé » (texte libre ou geste à relire)."""
    text = lean(flat(said))
    for pattern, command in RULES:
        if re.fullmatch(pattern, text):
            return dict(command)
    sent = pushing(text, projects, last) or pulling(text, last)
    if sent:
        return sent
    if last and re.fullmatch(r"(?:lance|demarre)(?: (?:le|la))?", text):
        return order("run_project", target=last)
    service = services(said, text, projects, last)
    if service:
        return service
    level = re.fullmatch(r"(?:(?:mets|regle) )?(?:le )?(?:son|volume) a (\d{1,3})(?: pour ?cent| %)?", text)
    if level:
        return order("volume", value=level[1])
    if last and re.fullmatch(r"(?:lance|demarre) (?:le |la |l )?(?:simulateur|serveur|appli|application|projet)", text):
        return order("run_project", target=last)
    place = re.fullmatch(r"ouvre (?:(?:le |un )?terminal (?:de|d|dans|sur) (.+)|(.+?) dans (antigravity|un terminal|le terminal))", text)
    if place:
        name = voice_intent.sound(place[1] or place[2])
        project = next((p for p in projects if voice_intent.sound(p) == name), None)
        if project:
            return order("open_project", target=project, value="antigravity" if place[3] == "antigravity" else "terminal")
    folder = re.fullmatch(r"ouvre (?:(?:mes|les|le dossier|le dossier des|mon|le) )?(telechargements|documents|images|videos|musique|bureau|"
                          r"gestionnaire de fichiers|dossier personnel)", text)
    if folder:
        return order("open_folder", target=folder[1])
    stopped = stopping(text, last)
    if stopped:
        return stopped
    move = re.fullmatch(rf"(?:deplace|mets|range) (le dernier|la derniere|les|tous les|toutes les) (\w+)"
                        rf"(?: (?:des|du|de) {FOLDERS})? dans (?:les |le |mes )?{FOLDERS}", text)
    if move and move[2] in TYPES:
        return order("move", value=TYPES[move[2]], source=move[3] or "", dest=move[4], all=move[1] in ("les", "tous les", "toutes les"))
    started = running(text)
    if started:
        return started
    opening = re.fullmatch(r"(?:(?:ouvre|lance)(?: (?:le projet|le dossier|l application|l appli))? )?(.+?)(?: (dossier|terminal|antigravity))?", text)
    if not opening:
        return None
    name, where, verb = opening[1], opening[2], text.startswith(("ouvre", "lance"))
    project = next((p for p in projects if voice_intent.sound(p) == voice_intent.sound(name)), None)
    if project and (verb or where):  # « Atlas » seul ne fait rien : trop facile à entendre par hasard
        return order("open_project", target=project, value=where or "dossier")
    if verb and not where:
        wanted = voice_intent.squash(name)
        names = [i.get_display_name() for i in apps.installed().values()]
        app = next((n for n in names if voice_intent.squash(n) == wanted), None)
        if not app and len(wanted) > 3:  # « Chrome » pour « Google Chrome », s'il n'y en a qu'une
            partial = [n for n in names if wanted in (voice_intent.squash(w) for w in n.split())]
            app = partial[0] if len(partial) == 1 else None
        if app:
            return order("open_app", target=app)
    return None
