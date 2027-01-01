"""Apollo's card: it stays while Apollo listens, and leaves once you have to say "Apollo" again.

Drawn by the GNOME extension (a pill under the top bar). Without the up-to-date extension (it only
reloads at the next login), a GNOME notification replaces it: "urgent" so that it stays.
"""
import shutil
import subprocess
import threading

from gi.repository import Gio, GLib

LISTENING = "● Listening · say “done” or “thanks” to close"
_lock = threading.RLock()
_id = 0          # the current GNOME notification
_listening = False
_card = ("", "", "ok")
_timer = 0       # scheduled closing


def pill(title, detail, tone, seconds):
    """True if the extension took over the display."""
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        bus.call_sync("org.gnome.Shell", "/org/apollo/Windows", "org.apollo.Windows", "Hud",
                      GLib.Variant("(sssd)", (title, detail, tone, seconds)), None, Gio.DBusCallFlags.NONE, 500, None)
        return True
    except GLib.Error:
        return False


def bus_notify(method, signature, values):
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    return bus.call_sync("org.freedesktop.Notifications", "/org/freedesktop/Notifications",
                         "org.freedesktop.Notifications", method, GLib.Variant(signature, values), None,
                         Gio.DBusCallFlags.NONE, 1000, None)


def draw(title, detail, tone, stay):
    global _id
    if pill(title, detail, tone, 0.0):
        return
    # "urgent": GNOME leaves it on screen until it is closed.
    hints = {"urgency": GLib.Variant("y", 2 if stay else 1), "transient": GLib.Variant("b", not stay)}
    try:
        _id = bus_notify("Notify", "(susssasa{sv}i)",
                         ("Apollo", _id, "audio-input-microphone-symbolic", title, detail, [], hints, 0)).unpack()[0]
    except GLib.Error as exc:
        print("notice:", exc.message, flush=True)


def later(seconds):
    """Closes the card in a while, replacing what was scheduled."""
    global _timer
    if _timer:
        GLib.source_remove(_timer)
    _timer = GLib.timeout_add(int(seconds * 1000), expire) if seconds else 0


def expire():
    global _timer
    with _lock:
        _timer = 0
        close()
    return False


def close():
    global _id, _listening
    _listening = False
    if not pill("", "", "ok", 0.0) and _id:
        try:
            bus_notify("CloseNotification", "(u)", (_id,))
        except GLib.Error:
            pass
    _id = 0


def body(detail):
    return f"{detail}\n{LISTENING}" if _listening and detail else LISTENING if _listening else detail


def say(text, detail="", tone="ok"):
    """An answer. It stays while still listening, otherwise for a few seconds."""
    global _card
    with _lock:
        _card = (text, detail, tone)
        draw(text, body(detail), tone, _listening)
        if not _listening:  # "…" waits for the model's answer, which will replace it
            later(90 if tone == "work" else 8 if len(text + detail) > 60 else 3.5)


def listening(seconds):
    """The conversation is open for that long (0: until it is closed)."""
    global _listening
    with _lock:
        _listening = True
        title, detail, tone = _card if _card[0] else ("Listening", "", "listen")
        draw(title, body(detail), tone, True)
        later(seconds)


def quiet():
    """End of conversation requested: the answer shows briefly then leaves."""
    global _listening
    with _lock:
        _listening = False


def dictating():
    """You are speaking: the card stays, without the "thanks" mention."""
    global _listening, _card
    with _lock:
        _listening, _card = False, ("Your turn", "pause or “done” · “cancel”", "listen")
        later(0)
        draw(*_card, True)


def live(detail):
    """What Apollo hears, as the sentence goes. Without the pill nothing moves: a notification would flicker."""
    with _lock:
        pill("Your turn", detail, "listen", 0.0)


def ending():
    """Dictation is over: the card leaves, unless an answer arrives right away."""
    global _listening, _card
    with _lock:
        _listening, _card = False, ("", "", "ok")
        later(1.5)


def hide():
    global _card
    with _lock:
        _card = ("", "", "ok")
        later(0)
        close()


_clicks = {}      # clickable notification → what to do
_clickable = False


def clickable(title, detail, act):
    """A short notification: clicking it calls act()."""
    global _clickable
    try:
        if not _clickable:
            def invoked(*args):
                wanted = _clicks.pop(args[5].unpack()[0], None)
                if wanted:
                    threading.Thread(target=wanted, daemon=True).start()

            Gio.bus_get_sync(Gio.BusType.SESSION, None).signal_subscribe(
                None, "org.freedesktop.Notifications", "ActionInvoked", None, None, Gio.DBusSignalFlags.NONE, invoked)
            _clickable = True
        shown = bus_notify("Notify", "(susssasa{sv}i)", ("Apollo", 0, "dialog-information-symbolic", title, detail,
                           ["default", "Open"], {"transient": GLib.Variant("b", True)}, 0)).unpack()[0]
        _clicks[shown] = act
    except GLib.Error as exc:
        print("notice:", exc.message, flush=True)


def alarm(text):
    """Timer or reminder: stays on screen until closed, with a sound."""
    try:
        bus_notify("Notify", "(susssasa{sv}i)", ("Apollo", 0, "alarm-symbolic", f"⏰ {text}", "", [],
                                               {"urgency": GLib.Variant("y", 2)}, 0))
    except GLib.Error as exc:
        print("notice:", exc.message, flush=True)
    if shutil.which("canberra-gtk-play"):
        subprocess.Popen(["canberra-gtk-play", "-i", "alarm-clock-elapsed"], stderr=subprocess.DEVNULL)
