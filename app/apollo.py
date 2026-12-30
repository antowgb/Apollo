#!/usr/bin/env python3
"""Apollo : une page web posée à la place du fond d'écran, avec le PC derrière.

La fenêtre ne se ferme jamais : « recharger » ne recharge que la page, et le fond GNOME
reçoit la même image. L'interface n'envoie que des identifiants ; rien ne passe par un shell.
"""
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gi.repository import Gio, GLib  # noqa: E402


def extension_ready():
    """Seule l'extension à jour sait placer une fenêtre Wayland au fond."""
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        reply = bus.call_sync("org.gnome.Shell", "/org/apollo/Windows", "org.apollo.Windows", "Version",
                              None, None, Gio.DBusCallFlags.NONE, 1000, None)
        return reply.unpack()[0] >= 2
    except GLib.Error:
        return False


if __name__ == "__main__":
    host = os.environ.get("APOLLO_HOST")
    if not host and os.environ.get("WAYLAND_DISPLAY"):
        # À l'ouverture de session, l'extension peut répondre après le démarrage d'Apollo.
        for _ in range(40):
            if extension_ready():
                host = "wayland"
                break
            time.sleep(0.5)
    if host == "wayland":
        import host_wayland as module
    else:
        import host_x11 as module
    module.main()
