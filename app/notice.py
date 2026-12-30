"""La carte d'Apollo : elle reste tant qu'il écoute, et part dès qu'il faut redire « Apollo ».

Dessinée par l'extension GNOME (pastille sous la barre du haut). Sans l'extension à jour (elle ne se
recharge qu'à la réouverture de session), un avis GNOME la remplace : « urgent » pour qu'il reste.
"""
import shutil
import subprocess
import threading

from gi.repository import Gio, GLib

LISTENING = "● J'écoute · « merci » pour fermer"
_lock = threading.RLock()
_id = 0          # l'avis GNOME en cours
_listening = False
_card = ("", "", "ok")
_timer = 0       # fermeture prévue


def pill(title, detail, tone, seconds):
    """Vrai si l'extension a pris l'affichage."""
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
    # « urgent » : GNOME le laisse à l'écran jusqu'à ce qu'on le ferme.
    hints = {"urgency": GLib.Variant("y", 2 if stay else 1), "transient": GLib.Variant("b", not stay)}
    try:
        _id = bus_notify("Notify", "(susssasa{sv}i)",
                         ("Apollo", _id, "audio-input-microphone-symbolic", title, detail, [], hints, 0)).unpack()[0]
    except GLib.Error as exc:
        print("avis:", exc.message, flush=True)


def later(seconds):
    """Ferme la carte dans un moment, à la place de ce qui était prévu."""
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
    """Une réponse. Elle reste si on écoute encore, sinon quelques secondes."""
    global _card
    with _lock:
        _card = (text, detail, tone)
        draw(text, body(detail), tone, _listening)
        if not _listening:  # « … » attend la réponse du modèle, qui la remplacera
            later(90 if tone == "work" else 8 if len(text + detail) > 60 else 3.5)


def listening(seconds):
    """La conversation est ouverte pour ce temps-là (0 : jusqu'à ce qu'on la ferme)."""
    global _listening
    with _lock:
        _listening = True
        title, detail, tone = _card if _card[0] else ("J'écoute", "", "listen")
        draw(title, body(detail), tone, True)
        later(seconds)


def quiet():
    """Fin de conversation demandée : la réponse s'affiche un instant puis part."""
    global _listening
    with _lock:
        _listening = False


def dictating():
    """On parle : la carte reste, sans la mention « merci »."""
    global _listening, _card
    with _lock:
        _listening, _card = False, ("À toi", "pause ou « terminé » · « annule »", "listen")
        later(0)
        draw(*_card, True)


def live(detail):
    """Ce qu'Apollo entend, au fil de la phrase. Sans la pastille rien ne bouge : un avis clignoterait."""
    with _lock:
        pill("À toi", detail, "listen", 0.0)


def ending():
    """La dictée est finie : la carte part, sauf si une réponse arrive aussitôt."""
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


_clicks = {}      # avis cliquable → quoi faire
_clickable = False


def clickable(title, detail, act):
    """Un avis court : un clic dessus appelle act()."""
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
                           ["default", "Ouvrir"], {"transient": GLib.Variant("b", True)}, 0)).unpack()[0]
        _clicks[shown] = act
    except GLib.Error as exc:
        print("avis:", exc.message, flush=True)


def alarm(text):
    """Minuteur ou rappel : reste à l'écran jusqu'à ce qu'on le ferme, avec un son."""
    try:
        bus_notify("Notify", "(susssasa{sv}i)", ("Apollo", 0, "alarm-symbolic", f"⏰ {text}", "", [],
                                               {"urgency": GLib.Variant("y", 2)}, 0))
    except GLib.Error as exc:
        print("avis:", exc.message, flush=True)
    if shutil.which("canberra-gtk-play"):
        subprocess.Popen(["canberra-gtk-play", "-i", "alarm-clock-elapsed"], stderr=subprocess.DEVNULL)
