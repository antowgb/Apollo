#!/usr/bin/env python3
"""La fenêtre d'envoi : le projet, le message du commit, « Envoyer ».

ship.py <dépôt> <branche>. Sortie 0 avec le message sur la sortie standard : on envoie ; 2 : annulé.
Le message est d'abord tiré des noms de fichiers, puis le modèle local le remplace s'il répond à temps.
"""
import subprocess
import sys
import threading
from pathlib import Path

import brain

PROMPT = """Tu écris le message d'un commit Git : une seule ligne en français, 70 caractères au plus, qui dit ce qui
change pour l'utilisateur du projet. Pas de guillemets, pas de point final, rien d'autre que le message."""


def git(path, *args):
    return subprocess.run(["git", "-C", path, "-c", "core.quotePath=false", *args], capture_output=True, text=True,
                          errors="replace", timeout=30).stdout


def changes(path):
    """Les fichiers qui seront commités."""
    return [line[3:].split(" -> ")[-1].strip('"') for line in git(path, "status", "--porcelain", "-uall").splitlines()]


def fallback(files):
    """Sans modèle : les deux premiers noms, et le compte des autres."""
    names = list(dict.fromkeys(Path(f).name for f in files))
    rest = len(files) - len(names[:2])
    more = f" et {rest} autre{'s' if rest > 1 else ''}" if rest else ""
    return f"Mise à jour : {', '.join(names[:2])}{more}"


def clean(answer):
    """La première ligne, sans les ornements qu'un modèle ajoute parfois."""
    line = next((x for x in answer.strip().splitlines() if x.strip()), "")
    return line.strip(" \"'«»`*.")[:100]


def written(path, files):
    """Le message proposé par le modèle local, ou « » : rien ne sort du PC."""
    facts = "Fichiers :\n" + "\n".join(files[:60]) + "\n\nDifférences :\n" + git(path, "diff", "HEAD")[:6000]
    body = {"model": brain.MODEL, "stream": False, "think": False, "keep_alive": "1m",
            "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 60},
            "messages": [{"role": "system", "content": PROMPT}, {"role": "user", "content": facts}]}
    try:
        return clean(brain.ask(body, 40)["message"]["content"])
    except (OSError, ValueError, KeyError):
        return ""


# Les couleurs et les formes du panneau de dictée d'Apollo (app/ui/style.css).
CSS = """
window { background-color: #100c0a; color: #F5F4F0; border: 1px solid rgba(255,138,42,.4); border-radius: 14px;
         background-image: linear-gradient(90deg, transparent, #FF8A2A, transparent); background-repeat: no-repeat;
         background-size: 40% 2px; background-position: top center; font-family: "Apollo Sans", sans-serif; }
.title { font-family: "Apollo Display", sans-serif; font-size: 13px; letter-spacing: 4px; text-transform: uppercase; color: #FF8A2A; }
.sub { color: #B6B4BE; font-size: 13px; }
entry { background: #0a0807; color: #F5F4F0; border: 1px solid rgba(255,138,42,.26); border-radius: 12px;
        padding: 10px 13px; box-shadow: none; outline: none; caret-color: #FF8A2A; }
entry:focus-within { border-color: #FF8A2A; }
entry selection { background: rgba(255,138,42,.35); }
button { background: none; border: 1px solid rgba(255,255,255,.24); border-radius: 99px; color: #B6B4BE; padding: 6px 20px;
         box-shadow: none; outline: none; font-family: "Apollo Mono", monospace; font-size: 11px; letter-spacing: 1.5px; text-transform: uppercase; }
button:hover, button:focus-visible { color: #F5F4F0; border-color: #FF9A45; }
button.send { border-color: #FF8A2A; color: #FF8A2A; }
button.send:hover, button.send:focus-visible { background: #FF8A2A; color: #030305; }
"""


def window(path, branch, done, snapshot=None):
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    from gi.repository import Gdk, GLib, Gtk

    GLib.set_prgname("dev.weissgerber.ApolloShip")
    Gtk.init()
    loop = GLib.MainLoop()
    files = changes(path)
    style = Gtk.CssProvider()
    style.load_from_string(CSS)
    Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), style, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    win = Gtk.Window(title="Envoyer sur GitHub", resizable=False, default_width=500, decorated=False)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12,
                  margin_top=20, margin_bottom=18, margin_start=22, margin_end=22)
    title = Gtk.Label(label=Path(path).name, xalign=0, css_classes=["title"])
    count = f"{len(files)} fichier{'s' if len(files) > 1 else ''}" if files else "commits déjà prêts"
    sub = Gtk.Label(label=f"{count} → {branch}", xalign=0, css_classes=["sub"])
    entry = Gtk.Entry(text=fallback(files) if files else "", visible=bool(files), activates_default=True)
    writing = Gtk.Label(label="Rédaction du message…", xalign=0, hexpand=True, css_classes=["sub"], visible=bool(files))
    buttons = Gtk.Box(spacing=8)
    cancel = Gtk.Button(label="Annuler")
    send = Gtk.Button(label="Envoyer", css_classes=["send"])
    for widget in (writing, cancel, send):
        buttons.append(widget)
    for widget in (title, sub, entry, buttons):
        box.append(widget)
    win.set_child(box)
    win.set_default_widget(send)

    def finish(message):
        done.append(message)
        loop.quit()

    cancel.connect("clicked", lambda _: finish(None))
    send.connect("clicked", lambda _: finish(entry.get_text().strip() or fallback(files)))
    win.connect("close-request", lambda _: finish(None))
    keys = Gtk.EventControllerKey()
    keys.connect("key-pressed", lambda _c, key, *_: key == Gdk.KEY_Escape and (finish(None) or True))
    win.add_controller(keys)

    def propose():
        first = entry.get_text()
        message = written(path, files)
        # Seulement si rien n'a été retouché entre-temps.
        def arrived():
            writing.set_opacity(0)  # la place reste : la fenêtre ne bouge pas
            if message and entry.get_text() == first:
                entry.set_text(message)
            return False

        GLib.idle_add(arrived)

    if files:
        threading.Thread(target=propose, daemon=True).start()
    win.present()
    send.grab_focus()
    entry.select_region(0, 0)  # pas de texte surligné à l'ouverture
    if snapshot:
        GLib.timeout_add(snapshot[1], lambda: (shoot(Gtk, win, snapshot[0]), loop.quit()) and False)
    loop.run()


def shoot(Gtk, win, target):
    """La fenêtre en image, pour vérifier son apparence."""
    paintable, frame = Gtk.WidgetPaintable.new(win), Gtk.Snapshot()
    paintable.snapshot(frame, win.get_width(), win.get_height())
    win.get_native().get_renderer().render_texture(frame.to_node(), None).save_to_png(target)


def main(path, branch):
    done = []
    window(path, branch, done)
    if not done or done[0] is None:
        return 2
    print(done[0])
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
