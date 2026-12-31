"""What asks Linux itself. Needs a desktop to ask, and is skipped elsewhere. Nothing here takes the focus."""

import ctypes
import os
import sys
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from unittest import mock

from deskcat import windows

if sys.platform == "linux":
    from deskcat.desktop import linux

KEY = "#010203"


@unittest.skipUnless(sys.platform == "linux" and os.environ.get("DISPLAY"), "needs a desktop on Linux")
class Windows(unittest.TestCase):
    def setUp(self):
        linux.become_dpi_aware()
        self.root = tk.Tk()
        self.addCleanup(self.root.destroy)
        self.root.withdraw()

    def test_a_see_through_window_and_the_plain_one_inside_it(self):
        window = windows.make(self.root, KEY, KEY)
        text = tk.Label(tk.Frame(window, **linux.plain(window)), text="Meow")
        text.master.pack()
        text.pack()
        self.root.update()
        self.assertEqual((window.winfo_depth(), text.winfo_depth()), (32, self.root.winfo_depth()))
        linux.solid(window, [(0, 0, 5, 5)], 2, 3)
        self.root.update()

    def test_clicks_go_through_where_nothing_is_drawn(self):
        lib = linux._load("libXext.so.6", XShapeGetRectangles=(linux.P, linux.P, linux.XID, linux.INT, linux.P, linux.P))
        for shown in (False, True):
            window = windows.make(self.root, KEY, KEY)
            if shown:
                self.root.update()
            linux.solid(window, [(0, 0, 5, 6)], 2, 3)
            self.root.update()
            count, order = ctypes.c_int(), ctypes.c_int()
            outer = linux._outer(window.winfo_id())  # Tk's own one inside it doesn't count for the desktop
            found = lib.XShapeGetRectangles(linux._x()[1], outer, 2, ctypes.byref(count), ctypes.byref(order))
            got = ctypes.cast(found, ctypes.POINTER(linux._Rectangle))[:count.value]
            self.assertEqual([(r.x, r.y, r.w, r.h) for r in got], [(2, 3, 5, 6)])

    def test_each_cat_has_its_own(self):
        windows.make(self.root, KEY, KEY)
        other = tk.Tk()
        self.addCleanup(other.destroy)
        other.withdraw()
        self.assertEqual(windows.make(other, KEY, KEY).winfo_depth(), 32)

    def test_what_is_typed_in_has_another_window_for_the_keyboard(self):
        plain, typed = windows.make(self.root, "white"), windows.make(self.root, "white", typed=True)
        self.root.update()
        self.assertNotIn(plain.winfo_id(), linux._holders)
        holder = linux._holders[typed.winfo_id()]
        self.assertTrue(typed.overrideredirect())  # or it would be behind all the others
        self.assertEqual((holder.state(), bool(holder.overrideredirect())), ("withdrawn", False))

    def test_out_of_order(self):
        pair = [windows.make(self.root, "white") for _ in range(2)]
        self.root.update()
        a, b = (w.winfo_id() for w in pair)
        self.assertTrue(linux.covered((a, b)))  # not put in order yet
        for order in ((a, b), (b, a)):
            for hwnd in order:
                linux.raise_above_taskbar(hwnd)
            self.assertEqual((linux.covered(order), linux.covered(order[::-1])), (False, True))

    def test_a_window_that_is_gone_ends_nothing(self):
        window = windows.make(self.root, "white")
        self.root.update()
        gone = window.winfo_id()
        window.destroy()
        self.root.update()
        linux.raise_above_taskbar(gone)
        linux.set_visible(gone, True)
        self.assertEqual(linux._property(gone, "_NET_WM_STATE"), [])

    def test_the_screen(self):
        left, right, floor = linux.perch()
        w, h = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        self.assertTrue(0 <= left < right <= w and h / 2 < floor <= h)
        self.assertEqual(len(linux.cursor()), 2)
        self.assertFalse(linux.fullscreen_app())
        self.assertGreaterEqual(linux.idle_seconds(), 0)


@unittest.skipUnless(sys.platform == "linux", "only on Linux")
class Files(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name) / "new"
        for name, value in (("AUTOSTART", self.folder), ("LOCK", self.folder / "deskcat.lock")):
            patch = mock.patch.object(linux, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def test_starting_along(self):
        self.assertFalse(linux.autostart_enabled())
        linux.set_autostart(False)  # nothing to undo
        with mock.patch.object(linux, "_command", lambda: ["/opt/my cat/100%/deskcat"]):
            linux.set_autostart(True)
        self.assertIn('Exec="/opt/my cat/100%%/deskcat"\n', (self.folder / "deskcat.desktop").read_text())
        self.assertEqual([linux.autostart_enabled(p) for p in (None, "/opt/my cat/100%/deskcat", "/opt/deskcat")], [True, True, False])
        linux.set_autostart(False)
        self.assertFalse(linux.autostart_enabled())

    def test_one_cat_at_a_time(self):
        self.assertFalse(linux.already_running())
        first = linux.claim_single_instance()
        self.assertTrue(first and linux.already_running())
        self.assertIsNone(linux.claim_single_instance())
        first.close()
        self.assertFalse(linux.already_running())


if __name__ == "__main__":
    unittest.main()
