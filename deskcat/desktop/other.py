"""A system deskcat doesn't know yet: every function `desktop` offers, giving the quietest answer there is."""

import atexit
from pathlib import Path


# --- the screen, and the cat's place on it ---------------------------------------------

def become_dpi_aware():
    """How much bigger than usual things are drawn on this screen. Called before Tk creates a window."""
    return 1


def claim_single_instance():
    """Something to hold on to while running, or None if a cat is already out."""
    return True


def already_running():
    """Whether a cat is out, without getting in the way of one that wants to be."""
    return False


def perch():
    """(left, right, floor) of the ledge the cat lives on."""
    return 0, 1280, 720


def cursor():
    return 0, 0


def mouse_down():
    return False


def idle_seconds():
    return 0


def screen_pixels(x, y, w, h):
    """Rows of (r, g, b) as currently shown on screen."""
    return [[(0, 0, 0)] * w for _ in range(h)]


# --- deskcat's own windows ----------------------------------------------------------------

NAME = "the computer"  # as in "Start with ..."
SPOT = "screen"  # where the cat lives, as in "on their ..."
HINT = "Start it from a terminal to see why"  # when it was started, but didn't come out
PROGRAM = Path.home() / "Programs" / "deskcat" / "deskcat"  # where `install` puts deskcat, in a folder of its own
PHOTOS = True  # whether a photo can be drawn in a see-through window. If not, pictures are bitmaps, one for each colour


def font(size, bold=False, code=False):
    """What to give Tk as a font. The size is in points, or in pixels if negative."""
    return "TkFixedFont" if code else "TkDefaultFont", size, "bold" if bold else "normal"


def clear(root, key):
    """Options to create a Toplevel with, if it is to be see-through."""
    return {}


def plain(window):
    """Options to create a Frame with that has text in it, inside a see-through window."""
    return {}


def see_through(window, key):
    """Show nothing where a Tk window has the colour key, and let clicks there through."""


def solid(window, rectangles, x=0, y=0):
    """Where a see-through window takes clicks, as (left, top, width, height), for systems that don't go by what is drawn. All moved by x, y."""


def unseen(window, key):
    """Have a window take clicks without anyone seeing it."""


def typed(window):
    """Let the user type in a window, on systems that keep the keyboard from windows without a frame."""


def appear(window):
    """After a window has been moved to where it is wanted."""


def vanish(window):
    """After it has been moved away again."""


def handle(window):
    """The number of a Tk window."""
    return window.winfo_id()


def make_overlay(hwnd, click_through=False):
    """Keep the window out of the list of open ones, and stop clicks on it from stealing focus."""


def raise_above_taskbar(hwnd):
    pass


def covered(hwnds):
    """Whether these windows, given back to front, are out of order or have another in front of them."""
    return False


def set_visible(hwnd, visible):
    pass


# --- other programs' windows ------------------------------------------------------------

def open_windows(ignore):
    """[(window, bounds, can it be stood on)] for what is on screen, front to back."""
    return []


def frame(hwnd):
    """A window's visible (left, top, right, bottom), or None."""
    return None


def sight():
    """Whether deskcat is allowed to see all of that: "on", "off", or "waiting" for the user to sign in again.

    "no" if that can't be had here, and None if it needs no asking.
    """
    return None


def set_sight(on):
    """Returns whether that changed anything. Raises OSError if it can't be done."""
    return False


def fullscreen_app():
    return False


def minimize_button(hwnd, dpi):
    """Roughly how far along the screen a window's minimise button is, or None."""
    return None


def minimize(hwnd):
    pass


def bring_up(hwnd):
    pass


def focused():
    """The window the user is typing in, or None."""
    return None


def focus(hwnd):
    pass


def return_focus(hwnd, before):
    """Give focus back to `before`, unless the user has already moved on from hwnd."""


def has_title(hwnd):
    return False


def title(hwnd):
    return ""


def console_title(pid):
    """What the console a process runs in calls itself, or "". Only for a process that needs no console of its own, as it loses that."""
    return ""


def windows_by_process():
    """{pid: [its visible windows, front to back]}"""
    return {}


def apps(pids):
    """Those of these processes that have windows."""
    return set()


# --- the taskbar's icons ----------------------------------------------------------------

def taskbar():
    return None


class Taskbar:
    """Created and used on one thread. Raises OSError if icons can't be found here."""

    def __init__(self):
        raise OSError

    def icons(self, hwnd):
        """[(left, top, right, bottom)] of each app button, left to right."""
        return []


# --- files ------------------------------------------------------------------------------

PARTIAL = (".crdownload",)  # what browsers add to the name of a file while it is being downloaded


def accept_files(widget, receive):
    """Call receive([paths]) when files are dropped on a Tk widget. It may only queue things."""


def copy_files(paths, hwnd):
    """Put files on the clipboard."""


def drag_out(paths, hwnd):
    """Drag files from here. Returns once the user lets go: True if someone took them."""
    return False


def open_file(path):
    """Open a file as double-clicking it would. Raises OSError if that can't be done."""
    raise OSError


def reveal(path):
    """Show a file in its folder."""


def add_shortcut(program):
    """Put a program where the user looks for programs. Returns the name of that place, or None."""
    return None


def remove_shortcut(program):
    """Take it out of there again. Returns the name of that place, or None if it wasn't in it."""
    return None


def downloads_folder():
    return Path.home() / "Downloads"


# --- processes, and how the computer is doing -------------------------------------------

OPTIONS = ("-",)  # what options on a command line start with
CALL = ""  # what the shell that agents use needs in front of a program in quotes


def launch(program):
    """Start a program that lives on when we, and whoever started us, have gone. Raises OSError if it can't be started."""
    raise OSError


def join_console():
    """Have what is printed show up in the terminal, on systems where a program with windows is cut off from it."""


def processes():
    """{pid: (parent's pid, name of the program)}"""
    return {}


def open_process(pid):
    """Something to follow a process by, even after it ends, or None."""
    return None


def close_process(process):
    pass


def words(process):
    """The command line it was started with, split up, or None."""
    return None


def has_ended(process):
    return False


def wait_for(running, seconds):
    """Sleep until one of these processes ends, but no longer than this. True if one did."""
    return False


def outcome(process):
    """(exit code, or None if there is no telling; seconds it ran for) of a process that has ended."""
    return 0, 0


def time_used(process):
    """Processor time it has used so far, in any unit, or None."""
    return None


def processor_times():
    """(time spent idle, time in all) so far, in any unit."""
    return 0, 0


def battery():
    """Percent left if running on battery, else None."""
    return None


def tie(process):
    """End this process when deskcat ends."""
    atexit.register(process.kill)
    return True


# --- starting along with the system -------------------------------------------------------

def autostart_enabled(program=None):
    return False


def set_autostart(on):
    pass
