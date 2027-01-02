"""Apollo's tools, described in one place: the local model and the agent read the same list."""
from dataclasses import dataclass, field

import commands


@dataclass
class Tool:
    run: object                      # run(step) -> (succeeded, short reply)
    help: str                        # what the model reads
    needs: tuple = ()                # required fields
    may: tuple = ()                  # optional fields
    addressed: bool = False          # only if "Apollo" was said: never on an overheard sentence
    confirm: object = field(default=None)  # confirm(step) -> question to ask first, or None
    reads: bool = False              # looks without changing anything: allowed at any time in the loop
    planned: bool = True             # offered in the first split; otherwise only in the loop


def lazy(name):
    return lambda step: getattr(commands, name)(step)


def extra(name):
    def run(step):
        import extras
        return getattr(extras, name)(step)
    return run


FILE = ("query", "source", "all")
TOOLS = {
    "run_project": Tool(lazy("run_project"), "start a project (simulator, server). target=project", ("target",)),
    "stop_project": Tool(lazy("stop_project"), "stop its server. target=project, or \"tout\" for everything", ("target",)),
    "restart_project": Tool(lazy("restart_project"), "restart it. target=project", ("target",)),
    "git_pull": Tool(lazy("git_pull"), "pull a project's commits (git pull). target=project", ("target",)),
    "git_push": Tool(lazy("git_push"), "commit and push a project (send to GitHub). target=project", ("target",), addressed=True),
    "open_project": Tool(lazy("open_project"), "open a project. target=project ; value=dossier (folder), antigravity, claude, terminal or github", ("target",), ("value",)),
    "start_session": Tool(lazy("start_session"), "open the apps configured for starting the day"),
    "open_folder": Tool(lazy("open_folder"), "open a folder (Downloads, Documents, Pictures…). target=its name", ("target",)),
    "open_app": Tool(lazy("open_app"), "open an application. target=its name", ("target",)),
    "open_file": Tool(lazy("open_file"), "open a file. query=words of the name (empty for \"le dernier\" / \"the latest\") ; value=type (pdf, image, video, audio, document, empty) ; source=folder", ("value",), FILE),
    "move": Tool(lazy("move"), "move files. query, value=type, source=from, dest=to ; all=true if there are several", ("value", "dest"), FILE),
    "rename": Tool(lazy("rename"), "rename a file. query, source ; dest=new name", ("query", "dest"), ("source",)),
    "trash": Tool(lazy("trash"), "move to the trash. query, value=type, source ; all", ("value",), FILE, addressed=True, confirm=lazy("trash_question")),
    "undo": Tool(lazy("undo"), "undo the last move or rename"),
    "volume": Tool(lazy("volume"), "value=up, down, mute, unmute or 0 to 100", ("value",)),
    "brightness": Tool(lazy("brightness"), "value=up or down", ("value",)),
    "media": Tool(lazy("media"), "value=play, pause, next or previous", ("value",)),
    "wifi": Tool(lazy("wifi"), "value=on or off", ("value",)),
    "bluetooth": Tool(lazy("bluetooth"), "value=on or off", ("value",)),
    "lock": Tool(lazy("lock"), "lock the screen", addressed=True),
    "screenshot": Tool(lazy("screenshot"), "take a screenshot"),
    "info": Tool(None, "question about the PC or the projects. value=heure (time), batterie (battery), disque (disk), agents, projets (projects), builds, apps or quota", ("value",), reads=True),
    "remind": Tool(extra("remind"), "timer or reminder. value=duration in seconds, or time HH:MM (\"+1 HH:MM\" for tomorrow) ; query=what to remind", ("value",), ("query",)),
    "reminders": Tool(extra("reminders"), "list the reminders, or value=cancel to cancel them", may=("value",)),
    "calculate": Tool(extra("calculate"), "calculation. value=the expression with + - * /", ("value",)),
    "search": Tool(extra("search"), "search the internet. query=the words", ("query",), addressed=True),
    "open_site": Tool(extra("open_site"), "open a website. target=gmail, youtube, github, agenda (calendar), drive, google, app store connect or linkedin", ("target",)),
    "take_note": Tool(extra("take_note"), "write down a note or something learned. query=the note text", ("query",), addressed=True),
    "repo_state": Tool(extra("repo_state"), "git state of a project (modified, to push, to pull). target=project. Not to know whether its server is running", ("target",), reads=True),
    "project_status": Tool(lazy("project_status"), "tell whether a project's server is running. target=project", ("target",), reads=True, planned=False),
    "find_files": Tool(lazy("find_files"), "search for files. query=words of the name ; value=type ; source=folder, empty for all", ("query",), ("value", "source"), reads=True, planned=False),
    "close_app": Tool(extra("close_app"), "close an application's windows. target=its name", ("target",), addressed=True),
    "help": Tool(extra("help_"), "say what Apollo can do", reads=True),
    "answer": Tool(None, "answer a question about what Apollo did, the projects or the PC", reads=True),
    "agent": Tool(None, "anything else that is a real task (code, write, research, analyze). target=project if it is named", may=("target",), addressed=True),
    "unknown": Tool(None, "sentence with no request, or impossible to understand", addressed=True),
}

def shape(name, tool):
    fields = {f: {"type": "boolean" if f == "all" else "string"} for f in (*tool.needs, *tool.may)}
    return {"type": "object", "properties": {"action": {"type": "string", "enum": [name]}, **fields},
            "required": ["action", *tool.needs, *(f for f in ("query",) if f in tool.may and name in NAMED)], "additionalProperties": False}


NAMED = ("open_file", "move", "trash")  # "la facture", "the quote": the word that designates the file
LOOK = ("project_status", "repo_state", "info", "find_files")


def choices(allowed, projects, retry=False):
    """One turn of the loop: look, do a planned step as it is, or finish."""
    def fixed(step):
        """The planned step, fields frozen; after a missing file, the folder and name may be corrected."""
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
    """The response shape imposed on the model: one to five steps, each with its tool's fields."""
    steps = {"type": "array", "minItems": 1, "maxItems": 5, "items": {"anyOf": [shape(n, t) for n, t in TOOLS.items() if t.planned]}}
    return {"type": "object", "properties": {"steps": steps}, "required": ["steps"]}


def guide():
    return "\n".join(f"- {name}: {tool.help}" for name, tool in TOOLS.items() if tool.planned)
