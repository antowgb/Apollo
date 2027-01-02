"""Short, unambiguous orders, French or English, recognized without a model: they run as soon as the sentence ends.

The whole sentence must match. One word too many and the local model decides (after "done" / "terminé").
"""
import re
import unicodedata

import apps
import config
import local
import voice_intent

WAKE = re.compile(r"^\W*(?:(?:h?[ée]y?|et|ok|okay|dis|salut|hi|hello)\W+)?(?:apol+o+n?|[aà] pol+o)\b[\s,.;:!?…-]*", re.I)
FOLDERS = r"(telechargements|documents|images|videos|musique|bureau)"
FOLDERS_EN = r"(downloads|documents|pictures|images|videos|music|desktop)"
# What is said in English → the internal folder key, which is the French one.
FOLDER_NAMES = {"downloads": "telechargements", "pictures": "images", "music": "musique", "desktop": "bureau",
                "file manager": "gestionnaire de fichiers", "home": "dossier personnel"}
TYPES = {"pdf": "pdf", "image": "image", "images": "image", "photo": "image", "photos": "image", "video": "video",
         "videos": "video", "document": "document", "documents": "document", "fichier": "", "fichiers": "",
         "pdfs": "pdf", "picture": "image", "pictures": "image", "file": "", "files": ""}


# Start of a request addressed to Apollo during a conversation: everything else is ignored.
VERB = re.compile(r"(?:(?:tu peux|peux tu|est ce que tu peux|can you|could you|would you|will you) )?(?:please )?(?:me )?"
                  r"(?:ouvre|lance|demarre|relance|arrete|stoppe|ferme|deplace|mets|range|renomme|"
                  r"retiens|note|cherche|trouve|montre|donne|dis|quel|quelle|quels|combien|monte|baisse|coupe|active|verrouille|"
                  r"prends|fais|remets|supprime|rappelle|ferme|quitte|calcule|repete|redis|minuteur|timer|aide|annule|va sur|jette|envoie|corrige|demande|nouvelle|reprends|recupere|pull|poule|push|pousse|commit|refais|recommence|encore|"
                  r"open|launch|start|run|restart|stop|kill|close|quit|move|put|rename|remember|search|look up|find|show|give|tell|what|which|how much|how many|"
                  r"turn|raise|lower|increase|decrease|mute|unmute|enable|disable|switch|lock|take|delete|remove|trash|throw|"
                  r"remind|calculate|compute|repeat|help|cancel|undo|go to|send|fix|ask|resume|fetch|redo|again|set|play|pause|skip)\b")
CLOSE = re.compile(r"(?:(?:ok|non) )?(?:termine[rz]?|c est termine|j ai (?:fini|termine)|merci(?: apollo| beaucoup| c est tout| c est bon)?|c est (?:bon|tout)(?: merci)?|stop ecoute|"
                   r"arrete (?:d ecouter|l ecoute)|au revoir|tais toi)"
                   r"|(?:(?:ok|okay|no) )?(?:done|all done|(?:i m|i am|we re) (?:done|finished)|(?:that s|that is) (?:it|all)|"
                   r"(?:thanks|thank you)(?: apollo| very much| that s all| that s it)?|stop listening|good ?bye|bye(?: apollo)?|be quiet|shut up)")
OPEN = re.compile(r"(?:reste avec moi|(?:passe en )?mode (?:conversation|continu)|ecoute(?: moi)? en continu"
                  r"|stay with me|(?:(?:switch|go) (?:to|into) |start |enter )?(?:conversation|continuous) mode|"
                  r"keep listening(?: to me)?|listen continuously)")


def addressed(said, projects):
    """During a conversation: a short sentence that holds a request, wherever it is."""
    if question(said):
        return len(said.split()) <= 12
    text = lean(flat(heard(said)))
    words = text.split()
    return bool(VERB.match(text) or (len(words) <= 16 and any(VERB.match(" ".join(words[i:])) for i in range(len(words)))))


def order(action, **fields):
    return {"action": action, **fields}


# What people put in front of an order when speaking, and the verb forms the transcription gives back.
FILLER = re.compile(r"^(?:(?:euh|alors|non|et|ok|okay|oui|bon|bah|ben|maintenant|ensuite|puis|apres|du coup|vas y|apollo|"
                    r"s il te plait|stp|est ce que tu peux|tu peux|tu pourrais|peux tu|je veux que tu|il faut|en fait|tu|me|moi|"
                    r"um|uh|so|and|no|yes|yeah|well|now|then|alright|all right|hey|please|actually|just|go ahead and|"
                    r"can you|could you|would you|will you|i want you to|i need you to|i d like you to|you need to|we need to|you)(?: |$))+")
FORMS = {"arreter": "arrete", "arretes": "arrete", "stopper": "stoppe", "lancer": "lance", "lances": "lance",
         "relancer": "relance", "relances": "relance", "redemarrer": "redemarre", "demarrer": "demarre", "ouvrir": "ouvre",
         "ouvres": "ouvre", "recuperer": "recupere", "recuperes": "recupere", "fermer": "ferme"}


# A request to be written out or thought about waits for "done"; the rest goes after a silence.
WRITING = re.compile(r"(?:demande|nouvelle|nouvel|reprends la discussion|continue la discussion|antigravity|corrige|code|ecris|redige|"
                     r"note|prends une note|cree|ajoute|modifie|implemente|analyse|explique|resume|traduis|cherche|fais moi|peux tu ecrire|"
                     r"ask|new (?:conversation|discussion|chat|session)|(?:resume|continue) (?:the )?(?:conversation|discussion|chat)|"
                     r"take a note|jot down|fix|write|draft|create|add|change|modify|edit|implement|analy[sz]e|explain|summari[sz]e|translate|search|look for|make me)\b")
UNFINISHED = re.compile(r"(?:,|\b(?:et|puis|de|du|des|dans|le|la|les|un|une|sur|pour|avec|a|que|ensuite|apres|"
                        r"and|then|of|from|the|an|for|with|to|in|my|after))\s*[.…]*$", re.I)


def waits(said):
    """True if the sentence does not sound finished, or is being written out: a silence is not enough."""
    return bool(UNFINISHED.search(said.strip()) or WRITING.match(lean(flat(said))))


QUESTION = re.compile(r"(?:(?:et|alors|mais|du coup|euh|non|ok) )*(?:t as|tu as|as tu|est ce|c est (?:fait|bon)|qu est ce|qu as tu|"
                      r"quoi|quel|quels|quelle|quelles|combien|pourquoi|comment|ou en |il y a|y a t il|ca (?:tourne|marche))\b"
                      r"|(?:(?:and|so|but|um|uh|no|ok|okay) )*(?:did you|have you|has|do you|does|are you|is|are|was|any|"
                      r"what|which|how|why|where|when)\b")
REQUEST = re.compile(r"\b(?:tu peux|peux tu|tu pourrais|pourrais tu|tu veux bien)\b|(?<!what )\b(?:can|could|would|will) you\b")


def question(said):
    text = flat(said)
    if REQUEST.search(text):
        return False
    return bool(QUESTION.match(text)) or said.rstrip().endswith("?")


def heard(said):
    """Words the transcription mixes up: "poule" or "pool" for "pull"."""
    said = re.sub(r"\b(lance|lancer|ouvre|ouvrir|ferme|fermer|relance|open|launch|start|close|restart)( moi)? (?:cloud|claud|clode|claude)\b(?! code)",
                  r"\1\2 Claude", said, flags=re.I)
    # "the pool", "swimming pool" are real English words.
    return re.sub(r"\b(?<!swimming )(?<!the )(?<!car )(?:poule|poules|poul[eé]e?|pool|pooler|poul)(?!\w)", "pull", said, flags=re.I)


def lean(text):
    """The order without its lead-in words: "non, et tu peux relancer" becomes "relance"."""
    text = " ".join(FORMS.get(word, word) for word in FILLER.sub("", text).split())
    return re.sub(r"(?: d abord| avant| pour commencer| first| to begin with| for me| right now| now)+$", "", text)


def flat(text):
    text = "".join(c for c in unicodedata.normalize("NFD", WAKE.sub("", text).lower()) if not unicodedata.combining(c))
    text = " ".join(re.findall(r"[a-z0-9]+", text))
    return re.sub(r"^(?:euh |alors |s il te plait |stp |um |uh |please )+|(?: s il te plait| stp| merci| please| thanks| thank you)+$", "", text)


UP, DOWN = r"(?:monte|augmente|plus de|plus)", r"(?:baisse|diminue|moins de|moins)"
SOME = r"(?: un peu)?(?: (?:le|la|de))?"
BIT = r"(?: a (?:bit|little))?"
SOUND = r"(?:the |my )?(?:volume|sound)"
LIGHT = r"(?:the |my )?(?:screen )?brightness"
MUSIC = r"(?:the |my )?(?:music|song|video|playback)"
TRACK = r"(?: (?:song|track|one|video))?"
ASK = r"(?:(?:tell|show|give) me )?"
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
    # English
    (rf"(?:turn up|raise|increase) {SOUND}{BIT}|turn (?:{SOUND}|it) up{BIT}|volume up|(?:(?:turn|make) it )?(?:a (?:bit|little) )?louder",
     order("volume", value="up")),
    (rf"(?:turn down|lower|decrease) {SOUND}{BIT}|turn (?:{SOUND}|it) down{BIT}|volume down|(?:(?:turn|make) it )?(?:a (?:bit|little) )?(?:quieter|softer)",
     order("volume", value="down")),
    (rf"mute(?: {SOUND}| it)?|(?:turn|switch) off {SOUND}|(?:turn|switch) {SOUND} off", order("volume", value="mute")),
    (rf"unmute(?: {SOUND}| it)?|(?:turn|switch) (?:back )?on {SOUND}|(?:turn|switch) {SOUND} (?:back )?on", order("volume", value="unmute")),
    (rf"(?:turn up|raise|increase) {LIGHT}{BIT}|turn {LIGHT} up{BIT}|brightness up|(?:make the screen )?brighter", order("brightness", value="up")),
    (rf"(?:turn down|lower|decrease) {LIGHT}{BIT}|turn {LIGHT} down{BIT}|brightness down|dim the screen", order("brightness", value="down")),
    (rf"(?:pause|stop) {MUSIC}", order("media", value="pause")),
    (rf"(?:play|resume|continue|unpause) {MUSIC}|unpause", order("media", value="play")),
    (rf"(?:(?:play )?(?:the )?)?next{TRACK}|skip(?: (?:this|the|it))?{TRACK}", order("media", value="next")),
    (rf"(?:(?:play )?(?:the )?)?previous{TRACK}", order("media", value="previous")),
    (r"(?:turn|switch) off (?:the )?wi ?fi|(?:turn|switch) (?:the )?wi ?fi off|disable (?:the )?wi ?fi", order("wifi", value="off")),
    (r"(?:turn|switch) on (?:the )?wi ?fi|(?:turn|switch) (?:the )?wi ?fi on|enable (?:the )?wi ?fi", order("wifi", value="on")),
    (r"(?:turn|switch) off (?:the )?bluetooth|(?:turn|switch) (?:the )?bluetooth off|disable (?:the )?bluetooth", order("bluetooth", value="off")),
    (r"(?:turn|switch) on (?:the )?bluetooth|(?:turn|switch) (?:the )?bluetooth on|enable (?:the )?bluetooth", order("bluetooth", value="on")),
    (rf"{ASK}how much battery(?: (?:is )?left| do i have(?: left)?)?|(?:{ASK}|what s |what is )(?:the |my )?battery(?: level| percentage| status)?|"
     r"battery(?: level| percentage| status)?", order("info", value="batterie")),
    (rf"{ASK}(?:what time is it|what time it is|(?:what s |what is )?the time)", order("info", value="heure")),
    (rf"{ASK}how much (?:disk|storage)(?: space)?(?: (?:is )?(?:left|free)| do i have(?: left)?)?|(?:{ASK}(?:the |my )?)?(?:disk|storage)(?: space)?",
     order("info", value="disque")),
    (r"(?:(?:which|any) )?agents?(?: (?:are |is )?waiting(?: for me)?)?", order("info", value="agents")),
    (r"(?:the |my |any )?builds?", order("info", value="builds")),
    (r"(?:the |my )?projects", order("info", value="projets")),
    (r"undo(?: that| it| the (?:last )?move)?|put (?:it|that|them) back", order("undo")),
    (r"lock(?: it| (?:the |my )?(?:screen|computer|pc|laptop|machine))?", order("lock")),
    (r"(?:(?:take|grab) (?:a )?)?screen ?shot", order("screenshot")),
    (r"(?:demarre|lance|commence) ma journee|ouvre ma session", order("start_session")),
    (r"(?:start|begin|launch) my day|start my session", order("start_session")),
]


RUN = re.compile(r"(?:(lance|demarre|execute|ouvre|launch|start|run|open|boot up|fire up|spin up)(?: moi)? )?(?:(?:le|la|l|the) )?"
                 r"(?:(simulateur|simulation|serveur|preview|apercu|simulator|server|dev server) )?"
                 r"(?:(?:de|d|du|of|for) )?(?:(?:le |the )?(?:projet|project) )?(.+?)(?: (simulateur|en local|simulator|server|dev server|locally|project))?")
STARTS = ("lance", "demarre", "execute", "launch", "start", "run", "boot up", "fire up", "spin up")


def entry_of(name):
    """The local project said, or None."""
    wanted = voice_intent.sound(name)
    return next((e for e in local.entries() if wanted in (voice_intent.sound(e["name"]), voice_intent.sound(e["dir"]))), None)


def running(text):
    """"lance Atlas", "the Atlas simulator", "run Atlas locally": the project to start."""
    found = RUN.fullmatch(text)
    if not found:
        return None
    verb, thing, name, after = found.groups()
    if not (thing or after or verb in STARTS):
        return None
    entry = entry_of(name)
    return order("run_project", target=entry["name"]) if entry else None


STOP = re.compile(r"(arrete|arreter|arretes|stop|stoppe|stopper|coupe|ferme|tue|kill|eteins|relance|redemarre|shut down|shutdown|close|restart|reboot)"
                  r"(?: moi)?(?: (le|la|l|les|ca|the|it|that|this|them))?"
                  r"(?: (?:simulateur|simulation|serveur|preview|apercu|projet|appli|application|simulator|server|dev server|project|app))?"
                  r"(?: (?:de|d|du|of|for))?(?: (.+?))??(?: (?:simulator|server|dev server|preview|project|app))?")
EVERYTHING = ("tout", "tous les serveurs", "tous les projets", "everything", "all", "all servers", "all the servers", "all projects",
              "all the projects")


def stopping(text, last):
    """"arrête Atlas", "stop the simulator", "restart it": without a name, the last project started."""
    found = STOP.fullmatch(text)
    if not found:
        return None
    verb, _, name = found.groups()
    action = "restart_project" if verb in ("relance", "redemarre", "restart", "reboot") else "stop_project"
    if name in EVERYTHING:
        return order("stop_project", target="tout")
    if name in (None, "le", "la", "ca", "it", "that"):
        return order(action, target=last) if last else None
    entry = entry_of(name)
    return order(action, target=entry["name"]) if entry else None


YES = re.compile(r"(?:oui|ouais|ok|vas y|confirme|d accord|oui vas y|oui c est bon|"
                 r"yes|yeah|yep|yup|sure|okay|confirm|go ahead|do it|yes go ahead|yes do it|yes please|of course)")
NO = re.compile(r"(?:non|annule|laisse|laisse tomber|non merci|surtout pas|"
                r"no|nope|cancel|never ?mind|forget it|leave it|don t|do not|no don t|stop|absolutely not)")
AGAIN = re.compile(r"(?:encore(?: une fois)?|refais(?: le| la)?|recommence|pareil|la meme chose|"
                   r"again|once (?:more|again)|one more time|do (?:it|that) again|redo(?: it| that)?|same(?: thing)?(?: again)?)")
REPEAT = re.compile(r"(?:repete|redis|tu as dit quoi|t as dit quoi|pardon|comment|"
                    r"repeat(?: that| it)?|say (?:that|it) again|what did you say|come again)")
IT = re.compile(r"ouvre(?: moi)? (?:le|la|ca)|open (?:it|that|this)")
THEN = re.compile(r"\s*(?:,|\bpuis\b|\bensuite\b|\bet\b(?:\s+(?:puis|apr[eè]s|ensuite)\b)?|\bthen\b|\bafter that\b|"
                  r"\band\b(?:\s+(?:then|after that|also)\b)?)\s*|\s+(?=(?:pull|relance|restart)\b)", re.I)


def plan(said, projects, mem):
    """The steps recognized without a model, or None. A sentence with several verbs must be recognized entirely."""
    # "commit et push" is a single move.
    said = re.sub(r"(?i)\b(?:commit|comite)s? (?:et|puis|and|then) (?=push|pousse)", "", heard(said))
    text = flat(said)
    if mem.pending():
        if YES.fullmatch(text):
            return [order("yes")]
        if NO.fullmatch(text):
            return [order("no")]
    text = lean(text)
    if REPEAT.fullmatch(text):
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
    parts = [p for p in THEN.split(WAKE.sub("", said).strip(" .!?")) if p and lean(flat(p))]  # "non," does not count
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


# (pattern, needs a name). The first pattern whose name is a known project wins.
PULLS = [
    (r"(?:git )?pull(?: (?:all )?(?:the )?(?:(?:latest|last|new) )?(?:commits?|changes|repo|whole repo|everything)| (?:the )?latest| everything| all)?"
     r"(?: (?:of|for|from|on))?(?: (.+?))?", False),
    (r"(?:fetch|get|grab) (?:the )?(?:(?:latest|last|new) )?(?:commits|changes)(?: (?:of|for|from|on))?(?: (.+?))?", False),
    (r"update (?:the )?(.+?)(?: from git ?hub)?", True),
    (r"(?:recupere|pull|poule|pool|poul|tire)(?: les)?(?: derniers)?(?: (?:commits?|comm?ites?|comit|changements|modifications|tout le (?:repo|depot)|le (?:repo|depot)|tout))?(?: (?:de|d|du|pour))?(?: (.+?))?", False),
    (r"mets a jour(?: les)?(?: derniers)?(?: (?:commits?|changements|modifications|le (?:repo|depot)))?(?: (?:de|d|du|pour))?(?: (.+?))?", True),
]


def pulling(text, last):
    if re.fullmatch(r"(?:fais|lance) (?:un |le )?(?:pull|poule|pool)|(?:do|run|make) (?:a )?(?:git )?(?:pull|pool)", text):
        text = "pull"
    for pattern, named in PULLS:
        found = re.fullmatch(pattern, text)
        if not found:
            continue
        if not found[1] or found[1] == "it":
            if named:
                continue
            return order("git_pull", target=last) if last else None
        entry = entry_of(found[1])
        if entry:
            return order("git_pull", target=entry["name"])
    return None


def pushing(text, projects, last):
    """"push Atlas", "commit et push", "send Atlas to GitHub": the push window opens."""
    found = re.fullmatch(r"(?:(?:fais|do|run) (?:un |le |a )?)?(?:git )?(push|pousse|commit|comite|envoie|send)"
                         r"(?: (?:le |les |the |my )?(?:commits?|changements|modifications|changes|tout|everything|code))??"
                         r"(?: (?:de|d|du|pour|of|for|from))?(?: (.+?))??( (?:sur|to|on) (?:git ?hub|git))?", text)
    if not found or (found[1] in ("envoie", "send") and not found[3]):  # "envoie" alone may mean something else
        return None
    if not found[2] or found[2] == "it":
        return order("git_push", target=last) if last else None
    wanted = voice_intent.sound(found[2])
    project = next((p for p in projects if voice_intent.sound(p) == wanted), None)
    return order("git_push", target=project) if project else None


NUMBERS = {"un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7, "huit": 8, "neuf": 9, "dix": 10,
           "quinze": 15, "vingt": 20, "trente": 30, "quarante cinq": 45}
NUMBERS_EN = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
              "fifteen": 15, "twenty": 20, "thirty": 30, "forty five": 45}
AMOUNT = r"(\d+|" + "|".join(NUMBERS) + r")"
AMOUNT_EN = r"(\d+|" + "|".join(NUMBERS_EN) + r")"
UNITS = {"seconde": 1, "minute": 60, "heure": 3600, "second": 1, "hour": 3600}


def seconds(amount, unit):
    return int(amount if amount.isdigit() else {**NUMBERS, **NUMBERS_EN}[amount]) * UNITS[unit.rstrip("s")]


def reminding(said, text):
    """"minuteur 10 minutes", "rappelle-moi dans 20 minutes d'appeler Paul", "à 15h30"."""
    timer = re.fullmatch(rf"(?:(?:mets|lance|demarre) )?(?:un )?(?:minuteur|timer|chrono)(?: de| pour| dans)? {AMOUNT} (secondes?|minutes?|heures?)", text)
    if timer:
        return order("remind", value=str(seconds(timer[1], timer[2])))
    later = re.fullmatch(rf"rappelle (?:(.+?) )?dans {AMOUNT} (secondes?|minutes?|heures?)(?: (.+))?", text)
    at = re.fullmatch(r"rappelle (?:(.+?) )?a (\d{1,2}) ?(?:h|heures?) ?(\d{2})?(?: (.+))?", text)
    if not later and not at:
        return None
    # The reminder keeps its accents: it is taken from the sentence as said.
    words = re.sub(r"(?i)^.*?rappelle(?:[- ]moi)?\s*", "", WAKE.sub("", said))
    days, evening = 0, False
    if later:
        value = str(seconds(later[2], later[3]))
        words = re.sub(r"(?i)\s*\bdans\s+\S+\s+(?:secondes?|minutes?|heures?)\b", "", words)
    else:
        # "demain" only counts as a date next to the time: "la réunion de demain" stays text.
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


def reminding_en(said, text):
    """"timer 10 minutes", "remind me in 20 minutes to call Paul", "at 3:30 pm tomorrow"."""
    text = text.replace("half an hour", "30 minutes")
    timer = (re.fullmatch(rf"(?:(?:set|start|put) )?(?:a |an )?(?:timer|countdown)(?: for| of)? {AMOUNT_EN} (seconds?|minutes?|hours?)", text)
             or re.fullmatch(rf"(?:(?:set|start) )?(?:a |an )?{AMOUNT_EN} (seconds?|minutes?|hours?) (?:timer|countdown)", text))
    if timer:
        return order("remind", value=str(seconds(timer[1], timer[2])))
    later = re.fullmatch(rf"remind me (?:.+? )?in {AMOUNT_EN} (seconds?|minutes?|hours?)(?: .+)?", text)
    at = re.fullmatch(r"remind me (?:.+? )?at (\d{1,2})(?: (\d{2}))?(?: ?(a m|p m|am|pm|o clock))?(?: .+)?", text)
    if not later and not at:
        return None
    # The reminder keeps its own spelling: it is taken from the sentence as said.
    words = re.sub(r"(?i)^.*?remind\s+me\s*", "", WAKE.sub("", said)).replace("half an hour", "30 minutes")
    if later:
        value = str(seconds(later[1], later[2]))
        words = re.sub(r"(?i)\s*\bin\s+(?:\d+|a|an|forty[- ]five|\w+)\s+(?:seconds?|minutes?|hours?)\b", "", words, count=1)
    else:
        # "tomorrow" only counts as a date next to the time: "tomorrow's meeting" stays text.
        day = r"(?:((?:the\s+)?day\s+after\s+tomorrow|tomorrow|tonight|today)(?:\s+(morning|evening|night))?)"
        moment = re.search(rf"(?i)(?:\b{day}\s+)?\bat\s+\d{{1,2}}(?:\s*[:.h]\s*\d{{2}})?(?:\s*[ap]\.?\s?m\.?(?!\w)|\s+o['’]clock)?(?:\s+{day}\b)?", words)
        hour, days, evening = int(at[1]), 0, False
        if moment:
            named = (moment[1] or moment[3] or "").lower()
            days = 2 if "after" in named else 1 if named == "tomorrow" else 0
            evening = named == "tonight" or (moment[2] or moment[4] or "").lower() in ("evening", "night")
            words = words[:moment.start()] + " " + words[moment.end():]
        half = (at[3] or "").replace(" ", "")
        if half == "pm" or (evening and half != "am"):
            hour = hour % 12 + 12
        elif half == "am":
            hour %= 12
        value = (f"+{days} " if days else "") + f"{hour}:{at[2] or '00'}"
    words = " ".join(words.split())
    words = re.sub(r"(?i)^(?:to |that |about )", "", words.strip(" .!,")).strip(" .!")
    return order("remind", value=value, query=words, slow=bool(words))


def calculating(said):
    """"combien font 15 fois 240", "20 % de 350", "what is 15 times 240"."""
    text = WAKE.sub("", said).lower().replace(",", ".").strip(" .?!")
    found = re.fullmatch(r"(?:(?:combien (?:font|fait|ça fait)|calcule|ça fait combien|how much is|what is|what['’]?s|calculate|compute)\s+)?"
                         r"([\d .%+\-*/x×÷()]*(?:(?:fois|plus|moins|divisé par|multiplié par|pour ?cent de|% de|"
                         r"times|minus|divided by|multiplied by|percent of|% of)[\d .%+\-*/x×÷()]*)+|[\d .()]+[+*/x×÷\-][\d .+*/x×÷()\-]+)"
                         r"(?:\s*(?:ça fait combien|égale? combien|equals what))?", text)
    if not found:
        return None
    expression = found[1]
    for word, sign in (("divisé par", "/"), ("multiplié par", "*"), ("divided by", "/"), ("multiplied by", "*"), ("times", "*"),
                       ("minus", "-"), ("fois", "*"), ("plus", "+"), ("moins", "-"), ("×", "*"), ("÷", "/"), ("x", "*")):
        expression = expression.replace(word, sign)
    expression = re.sub(r"(?:pour ?cent|percent|%)\s*(?:de|of)", "/100*", expression)
    expression = re.sub(r"(?<=\d) (?=\d{3}\b)", "", expression).strip()
    return order("calculate", value=expression) if re.search(r"\d\s*[+*/\-]\s*[\d(]", expression) else None


def services(said, text, projects, last):
    found = reminding(said, text) or reminding_en(said, text) or calculating(said)
    if found:
        return found
    if re.fullmatch(r"(?:(?:quels sont |liste )?(?:mes |les )?rappels|mes minuteurs|(?:(?:what are|list|show me|show) )?(?:my |the )?reminders|my timers)", text):
        return order("reminders")
    if re.fullmatch(r"(?:annule|supprime|arrete) (?:le |les |mes |mon )?(?:minuteur|rappels?|timer)s?|"
                    r"(?:cancel|delete|stop|clear) (?:(?:all )?(?:the |my )|all )?(?:timer|reminder)s?", text):
        return order("reminders", value="cancel")
    if re.fullmatch(r"(?:aide|(?:qu est ce que|que|tu) (?:tu )?sais faire(?: quoi)?|tu peux faire quoi|qu est ce que je peux (?:te )?(?:dire|demander)|"
                    r"help|what can you do|what do you do|what can i (?:say|ask)(?: you)?)", text):
        return order("help")
    query = re.match(r"(?i)\W*(?:apollo\W+)?(?:cherche|recherche|googl\w*)\s+(.+?)\s+sur\s+(?:internet|google|le web)\W*$|"
                     r"\W*(?:apollo\W+)?(?:cherche|recherche)\s+sur\s+(?:internet|google|le web)\s+(.+?)\W*$|"
                     r"\W*(?:apollo\W+)?(?:search(?:\s+for)?|look\s+up|google)\s+(.+?)\s+(?:online|on\s+(?:the\s+)?(?:internet|google|web))\W*$|"
                     r"\W*(?:apollo\W+)?(?:search|google)\s+(?:the\s+)?(?:internet|web|google)\s+for\s+(.+?)\W*$", said)
    if query:
        return order("search", query=next(g for g in query.groups() if g), slow=True)
    noted = re.match(
        r"(?i)^\W*(?:(?:tu peux|peux[- ]tu|can you|could you)\s+)?(?:please\s+)?"
        r"(?:prends\s+(?:une\s+)?note(?:\s+que|\s*:)?|note\s+cette\s+id[ée]e(?:\s+que|\s*:)?|note\s+(?:que\b|:)|"
        r"(?:take|make)\s+a\s+note(?:\s+that|\s*:)?|note\s+that\b|jot\s+down(?:\s+that|\s*:)?)\s*(.+?)\W*$",
        WAKE.sub("", said).strip(),
    )
    if noted:
        body = re.sub(r"(?i)^(?:s['’]il te pla[îi]t|stp|please)[,\s]+", "", noted[1]).strip()
        if body:
            return order("take_note", query=body, hold=True)
    extra_sites = {flat(k): k for k in config.load().get("links", {}) if isinstance(k, str) and flat(k)}
    known_sites = "|".join([*(re.escape(k) for k in extra_sites), "gmail", "youtube", "github", "agenda", "drive", "google",
                            "app store connect", "linkedin", "calendar", "google calendar", "google drive"])
    site = re.fullmatch(rf"(?:ouvre|va sur|lance|open|go to|launch) (?:moi )?(?:mon |ma |le |l |my |the )?({known_sites})", text)
    if site:
        target = extra_sites.get(site[1]) or {"calendar": "agenda", "google calendar": "agenda", "google drive": "drive"}.get(site[1], site[1])
        return order("open_site", target=target)
    state = re.fullmatch(r"(?:(?:donne )?(?:l )?(?:etat|statut|status)(?: git)?(?: de| d| du| of| for)?|git status(?: de| of| for)?|"
                         r"(?:(?:give me|show me) )?(?:the )?(?:git )?(?:status|state)(?: of| for)?) ?(.*)", text)
    if state:
        wanted = voice_intent.sound(state[1]) if state[1] else voice_intent.sound(last)
        project = next((p for p in projects if voice_intent.sound(p) == wanted), None)
        return order("repo_state", target=project) if project else None
    closing = re.fullmatch(r"(?:ferme|quitte|close|quit|exit) (?:l application |l appli |the app |the application )?(.+)", text)
    if closing and not any(voice_intent.sound(p) == voice_intent.sound(closing[1]) for p in projects):
        wanted = voice_intent.squash(closing[1])
        app = next((i.get_display_name() for i in apps.installed().values() if wanted in voice_intent.squash(i.get_display_name())), None)
        return order("close_app", target=app) if app and len(wanted) > 3 else None
    return None


def match(said, projects, last=""):
    """The command, or None. "hold": wait for "done" (free text or a move to check)."""
    text = lean(flat(said))
    for pattern, command in RULES:
        if re.fullmatch(pattern, text):
            return dict(command)
    sent = pushing(text, projects, last) or pulling(text, last)
    if sent:
        return sent
    if last and re.fullmatch(r"(?:lance|demarre|start|launch|run)(?: (?:le|la|it))?", text):
        return order("run_project", target=last)
    service = services(said, text, projects, last)
    if service:
        return service
    level = re.fullmatch(r"(?:(?:mets|regle|set|turn|put) )?(?:le |the )?(?:son|volume|sound) (?:a|to|at) (\d{1,3})(?: pour ?cent| %| percent)?", text)
    if level:
        return order("volume", value=level[1])
    if last and re.fullmatch(r"(?:lance|demarre|start|launch|run) (?:le |la |l |the )?"
                             r"(?:simulateur|serveur|appli|application|projet|simulator|server|app|project)", text):
        return order("run_project", target=last)
    place = re.fullmatch(r"(?:ouvre|open) (?:(?:(?:le |un |a |the )?(terminal|claude) (?:de|d|dans|sur|in|for|at|on) (.+))|"
                         r"(.+?) (?:dans|sur|in|on) (antigravity|claude|github|un terminal|le terminal|a terminal|the terminal))", text)
    if place:
        where_pre, proj_pre, proj_post, where_post = place.groups()
        name = voice_intent.sound(proj_pre or proj_post)
        where = where_pre or where_post
        project = next((p for p in projects if voice_intent.sound(p) == name), None)
        if project:
            value = where if where in ("antigravity", "claude", "github") else "terminal"
            return order("open_project", target=project, value=value)
    folder = (re.fullmatch(r"ouvre (?:(?:mes|les|le dossier|le dossier des|mon|le) )?(telechargements|documents|images|videos|musique|bureau|"
                           r"gestionnaire de fichiers|dossier personnel)", text)
              or re.fullmatch(r"open (?:(?:my|the) )?(downloads|documents|pictures|images|videos|music|desktop|file manager|home)(?: folder)?", text))
    if folder:
        return order("open_folder", target=FOLDER_NAMES.get(folder[1], folder[1]))
    stopped = stopping(text, last)
    if stopped:
        return stopped
    move = re.fullmatch(rf"(?:deplace|mets|range) (le dernier|la derniere|les|tous les|toutes les) (\w+)"
                        rf"(?: (?:des|du|de) {FOLDERS})? dans (?:les |le |mes )?{FOLDERS}", text)
    if move and move[2] in TYPES:
        return order("move", value=TYPES[move[2]], source=move[3] or "", dest=move[4], all=move[1] in ("les", "tous les", "toutes les"))
    move = re.fullmatch(rf"(?:move|put) (the last|the latest|all the|all my|all|the|my) (\w+)"
                        rf"(?: (?:from|in) (?:(?:the|my) )?{FOLDERS_EN}(?: folder)?)? (?:to|into|in) (?:(?:the|my) )?{FOLDERS_EN}(?: folder)?", text)
    if move and move[2] in TYPES:
        several = move[1].startswith("all") or (move[1] in ("the", "my") and move[2].endswith("s"))
        source, dest = (FOLDER_NAMES.get(f, f) for f in (move[3] or "", move[4]))
        return order("move", value=TYPES[move[2]], source=source, dest=dest, all=several)
    started = running(text)
    if started:
        return started
    opening = re.fullmatch(r"(?:(?:ouvre|lance|open|launch|start)(?: (?:le projet|le dossier|l application|l appli|"
                           r"the project|the folder|the app|the application))? )?(.+?)(?: (dossier|terminal|antigravity|claude|github|folder|project folder))?", text)
    if not opening:
        return None
    name, where, verb = opening[1], opening[2], text.startswith(("ouvre", "lance", "open", "launch", "start"))
    where = "dossier" if where and where.endswith("folder") else where
    plain = re.sub(r"^(?:the|my) ", "", name)  # "the Atlas folder": the article only matters for projects
    project = next((p for p in projects if voice_intent.sound(p) == voice_intent.sound(plain)), None)
    if project and (verb or where):  # "Atlas" alone does nothing: too easy to hear by accident
        return order("open_project", target=project, value=where or "dossier")
    if verb and not where:
        wanted = voice_intent.squash(name)
        names = [i.get_display_name() for i in apps.installed().values()]
        app = next((n for n in names if voice_intent.squash(n) == wanted), None)
        if not app and len(wanted) > 3:  # "Chrome" for "Google Chrome", if there is only one
            partial = [n for n in names if wanted in (voice_intent.squash(w) for w in n.split())]
            app = partial[0] if len(partial) == 1 else None
        if app:
            return order("open_app", target=app)
    return None
