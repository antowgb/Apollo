"""Applications installées, favorites et en cours d'exécution."""
import base64
import os
import shlex
import threading

from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

_icons = {}


def installed():
    return {a.get_id(): a for a in Gio.AppInfo.get_all() if a.should_show() and a.get_id()}


def _icon_path(gicon):
    """GTK n'est pas sûr hors de la boucle principale : la recherche y est renvoyée."""
    done, found = threading.Event(), [None]

    def look():
        if Gtk.get_major_version() == 4:
            theme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
            paintable = theme.lookup_by_gicon(gicon, 64, 1, Gtk.TextDirection.NONE, 0)
            file = paintable and paintable.get_file()
            found[0] = file and file.get_path()
        else:
            info = Gtk.IconTheme.get_default().lookup_by_gicon(gicon, 64, Gtk.IconLookupFlags.FORCE_SIZE)
            found[0] = info and info.get_filename()
        done.set()
        return False

    if threading.current_thread() is threading.main_thread():
        look()
    else:
        GLib.idle_add(look)
        done.wait(2)
    return found[0]


def icon(app):
    """Icône en data: URI, gardée en mémoire."""
    key = app.get_id()
    if key not in _icons:
        _icons[key] = ""
        gicon = app.get_icon()
        path = gicon and _icon_path(gicon)
        if path:
            try:
                with open(path, "rb") as f:
                    kind = "svg+xml" if path.endswith(".svg") else "png"
                    _icons[key] = f"data:image/{kind};base64," + base64.b64encode(f.read()).decode()
            except OSError:
                pass
    return _icons[key]


def card(app):
    return {"id": app.get_id(), "name": app.get_display_name(), "icon": icon(app)}


def _binary(app):
    """Nom du programme lancé par le fichier .desktop."""
    try:
        parts = shlex.split(app.get_commandline() or "")
    except ValueError:
        return ""
    while parts and (parts[0] == "env" or "=" in parts[0]):
        parts.pop(0)
    if not parts:
        return ""
    name = os.path.basename(parts[0])
    return "" if name in ("sh", "bash", "python3", "flatpak", "snap", "xdg-open", "gio", "gtk-launch") else name


def _running_names():
    names, scopes = set(), []
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            if os.stat(f"/proc/{pid}").st_uid != os.getuid():
                continue
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                argv = f.read().split(b"\0")
            if any(a.startswith(b"--type=") for a in argv):
                continue
            names.add(os.path.basename(argv[0].decode(errors="ignore")))
            with open(f"/proc/{pid}/cgroup") as f:
                scopes.append(f.read().replace("\\x2d", "-"))
        except OSError:
            continue
    return names, "\n".join(scopes)


def snapshot():
    apps = installed()
    favorites = Gio.Settings.new("org.gnome.shell").get_strv("favorite-apps")
    names, scopes = _running_names()
    running = []
    for app_id, app in apps.items():
        stem = app_id.removesuffix(".desktop")
        binary = _binary(app)
        if (binary and binary in names) or f"app-gnome-{stem}-" in scopes or f"app-{stem}-" in scopes:
            running.append(app_id)
    running.sort(key=lambda i: (i not in favorites, apps[i].get_display_name().lower()))
    return {"running": [card(apps[i]) for i in running[:10]],
            "favorites": [card(apps[i]) for i in favorites if i in apps]}
