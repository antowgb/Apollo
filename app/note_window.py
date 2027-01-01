"""The note window: just the note. Ctrl+Enter keeps it, Esc closes."""
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, Gtk  # noqa: E402


def build(app, done):
    window = Gtk.ApplicationWindow(application=app, title="What did you learn?", default_width=520)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10,
                  margin_top=16, margin_bottom=16, margin_start=16, margin_end=16)
    idea = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False,
                        top_margin=8, bottom_margin=8, left_margin=8, right_margin=8)
    scroll = Gtk.ScrolledWindow(child=idea, min_content_height=140, vexpand=True, has_frame=True)
    keep = Gtk.Button(label="Keep  (Ctrl+Enter)", halign=Gtk.Align.END)
    keep.add_css_class("suggested-action")

    def text():
        buffer = idea.get_buffer()
        return buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), False)

    def finish(*_):
        if text().strip():
            done(text())
            window.close()

    def pressed(_controller, key, _code, state):
        if key == Gdk.KEY_Escape:
            window.close()
        elif key in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and state & Gdk.ModifierType.CONTROL_MASK:
            finish()
        else:
            return False
        return True

    keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
    keys.connect("key-pressed", pressed)
    window.add_controller(keys)
    keep.connect("clicked", finish)
    for widget in (scroll, keep):
        box.append(widget)
    window.set_child(box)
    idea.grab_focus()
    return window


def ask():
    """Opens the window and returns the note; "" if it is closed without keeping."""
    result = [""]
    # NON_UNIQUE: each key press opens its own window, even if the previous note is still being filed.
    app = Gtk.Application(application_id="dev.weissgerber.apollo.note", flags=Gio.ApplicationFlags.NON_UNIQUE)
    app.connect("activate", lambda a: build(a, lambda text: result.__setitem__(0, text)).present())
    app.run([])
    return result[0]
