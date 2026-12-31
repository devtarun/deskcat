// What the cat can't see for itself under Wayland. Any program of the user can ask this too, so it tells as little
// as the cat can do with: where windows are and which program they belong to, but not their titles.

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import Meta from 'gi://Meta';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

const PATH = '/io/github/devtarun/deskcat';
const INTERFACE = `<node><interface name="io.github.devtarun.deskcat">
  <method name="Look"><arg type="ax" direction="out"/></method>
  <method name="Minimize"><arg type="x" direction="in"/></method>
  <method name="BringUp"><arg type="x" direction="in"/></method>
</interface></node>`;
const KINDS = [Meta.WindowType.NORMAL, Meta.WindowType.DIALOG, Meta.WindowType.MODAL_DIALOG];
const HERE = 1, FULLSCREEN = 2, MINIMIZES = 4;  // gnome.py has the same

export default class Deskcat extends Extension {
    enable() {
        this._bus = Gio.DBusExportedObject.wrapJSObject(INTERFACE, this);
        this._bus.export(Gio.DBus.session, PATH);
    }

    disable() {
        this._bus.unexport();
        this._bus = null;
    }

    _windows() {
        return global.get_window_actors().map(actor => actor.meta_window)
            .filter(w => w && !w.is_override_redirect() && KINDS.includes(w.get_window_type()));
    }

    // All in one row of numbers: the cursor's place, whether the button is down, the size of the screen, the window
    // the user types in or 0, and then for each window, front to back: number, process, left, top, width, height, and what it is.
    Look() {
        const [x, y, keys] = global.get_pointer();
        const out = [x, y, keys & Clutter.ModifierType.BUTTON1_MASK ? 1 : 0, global.stage.width, global.stage.height,
            global.display.focus_window?.get_id() ?? 0];
        const workspace = global.workspace_manager.get_active_workspace();
        for (const w of this._windows().reverse()) {
            const r = w.get_frame_rect();
            const here = !w.minimized && w.located_on_workspace(workspace) && !Main.overview.visible;  // they are elsewhere in the overview
            out.push(w.get_id(), w.get_pid(), r.x, r.y, r.width, r.height,
                (here ? HERE : 0) | (w.is_fullscreen() ? FULLSCREEN : 0) | (w.can_minimize() ? MINIMIZES : 0));
        }
        return out.map(Math.round);
    }

    _find(id) {
        return this._windows().find(w => w.get_id() === id);
    }

    Minimize(id) {
        this._find(id)?.minimize();
    }

    BringUp(id) {
        const w = this._find(id);
        if (w)
            Main.activateWindow(w);  // on whichever workspace it is
    }
}
