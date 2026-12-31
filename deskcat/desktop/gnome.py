"""What only GNOME knows under Wayland: where the cursor and other programs' windows are.

It tells the small extension of ours in `extension/`, which the user can switch on in the menu, and that tells us.
GNOME takes notice of a new one when the user signs in.
"""

import ast
import json
import os
import re
import shutil
import subprocess
import threading
import time
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

from . import bus

OURS = Path(__file__).parent / "extension"
ABOUT = json.loads((OURS / "metadata.json").read_text("utf-8"))
NAME = ABOUT["uuid"]
DATA = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
THEIRS = DATA / "gnome-shell" / "extensions" / NAME
HERE, FULLSCREEN, MINIMIZES = 1, 2, 4
PATIENCE = .6  # seconds for GNOME to take it in, if it knows it from before
QUICK, SLOW, GONE = 1 / 30, .2, 2  # seconds between two looks: while something moves, while nothing does, while nobody answers


class Window(NamedTuple):
    pid: int
    bounds: tuple  # left, top, right, bottom
    is_: int


class Look(NamedTuple):
    cursor: tuple
    down: bool  # the left mouse button
    size: tuple  # of the screen, in the units of all of this, which aren't those of X if things are drawn bigger
    focused: int | None
    windows: dict  # {number: Window}, front to back


# --- looking --------------------------------------------------------------------------------

def _read(answer):
    x, y, down, w, h, focused, *rest = map(int, re.findall(r"-?\b\d+", answer))
    windows = {n: Window(pid, (l, t, l + wide, t + high), is_) for n, pid, l, t, wide, high, is_ in zip(*[iter(rest)] * 7)}
    return Look((x, y), bool(down), (w, h), focused or None, windows)


def _ask(method, *numbers, wait=300):
    return bus.call("org.gnome.Shell", "/io/github/devtarun/deskcat", f"io.github.devtarun.deskcat.{method}", f"({''.join(f'int64 {n},' for n in numbers)})", wait)


_seen = None  # the latest look, while `_watch` runs
_watching = None


def _look():
    try:
        return _read(_ask("Look"))
    except (OSError, ValueError):  # not signed in again yet, switched off, or the screen is locked
        return None


def _watch():
    global _seen
    moved = 0
    while True:
        look = _look()
        if look != _seen:
            _seen, moved = look, time.monotonic()
        time.sleep(GONE if look is None else QUICK if time.monotonic() - moved < 2 else SLOW)


def watch():
    """Keep looking, in a thread, as an answer can take a few milliseconds. For the cat, not for those who only ask once."""
    global _watching
    if not _watching and installed():
        try:
            renew()
        except OSError:
            pass  # then with the one that is there
        _watching = threading.Thread(target=_watch, daemon=True)
        _watching.start()


def seen():
    """The latest Look, or None if there is no telling."""
    return _seen if _watching else _look() if installed() else None


def minimize(window):
    _tell("Minimize", window)


def bring_up(window):
    _tell("BringUp", window)


def _tell(method, window):
    try:
        _ask(method, window)
    except OSError:
        pass  # it was switched off a moment ago


@lru_cache(maxsize=None)
def _buttons():
    """What is on the right of a title bar, from the right."""
    try:
        said = _settings("get", "org.gnome.desktop.wm.preferences", "button-layout")
    except OSError:
        return []
    return said.strip("'").rpartition(":")[2].split(",")[::-1]


def minimize_button(right):
    """Where it is on a window that ends there, going by how GNOME's own apps draw it."""
    return right - 23 - 37 * _buttons().index("minimize") if "minimize" in _buttons() else None


# --- switching it on and off --------------------------------------------------------------------

def _settings(*words):
    try:
        return subprocess.run(["gsettings", *words], capture_output=True, text=True, check=True, timeout=5).stdout.strip()
    except subprocess.SubprocessError as e:
        raise OSError(str(e)) from e


def _wayland():
    return bool(os.environ.get("WAYLAND_DISPLAY")) and "GNOME" in os.environ.get("XDG_CURRENT_DESKTOP", "").split(":")


@lru_cache(maxsize=None)
def _version():
    said = bus.call("org.gnome.Shell", "/org/gnome/Shell", "org.freedesktop.DBus.Properties.Get", "('org.gnome.Shell', 'ShellVersion')")
    return next(iter(re.findall(r"\d+", said)), "")


def _fits():
    """Whether this GNOME is one that the extension was tried with. It refuses others."""
    try:
        return _version() in ABOUT["shell-version"]
    except OSError:  # too busy to say
        return False


def installed():
    return _wayland() and (THEIRS / "metadata.json").exists()


def state():
    """"on", "off", "waiting" for the user to sign in again, or "no" if it isn't for this desktop. None on X11, which tells everyone."""
    if not os.environ.get("WAYLAND_DISPLAY"):
        return None
    if not _wayland() or not _fits():
        return "no"
    return "off" if not installed() else "on" if _look() else "waiting"


def _copy():
    THEIRS.mkdir(parents=True, exist_ok=True)
    for file in ("extension.js", "metadata.json"):
        shutil.copyfile(OURS / file, THEIRS / file)


def renew():
    """After an update of deskcat. GNOME reads it at the next sign-in."""
    if installed() and any((OURS / file).read_bytes() != ((THEIRS / file).read_bytes() if (THEIRS / file).exists() else b"") for file in ("extension.js", "metadata.json")):
        _copy()


def _list(key, on):
    """Put us in one of GNOME's lists of extensions, or take us out. Those of others are left as they are."""
    names = ast.literal_eval(_settings("get", "org.gnome.shell", key).removeprefix("@as "))
    if on != (NAME in names):
        _settings("set", "org.gnome.shell", key, str([*names, NAME] if on else [n for n in names if n != NAME]))


def switch(on):
    """Returns whether that changed anything. Raises OSError if it can't be done."""
    if not on and not THEIRS.exists():
        return False
    if on:
        _copy()
        _list("disabled-extensions", False)
    _list("enabled-extensions", on)
    until = time.monotonic() + PATIENCE
    while on and not _look() and time.monotonic() < until:
        time.sleep(.05)
    if on:
        watch()  # the cat is out already, and mustn't wait for each answer
    else:
        for file in ("extension.js", "metadata.json"):
            (THEIRS / file).unlink(missing_ok=True)
        if THEIRS.is_dir() and not any(THEIRS.iterdir()):
            THEIRS.rmdir()
    return True
