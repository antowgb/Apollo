#!/usr/bin/env python3
"""Apollo: a web page placed where the wallpaper is, with the PC behind it.

The window never closes: "reload" only reloads the page, and the GNOME background
receives the same picture. The interface only sends identifiers; nothing goes through a shell.
"""
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gi.repository import Gio, GLib  # noqa: E402


def extension_ready():
    """Only the up-to-date extension can put a Wayland window at the bottom."""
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
        # At login, the extension may answer after Apollo has started.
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
