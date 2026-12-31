"""The screen, windows and files on Linux. Through X11, which Wayland desktops run too, but there the cat is only told
about the windows of programs that use X11 as well, and knows the cursor only while it is over one of those.
On GNOME an extension can tell the rest (`gnome.py`). With it, windows go by GNOME's numbers instead of X's.
Without Wayland, X knows them all.

GNOME on Wayland ignores the shape of a window except for clicks, so see-through windows are 32 bits deep, with
the pixel of the key colour set to nothing at all. Tk can draw neither photos nor text in those: see PHOTOS and `plain`.
"""

import ctypes
import fcntl
import os
import re
import shutil
import subprocess
import sys
import time
from ctypes import byref
from functools import lru_cache
from pathlib import Path

from . import bus, gnome, proc
from .bus import load

NAME = "Linux"
PHOTOS = False
PARTIAL = (".crdownload", ".part")  # Firefox too, which is what most have here
FROZEN = getattr(sys, "frozen", False)
LOCK = Path(os.environ.get("XDG_RUNTIME_DIR") or Path.home() / ".cache") / "deskcat.lock"  # never where others can write
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
AUTOSTART = CONFIG / "autostart"
DATA = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
PROGRAM = DATA / "deskcat" / "deskcat"  # not in ~/.local/bin, as the folder has to be ours alone
APPS = DATA / "applications"
PICTURE = Path(__file__).parent / "deskcat.png"  # tools/exe.py puts it there
if FROZEN:  # its own libraries aren't meant for the programs it starts
    if theirs := os.environ.pop("LD_LIBRARY_PATH_ORIG", None):
        os.environ["LD_LIBRARY_PATH"] = theirs
    else:
        os.environ.pop("LD_LIBRARY_PATH", None)

P, XID, INT, SHORT = ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_ushort


class _Color(ctypes.Structure):
    _fields_ = [("pixel", XID), ("red", SHORT), ("green", SHORT), ("blue", SHORT), ("flags", ctypes.c_char)]


class _Rectangle(ctypes.Structure):
    _fields_ = [("x", ctypes.c_short), ("y", ctypes.c_short), ("w", SHORT), ("h", SHORT)]


# --- talking to X ----------------------------------------------------------------------------

_Failed = ctypes.CFUNCTYPE(INT, P, P)


@lru_cache(maxsize=None)
def _x():
    """(Xlib, our own connection, the window behind all others). Any thread may use it."""
    x = load("libX11.so.6", XInitThreads=(INT,), XOpenDisplay=(P, ctypes.c_char_p), XDefaultRootWindow=(XID, P), XFlush=(INT, P), XFree=(INT, P),
              XSetErrorHandler=(P, P), XInternAtom=(XID, P, ctypes.c_char_p, INT), XQueryPointer=(INT, P, XID, P, P, P, P, P, P, P),
              XQueryTree=(INT, P, XID, P, P, P, P), XGetGeometry=(INT, P, XID, P, P, P, P, P, P, P), XRaiseWindow=(INT, P, XID), XSetInputFocus=(INT, P, XID, INT, XID),
              XMapWindow=(INT, P, XID), XUnmapWindow=(INT, P, XID), XGetDefault=(ctypes.c_char_p, P, ctypes.c_char_p, ctypes.c_char_p),
              XGetWindowProperty=(INT, P, XID, XID, ctypes.c_long, ctypes.c_long, INT, XID, P, P, P, P, P),
              XSendEvent=(INT, P, XID, INT, ctypes.c_long, P), XIconifyWindow=(INT, P, XID, INT),
              XTranslateCoordinates=(INT, P, XID, XID, INT, INT, P, P, P))
    x.XInitThreads()
    x.XSetErrorHandler(_ignore)  # a window may be gone by the time we ask about it, which would end the program
    display = x.XOpenDisplay(None)
    if not display:
        raise OSError("no display")
    return x, display, x.XDefaultRootWindow(display)


@_Failed
def _ignore(display, error):
    return 0


@lru_cache(maxsize=None)
def _atom(name):
    x, d, _ = _x()
    return x.XInternAtom(d, name.encode(), 0)


def _property(window, name, most=1024):
    """The numbers in a property of a window, or [], or bytes if it is text."""
    x, d, _ = _x()
    kind, form, n, left, data = XID(), INT(), XID(), XID(), P()
    if x.XGetWindowProperty(d, window, _atom(name), 0, most, 0, 0, byref(kind), byref(form), byref(n), byref(left), byref(data)) or not data:
        return []
    out = list(ctypes.cast(data, ctypes.POINTER(XID))[:n.value]) if form.value == 32 else ctypes.string_at(data, n.value)
    x.XFree(data)
    return out


def _pointer():
    """(x, y, buttons and keys held)"""
    x, d, root = _x()
    a, b, px, py, wx, wy, held = XID(), XID(), INT(), INT(), INT(), INT(), ctypes.c_uint()
    x.XQueryPointer(d, root, *map(byref, (a, b, px, py, wx, wy, held)))
    return px.value, py.value, held.value


def _tree(window):
    """(the window it is in, [the windows in it, back to front])"""
    x, d, _ = _x()
    root, parent, inside, n = XID(), XID(), P(), ctypes.c_uint()
    if not x.XQueryTree(d, window, *map(byref, (root, parent, inside, n))):
        return 0, []
    out = list(ctypes.cast(inside, ctypes.POINTER(XID))[:n.value]) if inside else []
    if inside:
        x.XFree(inside)
    return parent.value, out


def _size(window):
    x, d, _ = _x()
    root, left, top, w, h, border, depth = XID(), INT(), INT(), *(ctypes.c_uint() for _ in range(4))
    x.XGetGeometry(d, window, *map(byref, (root, left, top, w, h, border, depth)))
    return w.value, h.value


# --- the screen, and the cat's place on it -----------------------------------------------

def become_dpi_aware():
    x, d, _ = _x()  # before Tk, so that what Tk doesn't expect to fail comes to us
    gnome.watch()
    try:
        return max(1, float(x.XGetDefault(d, b"Xft", b"dpi") or 96) / 96)
    except ValueError:
        return 1


def claim_single_instance():
    """The returned file has to stay open. None means a cat is already out."""
    LOCK.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    file = open(LOCK, "a")
    try:
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        file.close()
        return None
    return file


def already_running():
    if not LOCK.exists():
        return False
    with open(LOCK) as file:
        try:
            fcntl.flock(file, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
    return False


def perch():
    """(left, right, floor): the bottom of what panels and docks leave free."""
    w, h = _size(_x()[2])
    area = _property(_x()[2], "_NET_WORKAREA", 4)
    if len(area) == 4 and area[2] > w / 4 and area[1] + area[3] > h / 2:
        return area[0], min(w, area[0] + area[2]), min(h, area[1] + area[3])
    return 0, w, h


_last = None, 0.0  # where X last saw the cursor go, and when


def cursor():
    """X knows it to the moment, but under Wayland only over its own windows. Elsewhere it stands still for X."""
    global _last
    at, now = _pointer()[:2], time.monotonic()
    if at != _last[0]:
        _last = at, now if _last[0] else 0.0
    look = gnome.seen()
    return at if not look or now - _last[1] < .1 else _pixels(look, *look.cursor)


def mouse_down():
    look = gnome.seen()
    return bool(_pointer()[2] & 1 << 8 or look and look.down)  # Button1Mask


def _pixels(look, *places):
    """GNOME's units in pixels of X, which are smaller if everything is drawn bigger."""
    scale = _size(_x()[2])[0] / look.size[0]
    return tuple(round(place * scale) for place in places)


# --- how long the user has been away ----------------------------------------------------------

_quiet = 0, 0.0  # how often in a row GNOME didn't answer, and until when to leave it alone


def idle_seconds():
    global _quiet
    if time.monotonic() >= _quiet[1]:
        try:
            idle = int(re.search(r"\d+(?=,\))", bus.call("org.gnome.Mutter.IdleMonitor", "/org/gnome/Mutter/IdleMonitor/Core",
                                               "org.gnome.Mutter.IdleMonitor.GetIdletime"))[0]) / 1000
            _quiet = 0, 0.0
            return idle
        except (OSError, TypeError):  # busy for a moment, or this isn't GNOME
            _quiet = _quiet[0] + 1, time.monotonic() + min(300, 5 * 2 ** _quiet[0])
    return _idle_x()


class _Idle(ctypes.Structure):
    _fields_ = [("window", XID), ("state", INT), ("kind", INT), ("until", XID), ("idle", XID), ("events", XID)]


@lru_cache(maxsize=None)
def _saver():
    try:
        return load("libXss.so.1", XScreenSaverQueryInfo=(INT, P, XID, P))
    except OSError:
        return None


def _idle_x():
    """The same from X, which under Wayland only knows of what is done in the windows of X."""
    if os.environ.get("WAYLAND_DISPLAY") or not _saver():
        return 0
    _, d, root = _x()
    info = _Idle()
    return info.idle / 1000 if _saver().XScreenSaverQueryInfo(d, root, byref(info)) else 0


# --- deskcat's own windows ----------------------------------------------------------------

_holders = {}  # {number: window} of those that have the keyboard for another
_raised = set()  # windows that have been put in front at least once


def font(size, bold=False, code=False):
    return "monospace" if code else "Ubuntu Sans", size, "bold" if bold else "normal"


def clear(root, key):
    like = getattr(root, "deskcat_like", None)  # a window that is 32 bits deep, for others to be like
    if not like:
        import tkinter as tk  # only the cat needs it, not those who tell it something
        like = root.deskcat_like = tk.Toplevel(root, visual="truecolor 32", colormap="new")
        like.withdraw()
        like.update_idletasks()
        lib = load(f"libtk{tk.TkVersion}.so", Tk_MainWindow=(P, P), Tk_NameToWindow=(P, P, ctypes.c_char_p, P),
                    Tk_GetColor=(ctypes.POINTER(_Color), P, P, ctypes.c_char_p))
        tcl = root.tk.interpaddr()
        window = lib.Tk_NameToWindow(tcl, str(like).encode(), lib.Tk_MainWindow(tcl))
        # Tk remembers each colour by its name, and never lets go of this one, as it isn't given back.
        lib.Tk_GetColor(tcl, window, key.encode()).contents.pixel = 0
    return {"visual": like, "colormap": like}


def plain(window):
    root = window.nametowidget(".")
    return {"visual": f"{root.winfo_visual()} {root.winfo_depth()}", "colormap": root}


def see_through(window, key):
    """Its depth has seen to that."""


def solid(window, rectangles, x=0, y=0):
    lib, d, _ = _x()
    if not window.winfo_ismapped():
        window.update_idletasks()  # only a window that has been shown has its outer one, and that is where clicks arrive
    shapes = (_Rectangle * len(rectangles))(*((l + x, t + y, w, h) for l, t, w, h in rectangles))
    _ext().XShapeCombineRectangles(d, _outer(window.winfo_id()), 2, 0, 0, shapes, len(shapes), 0, 0)  # ShapeInput, ShapeSet
    lib.XFlush(d)


@lru_cache(maxsize=None)
def _ext():
    return load("libXext.so.6", XShapeCombineRectangles=(None, P, XID, INT, INT, INT, P, INT, INT, INT))


def unseen(window, key):
    """An empty window takes clicks, as long as nobody says where it is solid."""


def typed(window):
    """Give it a companion of one pixel, hidden behind it, that has the keyboard for it.

    Desktops don't give the keyboard to a window without a frame, and keep all others behind those. But once
    the companion has it, it may pass it on.
    """
    import tkinter as tk
    holder = _holders[window.winfo_id()] = tk.Toplevel(window, bg=window["bg"])
    holder.withdraw()
    holder.attributes("-type", "splash")  # which has no title bar, and isn't listed among the apps
    holder.leaving = None
    holder.bind("<FocusIn>", lambda _: holder.leaving or window.focus_lastfor().focus_force())


def appear(window):
    if holder := _holders.get(window.winfo_id()):
        window.update_idletasks()
        holder.geometry(f"1x1+{window.winfo_rootx() + window.winfo_width() // 2}+{window.winfo_rooty() + window.winfo_height() // 2}")
        if holder.leaving:
            holder.after_cancel(holder.leaving)
            holder.leaving = None
            holder.withdraw()
        if holder.state() == "withdrawn":
            holder.deiconify()
            holder.focus_force()


def vanish(window):
    """The desktop hands the keyboard back when the window that has it leaves, so that has to be the companion."""
    holder = _holders.get(window.winfo_id())
    if holder and not holder.leaving and holder.state() == "normal":
        if window.focus_get() is None:  # the user is in another app already
            holder.withdraw()
        else:
            holder.leaving = holder.after(50, lambda: (setattr(holder, "leaving", None), holder.withdraw()))
            # And X must not leave it to whatever is under the pointer: if that is the cat, Tk takes note, and takes
            # the keyboard away from the app that has it by then once the pointer moves on.
            lib, d, _ = _x()
            lib.XSetInputFocus(d, _outer(holder.winfo_id()), 0, 0)  # RevertToNone, CurrentTime
            lib.XFlush(d)


def raise_above_taskbar(hwnd):
    _raised.add(hwnd)
    x, d, _ = _x()
    x.XRaiseWindow(d, _outer(hwnd))
    x.XFlush(d)


def _outer(window):
    """What it is in, right below the root, as Tk puts another window around each."""
    root = _x()[2]
    while (around := _tree(window)[0]) and around != root:
        window = around
    return window


def covered(hwnds):
    """Whether these windows, given back to front, are out of order. Nothing else gets in front of windows without a frame."""
    if not _raised.issuperset(hwnds):
        return True  # GNOME may have them in another order than X until they are moved
    order = {window: i for i, window in enumerate(_tree(_x()[2])[1])}
    places = [order[window] for window in map(_outer, hwnds) if window in order]
    return places != sorted(places)


def set_visible(hwnd, visible):
    x, d, _ = _x()
    (x.XMapWindow if visible else x.XUnmapWindow)(d, _outer(hwnd))
    x.XFlush(d)


# --- other programs' windows, as far as they are X's, or GNOME tells ---------------------------

def focused():
    """The window the user is typing in. If there is no telling, that is None, or a number that no window has."""
    if look := gnome.seen():
        return look.focused
    try:
        return next(iter(_property(_x()[2], "_NET_ACTIVE_WINDOW", 1)), 0) or None
    except OSError:
        return None  # an agent's hook may run without a screen


def windows_by_process():
    out = {}
    if look := gnome.seen():
        for number, window in look.windows.items():
            out.setdefault(window.pid, []).append(number)
        return out
    try:
        root = _x()[2]
    except OSError:
        return {}
    for window in reversed(_property(root, "_NET_CLIENT_LIST_STACKING")):
        if pid := _property(window, "_NET_WM_PID", 1):
            out.setdefault(pid[0], []).append(window)
    return out


def apps(pids):
    return windows_by_process().keys() & pids | {pid for pid in pids if proc.draws(pid)}


def title(hwnd):
    return (_property(hwnd, "_NET_WM_NAME") or _property(hwnd, "WM_NAME") or b"").decode("utf-8", "replace")


def has_title(hwnd):
    look = gnome.seen()
    return hwnd in look.windows if look else bool(title(hwnd))  # GNOME has only told about real ones


def _has(window, name, *which):
    """Whether a property that lists things has one of these."""
    return not {_atom(w) for w in which}.isdisjoint(_property(window, name))


@lru_cache(maxsize=256)
def _is(window, *kinds):
    """Whether it is one of these kinds, which a window stays."""
    return _has(window, "_NET_WM_WINDOW_TYPE", *(f"_NET_WM_WINDOW_TYPE_{kind}" for kind in kinds))


def _bounds(window, workspace=None):
    """(left, top, right, bottom) of an X window as one sees it, or None if one doesn't: it is minimised, on another workspace or gone."""
    desk = _property(window, "_NET_WM_DESKTOP", 1)
    elsewhere = desk and desk[0] != 0xFFFFFFFF and desk != (workspace or _property(_x()[2], "_NET_CURRENT_DESKTOP", 1))
    if elsewhere or _has(window, "_NET_WM_STATE", "_NET_WM_STATE_HIDDEN"):
        return None
    x, d, root = _x()
    (w, h), left, top, child = _size(window), INT(), INT(), XID()
    if not w or not x.XTranslateCoordinates(d, window, root, 0, 0, *map(byref, (left, top, child))):
        return None
    # The desktop puts a frame around it, or the program draws its own, with a shadow that is part of the window.
    around, shadow = (_property(window, name, 4) or [0] * 4 for name in ("_NET_FRAME_EXTENTS", "_GTK_FRAME_EXTENTS"))  # left, right, top, bottom
    l, r, t, b = (a - s for a, s in zip(around, shadow))
    return left.value - l, top.value - t, left.value + w + r, top.value + h + b


def open_windows(ignore):
    if look := gnome.seen():
        return [(number, _pixels(look, *window.bounds), True) for number, window in look.windows.items() if window.is_ & gnome.HERE]
    out = []
    if not os.environ.get("WAYLAND_DISPLAY"):  # where X only knows some, and would have the cat climb what is behind another
        workspace = _property(_x()[2], "_NET_CURRENT_DESKTOP", 1)
        for window in reversed(_property(_x()[2], "_NET_CLIENT_LIST_STACKING")):
            if window not in ignore and not _is(window, "DESKTOP", "SPLASH") and (bounds := _bounds(window, workspace)):
                out.append((window, bounds, not _is(window, "DOCK")))
    return out


def frame(hwnd):
    look = gnome.seen()
    if not look:
        return None if os.environ.get("WAYLAND_DISPLAY") else _bounds(hwnd)
    window = look.windows.get(hwnd)
    return _pixels(look, *window.bounds) if window and window.is_ & gnome.HERE else None


def minimize_button(hwnd, dpi):
    look = gnome.seen()
    if not look:
        bounds = frame(hwnd)
        if not bounds or not _has(hwnd, "_NET_WM_ALLOWED_ACTIONS", "_NET_WM_ACTION_MINIMIZE"):
            return None
        # Buttons are about as wide as the title bar is high, and those of GNOME's apps are always the same.
        return bounds[2] - 97 if _property(hwnd, "_GTK_FRAME_EXTENTS", 4) else bounds[2] - 2.1 * (_property(hwnd, "_NET_FRAME_EXTENTS", 4) or [0, 0, 0])[2]
    window = look.windows.get(hwnd)
    if not window or not window.is_ & gnome.MINIMIZES or (at := gnome.minimize_button(window.bounds[2])) is None:
        return None
    return _pixels(look, at)[0]


def minimize(hwnd):
    if gnome.seen():
        gnome.minimize(hwnd)
        return
    x, d, _ = _x()
    x.XIconifyWindow(d, hwnd, 0)
    x.XFlush(d)


class _Message(ctypes.Structure):
    _fields_ = [("type", INT), ("serial", XID), ("sent", INT), ("display", P), ("window", XID), ("kind", XID), ("form", INT), ("data", ctypes.c_long * 5),
                ("rest", ctypes.c_long * 12)]  # as big as any event


def bring_up(hwnd):
    if gnome.seen():
        gnome.bring_up(hwnd)
        return
    x, d, root = _x()
    message = _Message(33, 0, 1, d, hwnd, _atom("_NET_ACTIVE_WINDOW"), 32, (2, 0, 0, 0, 0))  # ClientMessage, on behalf of the user
    x.XSendEvent(d, root, 0, 0x180000, byref(message))  # to whoever looks after the windows
    x.XFlush(d)


def fullscreen_app():
    if look := gnome.seen():
        window = look.windows.get(look.focused)
        return bool(window and window.is_ & gnome.HERE and window.is_ & gnome.FULLSCREEN)
    window = focused()
    return bool(window) and _atom("_NET_WM_STATE_FULLSCREEN") in _property(window, "_NET_WM_STATE")


# --- files ----------------------------------------------------------------------------------

def open_file(path):
    subprocess.Popen(["xdg-open", str(path)], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def reveal(path):
    """In the user's own file manager, with the file picked."""
    try:
        bus.call("org.freedesktop.FileManager1", "/org/freedesktop/FileManager1", "org.freedesktop.FileManager1.ShowItems",
              f'(["{Path(path).as_uri()}"], "")', wait=3000, start=True)
    except OSError:
        open_file(Path(path).parent)


def launch(program):
    subprocess.Popen([str(program)], cwd=Path(program).parent, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
                     env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})  # a deskcat of its own, not a part of this one


def _entry(command, more=""):
    """A .desktop file, which is how programs are written down for all desktops."""
    return f"[Desktop Entry]\nType=Application\nName=deskcat\nComment=A cat on your screen\nExec={' '.join(map(_quoted, command))}\nTerminal=false\n{more}"


def add_shortcut(program):
    icon = Path(program).with_name(PICTURE.name)
    if PICTURE.exists():
        shutil.copyfile(PICTURE, icon)
    APPS.mkdir(parents=True, exist_ok=True)
    (APPS / "deskcat.desktop").write_text(_entry([str(program)], f"Icon={icon}\nCategories=Utility;\n"), "utf-8")
    return "your apps"


def remove_shortcut(program):
    Path(program).with_name(PICTURE.name).unlink(missing_ok=True)
    file = APPS / "deskcat.desktop"
    if not file.exists() or f"Exec={_quoted(str(program))}" not in file.read_text("utf-8").splitlines():
        return None  # it leads to another copy of the user's
    file.unlink()
    return "your apps"


def downloads_folder():
    try:
        said = re.search(r'^XDG_DOWNLOAD_DIR="(.+)"', (CONFIG / "user-dirs.dirs").read_text("utf-8"), re.M)
    except OSError:
        said = None
    folder = Path(said[1].replace("$HOME", str(Path.home()))) if said else Path.home()
    return folder if folder != Path.home() else folder / "Downloads"  # the home folder stands for having none


# --- starting along with the system -------------------------------------------------------

def _command():
    return [sys.executable] if FROZEN else [sys.executable, str(Path(__file__).resolve().parents[2] / "run.pyw")]


def _quoted(word):
    """As a .desktop file wants it, where % stands for something too."""
    return '"' + re.sub(r'(["`$\\])', r"\\\1", word).replace("\\", "\\\\").replace("%", "%%") + '"'


def autostart_enabled(program=None, name="deskcat"):
    """Whether the cat starts when the user signs in; given a program, whether it is that one which starts."""
    try:
        text = (AUTOSTART / f"{name}.desktop").read_text("utf-8")
    except OSError:
        return False
    return program is None or f"Exec={_quoted(str(program))}" in text.splitlines()


def set_autostart(on, name="deskcat"):
    file = AUTOSTART / f"{name}.desktop"
    if on:
        AUTOSTART.mkdir(parents=True, exist_ok=True)
        file.write_text(_entry(_command()), "utf-8")
    else:
        file.unlink(missing_ok=True)
