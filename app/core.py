"""What does not depend on the GTK version: data to the page, actions from the page."""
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
    """The host provides self.view, reload(), summon(), dismiss() and redraw()."""

    def __init__(self):
        self.ready = False
        self.data = {}
        self.recent = {}
        self.agents = None
        self.orders = queue.Queue()  # orders run one at a time, without making Apollo deaf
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
        """Shortcut or "Apollo": listen without coming to the front; a notice says so."""
        self.voice.toggle()
        return False

    def front(self):
        self.summon()
        return False

    def suggestions(self, text):
        """The search bar results, with Apollo first when the sentence is an order or a question."""
        items, said = actions.search(text), text.strip()
        if not said:
            return items
        understood = reflex.plan(said, agents.projects(), memory.Memory())
        entry = {"kind": "APOLLO", "label": f"Ask “{said}”", "act": "ask", "arg": said}
        local_ = [i for i in items if i["kind"] != "WEB"]
        if understood or (" " in said and not local_):
            return [entry, *items]
        return [*items, entry] if " " in said else items

    def voice_state(self, value):
        """The dictation state goes to the page, and to a notice for when the page is hidden."""
        state = value.get("state")
        if state != getattr(self, "said", None):
            self.said = state
            if state == "listening":
                notice.dictating()
            elif state == "cancelled":
                notice.ending()
                notice.say("Cancelled")
            elif state == "error":
                notice.ending()
                notice.say("Failed", value.get("error", ""), tone="error")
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
        """A sentence that is not for the panel: the agent acts, without coming to the front."""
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
        elif closing is not None:  # None: a typed request, it does not open the microphone
            self.wake.follow()
        if done:
            GLib.idle_add(self.push, "toast", {"ok": done[0], "text": done[1], "at": time.time()})

    def notify(self, text, detail, tone):
        if len(text) > 45:  # an answer: as a title, the notice would cut it off
            text, detail = "Apollo", text
        notice.say(text, detail, tone=tone)

    def delegate(self, said, names):
        """Too much for me: Antigravity, in the background, with your words. Disabled until chosen."""
        if not config.load().get("delegate", {}).get("antigravity"):
            return False, "Too big for me: no coding agent is connected (delegate in the settings)"
        found = voice_intent.parse(said, names)
        ok, text = agents.launch(found["project"], "", said, quiet=True)
        return ok, f"→ Antigravity · {found['project'] or 'no project'}" if ok else text

    def on_windows_changed(self, *_):
        """Workspace or window change: update everything right away."""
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
        """A short notice when an agent goes from "running" to "your turn"; a click takes you there."""
        now = {(a["app"], a.get("title") or a["project"]): a for a in agents}
        for key, a in now.items():
            if a["state"] == "wait" and self.agents and self.agents.get(key) == "run":
                notice.clickable(f"{a['app'].title()} finished", key[1], lambda a=a: self.open_agent(a))
        self.agents = {key: a["state"] for key, a in now.items()}

    def open_agent(self, a):
        if a["app"] == "CLAUDE":
            actions.claude_open(a.get("id", ""))
        elif a["app"] == "ANTIGRAVITY":
            actions.launch_app(agents.APP)
        else:  # Codex runs in a terminal: the one named after the project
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
        if name == "ask":  # a typed sentence: same path as a spoken one, without opening the microphone
            self.orders.put((arg, agents.projects(), None, False, None))
            return
        # A double click must not open anything twice.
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
    """As long as the main loop responds. Stuck for 4 s: the stack goes to the journal;
    stuck for 20 s: systemd restarts Apollo."""
    faulthandler.dump_traceback_later(4)
    notify("WATCHDOG=1")
    return True


def serve(app, loop_quit):
    """Starts collection, the watchdog and the signals."""
    collect.start(lambda key, value: GLib.idle_add(app.push, key, value))
    Gio.bus_get_sync(Gio.BusType.SESSION, None).signal_subscribe(
        None, "org.apollo.Windows", "Changed", "/org/apollo/Windows", None, Gio.DBusSignalFlags.NONE, app.on_windows_changed)
    heartbeat()
    GLib.timeout_add_seconds(1, heartbeat)
    GLib.unix_signal_add(GLib.PRIORITY_HIGH, signal.SIGHUP, lambda: (app.reload(), True)[1])
    GLib.unix_signal_add(GLib.PRIORITY_HIGH, signal.SIGUSR1, app.summon)

    GLib.unix_signal_add(GLib.PRIORITY_HIGH, signal.SIGUSR2, lambda: (app.dictate(), True)[1])
    # Immediate stop: a "clean" stop could stay stuck for 90 s with the window frozen.
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, signal.SIG_DFL)
    if os.environ.get("APOLLO_SELFTEST"):
        import selftest

        GLib.timeout_add_seconds(6, selftest.run, app)
    else:
        app.wake.start()
