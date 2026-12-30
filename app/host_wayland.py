"""Hôte principal : GTK4 et WebKit 6, en natif sous Wayland (la carte graphique compose tout).
L'extension GNOME d'Apollo pose la fenêtre à la place du fond d'écran."""
import os

os.environ["GDK_BACKEND"] = "wayland"
os.environ.setdefault("GSK_RENDERER", "gl")  # moins de mémoire que Vulkan

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("WebKit", "6.0")
from gi.repository import Gdk, GLib, Gtk, WebKit  # noqa: E402

import collect  # noqa: E402
from core import Core, UI, serve  # noqa: E402

BLACK = "rgba(3,3,5,1)"


def color():
    value = Gdk.RGBA()
    value.parse(BLACK)
    return value


class Apollo(Core):
    def __init__(self):
        super().__init__()
        # C'est ce nom que l'extension reconnaît ; l'auto-test en prend un autre pour ne pas prendre sa place.
        GLib.set_prgname("dev.weissgerber.Apollo" + ("Test" if os.environ.get("APOLLO_SELFTEST") else ""))
        Gtk.init()
        self.window = Gtk.Window(title="Apollo", decorated=False)
        self.window.connect("close-request", lambda *_: True)  # un fond d'écran ne se ferme pas

        # Une seule page, locale : pas de cache de navigation à garder en mémoire.
        context = WebKit.WebContext()
        context.set_cache_model(WebKit.CacheModel.DOCUMENT_VIEWER)
        manager = WebKit.UserContentManager()
        manager.register_script_message_handler("apollo", None)
        manager.connect("script-message-received::apollo", lambda _m, value: self.message(value.to_string()))
        self.view = WebKit.WebView(web_context=context, user_content_manager=manager)
        settings = self.view.get_settings()
        settings.set_enable_webgl(True)
        settings.set_hardware_acceleration_policy(WebKit.HardwareAccelerationPolicy.ALWAYS)
        settings.set_enable_write_console_messages_to_stdout(True)
        settings.set_allow_file_access_from_file_urls(True)
        for name in ("enable-page-cache", "enable-html5-local-storage", "enable-html5-database",
                     "enable-webaudio", "enable-media", "enable-webrtc", "enable-media-stream"):
            if settings.find_property(name):
                settings.set_property(name, False)
        self.view.set_background_color(color())
        self.view.connect("context-menu", lambda *_: True)
        self.view.connect("load-changed", self.on_load)
        self.view.connect("web-process-terminated", lambda *_: GLib.timeout_add(500, self.reload))
        self.view.connect("decide-policy", self.on_policy)
        self.window.set_child(self.view)

        monitor = Gdk.Display.get_default().get_monitors().get_item(0)
        area = monitor.get_geometry()
        self.window.set_default_size(area.width, area.height)
        self.view.load_uri(UI.as_uri())
        self.window.present()

    def reload(self):
        self.ready = False
        self.view.reload_bypass_cache()
        return False

    def on_load(self, _view, event):
        if event == WebKit.LoadEvent.FINISHED:
            self.page_loaded()

    def on_policy(self, _view, decision, kind):
        if kind == WebKit.PolicyDecisionType.NAVIGATION_ACTION:
            if not decision.get_navigation_action().get_request().get_uri().startswith("file://"):
                decision.ignore()
                return True
        return False

    def redraw(self):
        self.view.queue_draw()

    def snapshot(self, path, done):
        def finish(view, result):
            view.get_snapshot_finish(result).save_to_png(path)
            done()

        self.view.get_snapshot(WebKit.SnapshotRegion.VISIBLE, WebKit.SnapshotOptions.NONE, None, finish)

    def _summon(self, on):
        try:
            collect.bus_call("org.gnome.Shell", "/org/apollo/Windows", "org.apollo.Windows", "Summon",
                             GLib.Variant("(b)", (on,)))
        except GLib.Error as exc:
            print("lanceur:", exc.message, flush=True)

    def summon(self):
        self._summon(True)
        self.js("window.apollo && apollo.summon()")
        return True

    def dismiss(self):
        self._summon(False)
        return False


def main():
    app = Apollo()
    loop = GLib.MainLoop()
    serve(app, loop.quit)
    loop.run()
