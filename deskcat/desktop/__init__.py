"""Everything deskcat asks of the system it runs on. The rest of it never looks past this module.

Each system fills in the functions below. `other.py` has them all, doing nothing, and is where a new
system starts from. What a system can't do is left out of CAN, which takes it out of the menu.
A window is known by a positive number that means nothing outside here. Coordinates are physical pixels.
"""

import sys

from ..brain import Ledge

EVERYTHING = frozenset({
    "climb",  # tell where other programs' windows are
    "prank",  # minimise them
    "icons",  # find the taskbar's icons, and copy their pixels
    "files",  # take files dropped on the cat, and hand them out again
    "commands",  # follow the programs that others start
    "mood",  # measure the processor and the battery
    "autostart",  # start along with the system
})

from .other import PARTIAL, PHOTOS, appear, clear, plain, set_sight, sight, solid, typed, vanish  # which Windows needs nothing special for

if sys.platform == "win32":
    from .files import accept_files, add_shortcut, copy_files, drag_out, mouse_down, open_file, remove_shortcut, reveal
    from .programs import (CALL, OPTIONS, apps, battery, close_process, console_title, has_ended, has_title, join_console, launch, open_process, outcome, processes, processor_times,
                           time_used, title, wait_for, windows_by_process, words)
    from .uia import Taskbar
    from .win32 import (HINT, NAME, PROGRAM, SPOT, already_running, autostart_enabled, become_dpi_aware, bring_up, claim_single_instance, covered, cursor, downloads_folder,
                        focus, focused, frame, font, fullscreen_app, handle, idle_seconds, make_overlay, minimize, minimize_button,
                        open_windows, perch, raise_above_taskbar, return_focus, screen_pixels, see_through, set_autostart,
                        set_visible, taskbar, tie, unseen)
    READY, CAN = True, EVERYTHING
elif sys.platform == "linux":
    from .other import *  # noqa: F403
    from .gnome import installed, state as sight, switch as set_sight  # noqa: F811
    from .linux import (NAME, PARTIAL, PHOTOS, PROGRAM, add_shortcut, already_running, appear, apps, autostart_enabled, become_dpi_aware, bring_up,  # noqa: F811
                        claim_single_instance, clear, covered, cursor, downloads_folder, focused, font, frame, fullscreen_app, has_title,
                        idle_seconds, minimize, minimize_button, launch, mouse_down, open_file, open_windows, perch, plain, raise_above_taskbar, remove_shortcut, reveal, see_through, set_autostart, set_visible, solid,
                        title, typed, unseen, vanish, windows_by_process)
    from .proc import (battery, close_process, has_ended, open_process, outcome, processes, processor_times, time_used, wait_for, words)  # noqa: F811
    READY, CAN = True, frozenset({"commands", "mood", "autostart"} | ({"climb", "prank"} if installed() else set()))
else:
    from .other import *  # noqa: F403
    READY, CAN = False, frozenset()  # READY once a cat can live here at all


def ledges(windows, area, min_width, lowest):
    """The stretches of window edges inside area that no window in front covers.

    Top edges, and bottom ones too, down to lowest; those go by minus the window's handle.
    """
    left, top, right, bottom = area
    out, front = [], []
    for hwnd, (l, t, r, b), solid in windows:
        for name, y, row, limit in ((hwnd, t, t, bottom), (-hwnd, b, b - 1, lowest)):
            if solid and top <= y <= limit:
                spans = [(max(l, left), min(r, right))]
                for fl, ft, fr, fb in front:
                    if ft <= row < fb:
                        spans = [s for a, z in spans for s in ((a, min(z, fl)), (max(a, fr), z)) if s[0] < s[1]]
                out += [Ledge(name, a, z, y, b, l) for a, z in spans if z - a >= min_width]
        front.append((l, t, r, b))
    return out
