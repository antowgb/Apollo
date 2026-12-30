"""Les outils d'Apollo, décrits à un seul endroit : le modèle local et l'agent lisent la même liste."""
from dataclasses import dataclass, field

import commands


@dataclass
class Tool:
    run: object                      # run(étape) -> (réussi, réponse courte)
    help: str                        # ce que le modèle lit
    needs: tuple = ()                # champs obligatoires
    may: tuple = ()                  # champs facultatifs
    addressed: bool = False          # seulement si on a dit « Apollo » : jamais sur une phrase entendue à côté
    confirm: object = field(default=None)  # confirm(étape) -> question à poser avant, ou None
    reads: bool = False              # regarde sans rien changer : permis à tout moment dans la boucle
    planned: bool = True             # proposé au premier découpage ; sinon, seulement dans la boucle


def lazy(name):
    return lambda step: getattr(commands, name)(step)


def extra(name):
    def run(step):
        import extras
        return getattr(extras, name)(step)
    return run


FILE = ("query", "source", "all")
TOOLS = {
    "run_project": Tool(lazy("run_project"), "lancer un projet (simulateur, serveur). target=projet", ("target",)),
    "stop_project": Tool(lazy("stop_project"), "arrêter son serveur. target=projet, ou « tout »", ("target",)),
    "restart_project": Tool(lazy("restart_project"), "le relancer. target=projet", ("target",)),
    "git_pull": Tool(lazy("git_pull"), "récupérer les commits d'un projet (git pull). target=projet", ("target",)),
    "git_push": Tool(lazy("git_push"), "commit et push d'un projet (envoyer sur GitHub). target=projet", ("target",), addressed=True),
    "open_project": Tool(lazy("open_project"), "ouvrir un projet. target=projet ; value=dossier, antigravity ou terminal", ("target",), ("value",)),
    "open_folder": Tool(lazy("open_folder"), "ouvrir un dossier (Téléchargements, Documents, Images…). target=son nom", ("target",)),
    "open_app": Tool(lazy("open_app"), "ouvrir une application. target=son nom", ("target",)),
    "open_file": Tool(lazy("open_file"), "ouvrir un fichier. query=mots du nom (vide si « le dernier ») ; value=type (pdf, image, video, audio, document, vide) ; source=dossier", ("value",), FILE),
    "move": Tool(lazy("move"), "déplacer des fichiers. query, value=type, source=départ, dest=arrivée ; all=true s'ils sont plusieurs", ("value", "dest"), FILE),
    "rename": Tool(lazy("rename"), "renommer un fichier. query, source ; dest=nouveau nom", ("query", "dest"), ("source",)),
    "trash": Tool(lazy("trash"), "mettre à la corbeille. query, value=type, source ; all", ("value",), FILE, addressed=True, confirm=lazy("trash_question")),
    "undo": Tool(lazy("undo"), "annuler le dernier déplacement ou renommage"),
    "volume": Tool(lazy("volume"), "value=up, down, mute (couper), unmute (rétablir) ou 0 à 100", ("value",)),
    "brightness": Tool(lazy("brightness"), "value=up ou down", ("value",)),
    "media": Tool(lazy("media"), "value=play, pause, next ou previous", ("value",)),
    "wifi": Tool(lazy("wifi"), "value=on ou off", ("value",)),
    "bluetooth": Tool(lazy("bluetooth"), "value=on ou off", ("value",)),
    "lock": Tool(lazy("lock"), "verrouiller l'écran", addressed=True),
    "screenshot": Tool(lazy("screenshot"), "capture d'écran"),
    "info": Tool(None, "question sur le PC ou les projets. value=heure, batterie, disque, agents, projets, builds, apps ou quota", ("value",), reads=True),
    "remind": Tool(extra("remind"), "minuteur ou rappel. value=durée en secondes, ou heure HH:MM (« +1 HH:MM » pour demain) ; query=quoi rappeler", ("value",), ("query",)),
    "reminders": Tool(extra("reminders"), "lister les rappels, ou value=cancel pour les annuler", may=("value",)),
    "calculate": Tool(extra("calculate"), "calcul. value=l'expression avec + - * /", ("value",)),
    "search": Tool(extra("search"), "chercher sur internet. query=les mots", ("query",), addressed=True),
    "open_site": Tool(extra("open_site"), "ouvrir un site. target=gmail, youtube, github, agenda, drive, google, app store connect ou linkedin", ("target",)),
    "repo_state": Tool(extra("repo_state"), "état git d'un projet (modifié, à envoyer, à récupérer). target=projet. Pas pour savoir si son serveur tourne", ("target",), reads=True),
    "project_status": Tool(lazy("project_status"), "dire si le serveur d'un projet tourne. target=projet", ("target",), reads=True, planned=False),
    "find_files": Tool(lazy("find_files"), "chercher des fichiers. query=mots du nom ; value=type ; source=dossier, vide pour tous", ("query",), ("value", "source"), reads=True, planned=False),
    "close_app": Tool(extra("close_app"), "fermer les fenêtres d'une application. target=son nom", ("target",), addressed=True),
    "help": Tool(extra("help_"), "dire ce qu'Apollo sait faire", reads=True),
    "answer": Tool(None, "répondre à une question sur ce qu'Apollo a fait, les projets ou le PC", reads=True),
    "agent": Tool(None, "tout le reste qui est une vraie tâche (coder, écrire, chercher, analyser). target=projet s'il est nommé", may=("target",), addressed=True),
    "unknown": Tool(None, "phrase sans demande, ou incompréhensible", addressed=True),
}


def shape(name, tool):
    fields = {f: {"type": "boolean" if f == "all" else "string"} for f in (*tool.needs, *tool.may)}
    return {"type": "object", "properties": {"action": {"type": "string", "enum": [name]}, **fields},
            "required": ["action", *tool.needs, *(f for f in ("query",) if f in tool.may and name in NAMED)], "additionalProperties": False}


NAMED = ("open_file", "move", "trash")  # « la facture », « le devis » : le mot qui désigne le fichier
LOOK = ("project_status", "repo_state", "info", "find_files")


def choices(allowed, projects, retry=False):
    """Un tour de boucle : regarder, faire une étape du plan telle quelle, ou finir."""
    def fixed(step):
        """L'étape du plan, champs figés ; après un fichier introuvable, le dossier et le nom se corrigent."""
        free = ("source", "query") if retry else ()
        fields = {k: {"type": "string"} if k in free else {"enum": [v]} for k, v in step.items()
                  if v not in ("", None) and k not in ("file", "paths", "day")}
        fields.update({k: {"type": "string"} for k in free})
        return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}

    look = [shape(n, TOOLS[n]) for n in LOOK]
    for form in look:
        if "target" in form["properties"] and projects:
            form["properties"]["target"] = {"type": "string", "enum": list(projects)}
    look[LOOK.index("info")]["properties"]["value"] = {"type": "string", "enum": ["heure", "batterie", "disque", "agents", "projets", "builds"]}
    end = {"type": "object", "properties": {"action": {"type": "string", "enum": ["finish"]}}, "required": ["action"], "additionalProperties": False}
    return {"anyOf": [*look, *map(fixed, allowed), end]}


def schema():
    """La forme de réponse imposée au modèle : une à cinq étapes, chacune avec les champs de son outil."""
    steps = {"type": "array", "minItems": 1, "maxItems": 5, "items": {"anyOf": [shape(n, t) for n, t in TOOLS.items() if t.planned]}}
    return {"type": "object", "properties": {"steps": steps}, "required": ["steps"]}


def guide():
    return "\n".join(f"- {name} : {tool.help}" for name, tool in TOOLS.items() if tool.planned)
