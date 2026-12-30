"""Ce qui ne dépend pas de la version de GTK : données vers la page, actions depuis la page."""
import faulthandler
import json
import os
import queue
import signal
import socket
import threading
import time
from pathlib import Path

from gi.repository import Gio, GLib

import actions
import agent
import agents
import answers
import commands
import ear
import extras
import reflex
import memory
import notice
import collect
import config
import dock
import voice
import voice_intent
import wake

UI = Path(__file__).resolve().parent / "ui" / "index.html"


class Core:
    """L'hôte fournit self.view, reload(), summon(), dismiss() et redraw()."""

    def __init__(self):
        self.ready = False
        self.data = {}
        self.recent = {}
        self.agents = None
        self.orders = queue.Queue()  # les ordres se font un par un, sans rendre Apollo sourd
        threading.Thread(target=self.work, daemon=True).start()
        extras.restore()
        engine = ear.Engine(keep=lambda: wake.SWITCH.exists())
        mic = ear.Mic()
        self.agent = agent.Agent(lambda step: commands.run(step, self.data), self.delegate,
                                 self.notify,
                                 reply=lambda said: answers.reply(said, self.data))
        self.voice = voice.Voice(self.voice_state, self.command, lambda: GLib.idle_add(self.front), engine,
                                 mic, self.agent.memory)
        self.wake = wake.Wake(lambda value: GLib.idle_add(self.push, "wake", value), lambda: self.voice.active,
                              lambda frames, levels: self.voice.toggle((frames, levels)), self.command, engine,
                              mic, self.agent.memory)

    def dictate(self):
        """Raccourci ou « Apollo » : on écoute sans passer devant ; un avis le dit."""
        self.voice.toggle()
        return False

    def front(self):
        self.summon()
        return False

    def suggestions(self, text):
        """Les résultats de la barre, avec Apollo en tête quand la phrase est un ordre ou une question."""
        items, said = actions.search(text), text.strip()
        if not said:
            return items
        understood = reflex.plan(said, agents.projects(), memory.Memory())
        entry = {"kind": "APOLLO", "label": f"Demander « {said} »", "act": "ask", "arg": said}
        local_ = [i for i in items if i["kind"] != "WEB"]
        if understood or (" " in said and not local_):
            return [entry, *items]
        return [*items, entry] if " " in said else items

    def voice_state(self, value):
        """L'état de la dictée va à la page, et en avis pour quand elle est cachée."""
        state = value.get("state")
        if state != getattr(self, "said", None):
            self.said = state
            if state == "listening":
                notice.dictating()
            elif state == "cancelled":
                notice.ending()
                notice.say("Annulé")
            elif state == "error":
                notice.ending()
                notice.say("Raté", value.get("error", ""), tone="error")
            elif state == "off":
                notice.ending()
            elif state == "ready":
                notice.hide()
        elif state == "listening" and value.get("partial") != getattr(self, "partial", None):
            self.partial = value.get("partial")
            if self.partial:
                notice.live(self.partial)
        GLib.idle_add(self.push, "voice", value)

    def work(self):
        while True:
            self.execute(*self.orders.get())

    def command(self, said, names, steps=None, following=False, closing=False):
        """Une phrase qui n'est pas pour le panneau : l'agent agit, sans passer devant."""
        text = reflex.flat(said)
        if reflex.CLOSE.fullmatch(text) and not self.agent.memory.pending():
            self.wake.close()
            return
        if reflex.OPEN.fullmatch(text) and self.wake.enabled():
            self.wake.heard(said, names)
            return
        self.orders.put((said, names, steps, following, closing))

    def execute(self, said, names, steps, following, closing):
        if closing:
            notice.quiet()
        done = self.agent.handle(said, names, steps, following)
        if closing:
            self.wake.rest()
        elif closing is not None:  # None : demande écrite, elle n'ouvre pas le micro
            self.wake.follow()
        if done:
            GLib.idle_add(self.push, "toast", {"ok": done[0], "text": done[1], "at": time.time()})

    def notify(self, text, detail, tone):
        if len(text) > 45:  # une réponse : en titre, l'avis la couperait
            text, detail = "Apollo", text
        notice.say(text, detail, tone=tone)

    def delegate(self, said, names):
        """Trop pour moi : Antigravity, en arrière-plan, avec tes mots. Désactivé tant qu'on ne l'a pas choisi."""
        if not config.load().get("delegate", {}).get("antigravity"):
            return False, "Trop gros pour moi : aucun agent de code n'est branché (delegate dans les réglages)"
        found = voice_intent.parse(said, names)
        ok, text = agents.launch(found["project"], "", said, quiet=True)
        return ok, f"→ Antigravity · {found['project'] or 'sans projet'}" if ok else text

    def on_windows_changed(self, *_):
        """Changement de bureau ou de fenêtre : on remet tout à jour tout de suite."""
        def update():
            GLib.idle_add(self.push, "windows", collect.windows())

        threading.Thread(target=update, daemon=True).start()
        self.js("window.Space && Space.wake()")
        self.redraw()

    def page_loaded(self):
        self.ready = True
        self.data["name"] = config.load().get("name", "")
        for key, value in self.data.items():
            self.push(key, value)

    def js(self, code):
        self.view.evaluate_javascript(code, -1, None, None, None, None, None)

    def push(self, key, value):
        self.data[key] = value
        if key == "state" and value:
            self.finished(value.get("agents", []))
        if key == "windows":
            collect.set_away(bool(value and value.get("covered")))
        if self.ready:
            self.js(f"window.apollo && apollo.update({json.dumps(key)}, {json.dumps(value)})")
        return False

    def finished(self, agents):
        """Un avis court quand un agent passe de « en cours » à « à toi » ; un clic y mène."""
        now = {(a["app"], a.get("title") or a["project"]): a for a in agents}
        for key, a in now.items():
            if a["state"] == "wait" and self.agents and self.agents.get(key) == "run":
                notice.clickable(f"{a['app'].title()} a terminé", key[1], lambda a=a: self.open_agent(a))
        self.agents = {key: a["state"] for key, a in now.items()}

    def open_agent(self, a):
        if a["app"] == "CLAUDE":
            actions.claude_open(a.get("id", ""))
        elif a["app"] == "ANTIGRAVITY":
            actions.launch_app(agents.APP)
        else:  # Codex tourne dans un terminal : celui qui porte le nom du projet
            actions.focus(lambda w: a["project"].lower() in w["title"].lower())

    def message(self, text):
        try:
            message = json.loads(text)
        except ValueError:
            return
        threading.Thread(target=self.run_action, args=(message,), daemon=True).start()

    def run_action(self, message):
        name, arg = message.get("act", ""), message.get("arg", "")
        if name == "dock" and dock.target(arg):
            name, arg = dock.target(arg)
        if name == "dismiss":
            GLib.idle_add(self.dismiss)
            return
        if name == "reload":
            GLib.idle_add(self.reload)
            return
        if name == "wake.toggle":
            self.wake.toggle()
            return
        if name == "voice.toggle":
            self.voice.toggle()
            return
        if name == "voice.cancel":
            self.voice.cancel()
            return
        if name == "voice.hold":
            self.voice.hold()
            return
        if name == "voice.history":
            asked = json.loads(arg)
            path = agents.projects().get(asked["project"]) if asked["project"] else None
            items = agents.history(path, asked.get("about", ""))
            GLib.idle_add(self.push, "history", {**asked, "items": items})
            return
        if name == "search":
            GLib.idle_add(self.push, "results", {"q": arg, "items": self.suggestions(arg)})
            return
        if name == "ask":  # une phrase écrite : le même chemin qu'une phrase dite, sans ouvrir l'écoute
            self.orders.put((arg, agents.projects(), None, False, None))
            return
        # Un double clic ne doit rien ouvrir deux fois.
        if name not in ("window", "dock.edit"):
            now, key = time.monotonic(), (name, arg)
            if now - self.recent.get(key, -10) < 3:
                return
            self.recent[key] = now
        if name == "voice.send":
            asked = json.loads(arg)
            try:
                ok, text = agents.launch(asked["project"], asked["session"], asked["prompt"])
            except Exception as exc:
                ok, text = False, str(exc)
            GLib.idle_add(self.push, "sent", {"ok": ok, "at": time.time()})
        else:
            ok, text = actions.run(name, arg)
        if text:
            GLib.idle_add(self.push, "toast", {"ok": ok, "text": text, "at": time.time()})
        if name.startswith("dock."):
            GLib.idle_add(self.push, "dock", dock.state())
        if name == "kill":
            time.sleep(0.6)
            collect.refresh()


def notify(message):
    address = os.environ.get("NOTIFY_SOCKET")
    if address:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            s.sendto(message.encode(), "\0" + address[1:] if address.startswith("@") else address)


def heartbeat():
    """Tant que la boucle principale répond. Bloquée 4 s : la pile part dans le journal ;
    bloquée 20 s : systemd relance Apollo."""
    faulthandler.dump_traceback_later(4)
    notify("WATCHDOG=1")
    return True


def serve(app, loop_quit):
    """Lance la collecte, le chien de garde et les signaux."""
    collect.start(lambda key, value: GLib.idle_add(app.push, key, value))
    Gio.bus_get_sync(Gio.BusType.SESSION, None).signal_subscribe(
        None, "org.apollo.Windows", "Changed", "/org/apollo/Windows", None, Gio.DBusSignalFlags.NONE, app.on_windows_changed)
    heartbeat()
    GLib.timeout_add_seconds(1, heartbeat)
    GLib.unix_signal_add(GLib.PRIORITY_HIGH, signal.SIGHUP, lambda: (app.reload(), True)[1])
    GLib.unix_signal_add(GLib.PRIORITY_HIGH, signal.SIGUSR1, app.summon)

    GLib.unix_signal_add(GLib.PRIORITY_HIGH, signal.SIGUSR2, lambda: (app.dictate(), True)[1])
    # Arrêt immédiat : un arrêt « propre » pouvait rester coincé 90 s avec la fenêtre figée.
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, signal.SIG_DFL)
    if os.environ.get("APOLLO_SELFTEST"):
        import selftest

        GLib.timeout_add_seconds(6, selftest.run, app)
    else:
        app.wake.start()
