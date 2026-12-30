import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import Gio from 'gi://Gio';
import St from 'gi://St';
import Pango from 'gi://Pango';
import GLib from 'gi://GLib';
import Clutter from 'gi://Clutter';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

const IFACE = `<node><interface name="org.apollo.Windows">
  <method name="List"><arg type="s" direction="out"/></method>
  <method name="Activate"><arg type="u" direction="in"/></method>
  <method name="Version"><arg type="u" direction="out"/></method>
  <method name="ExpectWindow"/>
  <method name="Close"><arg type="u" direction="in"/></method>
  <method name="Hud"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="d" direction="in"/></method>
  <method name="Summon"><arg type="b" direction="in"/></method>
  <signal name="Changed"/>
</interface></node>`;

// La fenêtre d'Apollo en natif Wayland (sous XWayland elle se place seule).
function isApollo(window) {
    return window.get_wm_class() === 'dev.weissgerber.Apollo';
}

function windows() {
    return global.display.get_tab_list(Meta.TabList.NORMAL_ALL, null)
        .filter(w => !w.skip_taskbar && w.get_title() !== 'Apollo' && !isApollo(w));
}

export default class ApolloWindows extends Extension {
    enable() {
        this._alignment = Main.messageTray.bannerAlignment;
        Main.messageTray.bannerAlignment = Clutter.ActorAlign.END;
        this._dbus = Gio.DBusExportedObject.wrapJSObject(IFACE, this);
        this._dbus.export(Gio.DBus.session, '/org/apollo/Windows');
        const changed = () => this._dbus.emit_signal('Changed', null);
        // Le nom de la fenêtre arrive parfois après sa création : on revérifie à l'affichage.
        this._created = global.display.connect('window-created', (_display, window) => {
            this._adopt(window);
            this._enlarge(window);
            const actor = window.get_compositor_private();
            const id = actor?.connect('first-frame', () => {
                actor.disconnect(id);
                this._adopt(window);
            });
        });
        global.get_window_actors().forEach(actor => this._adopt(actor.meta_window));
        this._signals = [
            [global.workspace_manager, global.workspace_manager.connect('active-workspace-changed', changed)],
            [global.display, global.display.connect('notify::focus-window', changed)],
        ];
    }

    // Apollo ouvre une application : sa fenêtre est agrandie, pas laissée en petit.
    ExpectWindow() {
        this._expected = GLib.get_monotonic_time() + 15000000;
    }

    _enlarge(window) {
        if (!this._expected || GLib.get_monotonic_time() > this._expected || isApollo(window) ||
            window.get_window_type() !== Meta.WindowType.NORMAL || window.get_transient_for())
            return;
        this._expected = 0;
        const id = window.connect('shown', () => {
            window.disconnect(id);
            if (window.allows_resize())
                window.maximize();
        });
    }

    // Pose Apollo à la place du fond : tous les bureaux, sous tout, hors Alt+Tab, plein écran.
    _adopt(window) {
        if (!isApollo(window) || this._apollo === window)
            return;
        this._release();
        this._apollo = window;
        this._apolloSignals = [
            window.connect_after('raised', () => this._toBottomAfterClick()),
            window.connect('position-changed', () => this._place()),
            window.connect('size-changed', () => this._place()),
            window.connect('notify::minimized', () => window.minimized && window.unminimize()),
            window.connect('unmanaged', () => this._release()),
        ];
        window.hide_from_window_list?.();
        this._sink();
    }

    _sink() {
        const window = this._apollo;
        this._summoned = false;
        window.set_type?.(Meta.WindowType.DESKTOP);
        window.stick();
        this._toBottom();
        this._place();
    }

    // Sous toutes les fenêtres, mais au-dessus de celle des icônes du bureau (DING),
    // sinon c'est elle qui recevrait les clics.
    _toBottom() {
        this._apollo?.lower();
        for (const actor of global.get_window_actors()) {
            const other = actor.meta_window;
            if (other !== this._apollo && other.get_window_type() === Meta.WindowType.DESKTOP)
                other.lower();
        }
    }

    // Ranger la fenêtre pendant que le bouton est enfoncé faisait perdre le premier clic :
    // on attend qu'il soit relâché.
    _toBottomAfterClick() {
        if (this._lowering)
            return;
        this._lowering = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 40, () => {
            const [, , state] = global.get_pointer();
            if (state & Clutter.ModifierType.BUTTON1_MASK)
                return GLib.SOURCE_CONTINUE;
            this._lowering = 0;
            if (!this._summoned)
                this._toBottom();
            return GLib.SOURCE_REMOVE;
        });
    }

    _place() {
        const window = this._apollo;
        if (!window || this._placing)
            return;
        const area = global.display.get_monitor_geometry(global.display.get_primary_monitor());
        const frame = window.get_frame_rect();
        if (frame.x === area.x && frame.y === area.y && frame.width === area.width && frame.height === area.height)
            return;
        this._placing = true;
        window.move_resize_frame(false, area.x, area.y, area.width, area.height);
        this._placing = false;
    }

    _release() {
        if (this._lowering)
            GLib.source_remove(this._lowering);
        this._lowering = 0;
        this._apolloSignals?.forEach(id => this._apollo.disconnect(id));
        this._apolloSignals = null;
        this._apollo = null;
    }

    Version() {
        return 5;
    }

    // La pastille d'Apollo, sous la barre du haut : elle ne prend ni le clic ni le clavier.
    Hud(title, detail, tone, seconds) {
        this._clearHudTimer();
        if (!title) {
            this._hideHud();
            return;
        }
        if (!this._hud)
            this._buildHud();
        this._hud.style_class = `apollo-hud apollo-${tone}`;
        this._hudTitle.text = title;
        // En écoute, la fin de la phrase ; sinon le début, qui porte la réponse.
        this._hudDetail.text = detail.length <= 220 ? detail : tone === 'listen' ? `…${detail.slice(-220)}` : `${detail.slice(0, 220)}…`;
        this._hudDetail.visible = !!detail;
        const monitor = Main.layoutManager.primaryMonitor;
        const [, width] = this._hud.get_preferred_width(-1);
        const x = Math.round(monitor.x + (monitor.width - width) / 2);
        const y = monitor.y + Main.panel.height + 10;
        this._hud.remove_all_transitions();
        if (!this._hud.visible) {  // elle descend de la barre ; ensuite elle change sur place
            this._hud.opacity = 0;
            this._hud.set_position(x, y - 16);
            this._hud.show();
        }
        this._hud.ease({x, y, opacity: 255, duration: 180, mode: Clutter.AnimationMode.EASE_OUT_CUBIC});
        this._pulse(tone === 'listen' || tone === 'work');
        if (seconds > 0) {
            this._hudTimer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, seconds * 1000, () => {
                this._hudTimer = 0;
                this._hideHud();
                return GLib.SOURCE_REMOVE;
            });
        }
    }

    _buildHud() {
        this._hud = new St.BoxLayout({style_class: 'apollo-hud', opacity: 0});
        this._hudDot = new St.Widget({style_class: 'apollo-dot', y_align: Clutter.ActorAlign.CENTER});
        this._hud.add_child(this._hudDot);
        const text = new St.BoxLayout({orientation: Clutter.Orientation.VERTICAL, y_align: Clutter.ActorAlign.CENTER});
        this._hudTitle = new St.Label({style_class: 'apollo-title'});
        this._hudDetail = new St.Label({style_class: 'apollo-detail'});
        this._hudDetail.clutter_text.line_wrap = true;
        this._hudDetail.clutter_text.ellipsize = Pango.EllipsizeMode.NONE;
        text.add_child(this._hudTitle);
        text.add_child(this._hudDetail);
        this._hud.add_child(text);
        Main.layoutManager.addTopChrome(this._hud);  // non réactive : les clics passent au travers
    }

    _pulse(on) {
        const dot = this._hudDot;
        dot.remove_all_transitions();
        dot.opacity = 255;
        dot.set_pivot_point(0.5, 0.5);
        dot.set_scale(1, 1);
        if (on)  // « je suis là » : le point respire tant qu'Apollo écoute ou réfléchit
            dot.ease({opacity: 110, scale_x: 0.75, scale_y: 0.75, duration: 700, repeatCount: -1, autoReverse: true,
                mode: Clutter.AnimationMode.EASE_IN_OUT_SINE});
    }

    _hideHud() {
        this._hud?.ease({y: this._hud.y - 12,opacity: 0, duration: 180, mode: Clutter.AnimationMode.EASE_IN_QUAD,
            onComplete: () => this._hud?.hide()});
    }

    _clearHudTimer() {
        if (this._hudTimer)
            GLib.source_remove(this._hudTimer);
        this._hudTimer = 0;
    }

    Summon(on) {
        if (!this._apollo)
            return;
        if (on) {
            this._summoned = true;
            this._apollo.set_type?.(Meta.WindowType.NORMAL);
            this._apollo.activate(global.get_current_time());
        } else {
            this._sink();
        }
    }

    disable() {
        Main.messageTray.bannerAlignment = this._alignment;
        global.display.disconnect(this._created);
        this._clearHudTimer();
        this._hud?.destroy();
        this._hud = null;
        this._release();
        this._signals.forEach(([object, id]) => object.disconnect(id));
        this._signals = null;
        this._dbus.unexport();
        this._dbus = null;
    }

    List() {
        const workspace = global.workspace_manager.get_active_workspace();
        const tracker = Shell.WindowTracker.get_default();
        const list = windows();
        // « covered » : une fenêtre agrandie cache le fond, Apollo peut arrêter de s'animer.
        const covered = list.some(w => !w.minimized && w.located_on_workspace(workspace) &&
            (w.is_fullscreen() || (w.maximized_horizontally && w.maximized_vertically)));
        return JSON.stringify({covered, windows: list.map(w => {
            const app = tracker.get_window_app(w);
            return {id: w.get_id(), title: w.get_title(), app: app?.get_id() ?? '', name: app?.get_name() ?? '', wm: w.get_wm_class() ?? ''};
        })});
    }

    // Comme le bouton de fermeture : l'application peut encore demander d'enregistrer.
    Close(id) {
        windows().find(w => w.get_id() === id)?.delete(global.get_current_time());
    }

    Activate(id) {
        const target = windows().find(w => w.get_id() === id);
        if (target)
            // Un horodatage frais : sans lui GNOME refuse de passer devant et affiche « est prêt ».
            Main.activateWindow(target, global.display.get_current_time_roundtrip());
    }
}
