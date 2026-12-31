"""What asks Linux itself. Needs a desktop to ask, and is skipped elsewhere. Nothing here takes the focus."""

import ctypes
import os
import subprocess
import sys
import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path
from unittest import mock

from deskcat import desktop, pc, watch, windows

if sys.platform == "linux":
    from deskcat.desktop import linux, proc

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


@unittest.skipUnless(sys.platform == "linux", "only for Linux")
class Processes(unittest.TestCase):
    def start(self, *command, **how):
        run = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **how)
        self.addCleanup(run.wait)
        self.addCleanup(run.kill)
        return run

    def test_how_it_ended(self):
        ends = [self.start("sh", "-c", f"sleep .3; {how}") for how in ("exit 0", "exit 3", "kill $$", "kill -9 $$")]
        followed = [desktop.open_process(run.pid) for run in ends]
        self.assertFalse(desktop.has_ended(followed[0]))
        got = []
        for run, process in zip(ends, followed):
            self.assertTrue(desktop.wait_for([process], 5))
            run.wait()  # its parent has been told, and it is gone
            got.append(desktop.outcome(process))
            desktop.close_process(process)
        self.assertIn([code for code, _ in got], ([0, 3, 143, 137], [None] * 4))  # an older Linux doesn't say
        self.assertTrue(all(.2 < seconds < 3 for _, seconds in got), got)
        self.assertIsNone(desktop.open_process(ends[0].pid))

    def test_waits_no_longer_than_told(self):
        process = desktop.open_process(self.start("sleep", "9").pid)
        self.addCleanup(desktop.close_process, process)
        start = time.perf_counter()
        self.assertFalse(desktop.wait_for([process], .2))
        self.assertTrue(.15 < time.perf_counter() - start < 2)

    def test_scripts_go_by_their_own_name(self):
        long = "build-it-all-now.sh"  # longer than what the kernel keeps
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, long).write_text("#!/bin/bash\nsleep 5\ntrue\n")
            Path(folder, "tool").write_text(f"#!{sys.executable}\nimport time; time.sleep(5)\n")
            for path in Path(folder).iterdir():
                path.chmod(0o755)
            ran = {self.start(*command, cwd=folder).pid: want for command, *want in (
                ([f"./{long}", "x"], long, f"{long} x"), (["bash", long, "x"], long, f"{long} x"),
                ([f"{folder}/tool", "x"], "tool", "tool x"), (["sh", "-c", "sleep 5; true"], "sh", "sh"))}
            time.sleep(.5)
            running = desktop.processes()
            for pid, (name, label) in ran.items():
                process = desktop.open_process(pid)
                self.assertEqual((running[pid], watch.label(desktop.words(process))), ((os.getpid(), name), label))
                desktop.close_process(process)

    def test_what_is_a_script(self):
        for line, want in (("bash -x build.sh", "build.sh"), ("-bash", "-bash"), ("bash -lc x", "bash -lc x"), ("bash --init-file y", "bash --init-file y"),
                           ("node /usr/bin/npm run x", "/usr/bin/npm run x"), ("node ./a.js", "node ./a.js"), ("python3 train.py", "python3 train.py"),
                           ("python3.14 -m pytest", "python3.14 -m pytest"), ("make all", "make all")):
            self.assertEqual(" ".join(proc._script(line.split())), want)
        self.assertEqual(proc._script(["python3", "./train.py"], "train.py"), ["./train.py"])
        self.assertEqual(proc._script([]), [])

    def test_a_command_typed_in_a_terminal(self):
        everything = desktop.processes
        me = watch.stem(everything()[os.getpid()][1])

        def ours():
            """Only what this test started, as others may be running at the same time."""
            running, out = everything(), {os.getpid(): (0, me)}
            while more := {p: v for p, v in running.items() if v[0] in out and p not in out}:
                out |= more
            return out

        with mock.patch.object(watch, "TERMINALS", {me}), mock.patch.object(desktop, "processes", ours):
            w = watch.Watcher(long=1)
            shell = subprocess.Popen(["bash", "--norc", "-i"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                     text=True, start_new_session=True)
            self.addCleanup(shell.wait)
            self.addCleanup(shell.kill)
            shell.stdin.write(f"sh -c 'sleep 1.6; exit 3'\n{sys.executable} -c 'import time; time.sleep(1.6); raise SystemExit(3)'\n")
            shell.stdin.close()
            got, until = [], time.monotonic() + 15
            while shell.poll() is None and time.monotonic() < until:
                got += w.poll()
                w.wait(.1)
            got += w.poll()
        self.assertEqual([m.title for m in got], [watch.stem(sys.executable)])  # what "sh -c" is told to do isn't followed
        self.assertIn((got[0].ok, got[0].detail.split()[0]), ((False, "failed"), (True, "ended")))

    def test_this_computer(self):
        load = pc.Load()
        load.update(1)
        time.sleep(.1)
        load.update(1)
        self.assertTrue(0 <= load.level <= 100)
        self.assertTrue(pc.busiest(.2))
        self.assertIn(type(desktop.battery()), (int, type(None)))
        self.assertTrue(desktop.downloads_folder().is_absolute())

    def test_the_battery_only_counts_when_unplugged(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(proc, "POWER", Path(folder)):
            self.assertIsNone(desktop.battery())
            for name, files in (("AC", {"type": "Mains"}), ("mouse", {"type": "Battery", "scope": "Device", "status": "Discharging", "capacity": "3"}),
                                ("BAT0", {"type": "Battery", "status": "Discharging", "capacity": "15"})):
                Path(folder, name).mkdir()
                for file, text in files.items():
                    Path(folder, name, file).write_text(text + "\n")
            self.assertEqual(desktop.battery(), 15)
            Path(folder, "BAT0", "status").write_text("Charging\n")
            self.assertIsNone(desktop.battery())

    def test_where_downloads_go(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(linux, "CONFIG", Path(folder)):
            for line, want in ((None, "Downloads"), ('XDG_DOWNLOAD_DIR="$HOME/Hämtat"', "Hämtat"), ('XDG_DOWNLOAD_DIR="$HOME/"', "Downloads")):
                if line:
                    Path(folder, "user-dirs.dirs").write_text(f'# a note\nXDG_DESKTOP_DIR="$HOME/x"\n{line}\n', "utf-8")
                self.assertEqual(desktop.downloads_folder(), Path.home() / want)

    def test_one_cat_at_a_time(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(linux, "LOCK", Path(folder, "new", "deskcat.lock")):
            self.assertFalse(desktop.already_running())
            held = desktop.claim_single_instance()
            self.assertTrue(held and desktop.already_running())
            self.assertIsNone(desktop.claim_single_instance())
            held.close()
            self.assertFalse(desktop.already_running())

    def test_asks_again_how_long_the_user_was_away(self):
        now = [100]
        with mock.patch.object(linux, "_quiet", (0, 0.0)), mock.patch.object(linux, "_idle_x", return_value=0), \
                mock.patch.object(linux.time, "monotonic", lambda: now[0]), mock.patch.object(linux, "_call", side_effect=(OSError, "(uint64 7000,)")) as call:
            self.assertEqual((desktop.idle_seconds(), desktop.idle_seconds(), call.call_count), (0, 0, 1))  # and then left alone for a while
            now[0] = 106
            self.assertEqual(desktop.idle_seconds(), 7)


if __name__ == "__main__":
    unittest.main()
