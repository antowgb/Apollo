#!/usr/bin/env python3
"""Hôte de secours (GTK3 sous XWayland), tant que l'extension GNOME à jour n'est pas chargée.

La fenêtre ne se ferme jamais : « recharger » ne recharge que la page, et le fond GNOME
reçoit la même image. L'interface n'envoie que des identifiants ; rien ne passe par un shell.
"""
import os
import sys
from pathlib import Path

os.environ.setdefault("GDK_BACKEND", "x11")  # sous Wayland, seul XWayland sait se placer au fond

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gdk, GLib, Gtk, WebKit2  # noqa: E402

sys.path.insert(0, str(Path(__file__).parent))
from core import Core, UI, serve  # noqa: E402



class Apollo(Core):
    def __init__(self):
        super().__init__()
        self.window = Gtk.Window(title="Apollo")
        self.window.set_type_hint(Gdk.WindowTypeHint.DESKTOP)
        self.window.set_decorated(False)
        self.window.set_skip_taskbar_hint(True)
        self.window.set_skip_pager_hint(True)
        self.window.set_keep_below(True)
        self.window.stick()
        self.window.connect("delete-event", lambda *_: True)  # Alt+F4 ne ferme pas un fond d'écran
        self.window.override_background_color(Gtk.StateFlags.NORMAL, Gdk.RGBA(0.01, 0.01, 0.02, 1))

        manager = WebKit2.UserContentManager()
        manager.register_script_message_handler("apollo")
        manager.connect("script-message-received::apollo", lambda _m, r: self.message(r.get_js_value().to_string()))
        self.view = WebKit2.WebView.new_with_user_content_manager(manager)
        settings = self.view.get_settings()
        settings.set_enable_webgl(True)
        settings.set_hardware_acceleration_policy(WebKit2.HardwareAccelerationPolicy.ALWAYS)
        settings.set_enable_write_console_messages_to_stdout(True)
        settings.set_allow_file_access_from_file_urls(True)
        self.view.set_background_color(Gdk.RGBA(0.01, 0.01, 0.02, 1))
        self.view.connect("context-menu", lambda *_: True)
        self.view.connect("load-changed", self.on_load)
        self.view.connect("web-process-terminated", lambda *_: GLib.timeout_add(500, self.reload))
        self.view.connect("decide-policy", self.on_policy)
        self.window.add(self.view)

        screen = Gdk.Screen.get_default()
        screen.connect("size-changed", lambda *_: self.fit())
        screen.connect("monitors-changed", lambda *_: self.fit())
        self.fit()
        self.view.load_uri(UI.as_uri() + "?fps=12")
        self.window.show_all()

    def fit(self):
        display = Gdk.Display.get_default()
        monitor = display.get_primary_monitor() or display.get_monitor(0)
        area = monitor.get_geometry()
        self.window.move(area.x, area.y)
        self.window.resize(area.width, area.height)

    def reload(self):
        self.ready = False
        self.view.reload_bypass_cache()
        return False

    def summon(self):
        self.window.set_keep_below(False)
        self.window.set_type_hint(Gdk.WindowTypeHint.NORMAL)
        self.window.present_with_time(Gdk.CURRENT_TIME)
        self.js("window.apollo && apollo.summon()")
        return True

    def dismiss(self):
        self.window.set_type_hint(Gdk.WindowTypeHint.DESKTOP)
        self.window.set_keep_below(True)
        self.window.get_window() and self.window.get_window().lower()
        return False

    def redraw(self):
        self.view.queue_draw()

    def snapshot(self, path, done):
        def finish(view, result):
            view.get_snapshot_finish(result).write_to_png(path)
            done()

        self.view.get_snapshot(WebKit2.SnapshotRegion.VISIBLE, WebKit2.SnapshotOptions.NONE, None, finish)

    def on_load(self, _view, event):
        if event == WebKit2.LoadEvent.FINISHED:
            self.page_loaded()

    def on_policy(self, _view, decision, kind):
        # La page ne navigue jamais ailleurs : les liens passent par les actions.
        if kind == WebKit2.PolicyDecisionType.NAVIGATION_ACTION:
            uri = decision.get_navigation_action().get_request().get_uri()
            if not uri.startswith("file://"):
                decision.ignore()
                return True
        return False

def main():
    app = Apollo()
    serve(app, Gtk.main_quit)
    Gtk.main()
