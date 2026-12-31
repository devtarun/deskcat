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
    from deskcat.desktop import gnome, linux, proc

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
        lib = linux.load("libXext.so.6", XShapeGetRectangles=(linux.P, linux.P, linux.XID, linux.INT, linux.P, linux.P))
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
                mock.patch.object(linux.time, "monotonic", lambda: now[0]), mock.patch.object(linux.bus, "call", side_effect=(OSError, "(uint64 7000,)")) as call:
            self.assertEqual((desktop.idle_seconds(), desktop.idle_seconds(), call.call_count), (0, 0, 1))  # and then left alone for a while
            now[0] = 106
            self.assertEqual(desktop.idle_seconds(), 7)



@unittest.skipUnless(sys.platform == "linux", "only for Linux")
class Sight(unittest.TestCase):
    """What GNOME tells through our extension, without a GNOME."""

    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.lists = {"enabled-extensions": "@as []", "disabled-extensions": f"['x@y', '{gnome.NAME}']", "button-layout": "'icon:minimize,maximize,close'"}
        self.answer, self.version, self.watch = None, "(<'50.1'>,)", gnome.watch
        for target, name, value in ((gnome, "THEIRS", Path(folder, "extensions", gnome.NAME)), (gnome, "_settings", self.settings), (gnome.bus, "call", self.call),
                                    (gnome, "PATIENCE", 0), (gnome, "watch", mock.Mock()), (gnome, "_watching", None), (gnome, "_seen", None), (linux, "_last", (None, 0.0)), (linux, "_pointer", lambda: (5, 6, 0)),
                                    (linux, "_size", lambda _: (1280, 800))):
            self.enterContext(mock.patch.object(target, name, value))
        self.enterContext(mock.patch.dict(os.environ, {"WAYLAND_DISPLAY": "wayland-0", "XDG_CURRENT_DESKTOP": "ubuntu:GNOME"}))
        gnome._version.cache_clear(), gnome._buttons.cache_clear()
        self.told = []

    def settings(self, do, schema, key, value=None):
        if do == "get":
            return self.lists[key]
        self.lists[key] = value

    def call(self, name, path, method, arguments="()", wait=300, start=False):
        if method.endswith("Get"):
            if self.version is None:
                raise OSError
            return self.version
        if self.answer is None:
            raise OSError
        self.told.append((method.rpartition(".")[2], arguments))
        return self.answer

    def switched_on(self, answer="([int64 100, 200, 1, 1280, 800, 7, 7, 40, 10, 50, 600, 400, 5, 8, 41, 0, 0, 1280, 800, 6, 9, 40, 1, 2, 3, 4, 4],)"):
        gnome.switch(True)
        self.answer = answer

    def test_on_and_off(self):
        self.assertEqual((desktop.sight(), gnome.installed()), ("off", False))
        gnome.switch(True)
        self.assertEqual((desktop.sight(), gnome.installed()), ("waiting", True))
        self.assertEqual((self.lists["enabled-extensions"], self.lists["disabled-extensions"]), (f"['{gnome.NAME}']", "['x@y']"))
        gnome.switch(True)  # twice is the same as once
        self.assertEqual(self.lists["enabled-extensions"], f"['{gnome.NAME}']")
        self.answer = "([int64 1, 2, 0, 1280, 800, 0],)"
        self.assertEqual(desktop.sight(), "on")
        self.lists["enabled-extensions"] = f"['a@b', '{gnome.NAME}']"
        gnome.switch(False)
        self.assertEqual((desktop.sight(), self.lists["enabled-extensions"], gnome.THEIRS.exists()), ("off", "['a@b']", False))

    def test_switched_on_while_the_cat_is_out(self):
        """GNOME may know it from before, and then nobody may be kept waiting for its answers."""
        self.answer = "([1, 2, 0, 1280, 800, 7, 7, 40, 10, 50, 600, 400, 5],)"
        with mock.patch.object(gnome, "watch", self.watch), mock.patch.object(gnome.threading, "Thread") as thread:
            self.assertTrue(gnome.switch(True))
        thread.return_value.start.assert_called_once_with()
        gnome._seen = gnome._look()
        looks = len(self.told)
        for _ in range(9):
            desktop.cursor(), desktop.frame(7), desktop.open_windows(()), desktop.minimize_button(7, 1), desktop.focused()
        self.assertEqual(len(self.told), looks)

    def test_nothing_to_switch_off(self):
        self.lists.clear()  # as without GNOME
        self.assertFalse(gnome.switch(False))

    def test_only_offered_where_it_works(self):
        self.version = "(<'51.0'>,)"
        self.assertEqual(desktop.sight(), "no")
        gnome._version.cache_clear()
        self.version = None  # GNOME is busy, which isn't remembered
        self.assertEqual(desktop.sight(), "no")
        self.version = "(<'50.1'>,)"
        self.assertEqual(desktop.sight(), "off")
        with mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "KDE"}):
            self.assertEqual(desktop.sight(), "no")
        with mock.patch.dict(os.environ, {"WAYLAND_DISPLAY": ""}):
            self.assertIsNone(desktop.sight())  # X tells without

    def test_an_update_reaches_the_copy(self):
        gnome.switch(True)
        (gnome.THEIRS / "extension.js").write_text("old")
        gnome.renew()
        self.assertEqual((gnome.THEIRS / "extension.js").read_bytes(), (gnome.OURS / "extension.js").read_bytes())

    def test_what_it_tells(self):
        self.switched_on()
        self.assertEqual((desktop.cursor(), desktop.mouse_down(), desktop.focused()), ((100, 200), True, 7))
        self.assertEqual(desktop.windows_by_process(), {40: [7, 9], 41: [8]})
        self.assertEqual(desktop.open_windows(()), [(7, (10, 50, 610, 450), True)])  # 8 is on another workspace, and 9 minimised
        self.assertEqual((desktop.frame(7), desktop.frame(8), desktop.frame(5)), ((10, 50, 610, 450), None, None))
        self.assertEqual((desktop.has_title(7), desktop.has_title(5), desktop.fullscreen_app()), (True, False, False))
        self.assertEqual((desktop.minimize_button(7, 1), desktop.minimize_button(5, 1)), (610 - 97, None))
        desktop.minimize(7), desktop.bring_up(8)
        self.assertEqual([t for t in self.told if t[0] != "Look"], [("Minimize", "(int64 7,)"), ("BringUp", "(int64 8,)")])

    def test_fullscreen(self):
        self.switched_on("([int64 0, 0, 0, 1280, 800, 7, 7, 40, 0, 0, 1280, 800, 3],)")
        self.assertTrue(desktop.fullscreen_app())

    def test_a_layout_without_that_button(self):
        self.switched_on()
        self.lists["button-layout"] = "'close,minimize:'"
        self.assertIsNone(desktop.minimize_button(7, 1))

    def test_a_screen_that_is_drawn_bigger(self):
        self.switched_on()
        with mock.patch.object(linux, "_size", lambda _: (2560, 1600)):
            self.assertEqual((desktop.cursor(), desktop.frame(7)), ((200, 400), (20, 100, 1220, 900)))

    def test_x_is_quicker_while_the_cursor_is_over_the_cat(self):
        self.switched_on()
        now = [50.0]
        with mock.patch.object(linux.time, "monotonic", lambda: now[0]):
            self.assertEqual(desktop.cursor(), (100, 200))
            with mock.patch.object(linux, "_pointer", lambda: (102, 200, 0)):
                self.assertEqual(desktop.cursor(), (102, 200))
                now[0] += .2
                self.assertEqual(desktop.cursor(), (100, 200))

    def test_nobody_answers(self):
        gnome.switch(True)
        with mock.patch.object(linux, "_property", return_value=[]):
            self.assertEqual((desktop.cursor(), desktop.focused(), desktop.windows_by_process(), desktop.open_windows(()), desktop.frame(7), desktop.minimize_button(7, 1)),
                             ((5, 6), None, {}, [], None, None))
            desktop.minimize(7)
            desktop.bring_up(7)



@unittest.skipUnless(sys.platform == "linux", "only for Linux")
class Program(unittest.TestCase):
    """deskcat-linux, once it is installed."""

    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.program = self.home / "with space" / "deskcat"
        self.program.parent.mkdir()
        self.picture = self.home / "deskcat.png"
        self.picture.write_bytes(b"png")
        for name, value in (("APPS", self.home / "applications"), ("PICTURE", self.picture)):
            self.enterContext(mock.patch.object(linux, name, value))

    def test_is_among_the_apps(self):
        self.assertEqual(desktop.add_shortcut(self.program), "your apps")
        text = (self.home / "applications/deskcat.desktop").read_text("utf-8")
        self.assertIn(f'\nExec="{self.program}"\n', text)
        icon = self.program.with_name("deskcat.png")
        self.assertIn(f"\nIcon={icon}\n", text)
        self.assertEqual(icon.read_bytes(), b"png")
        self.assertEqual(desktop.remove_shortcut(self.program), "your apps")
        self.assertEqual((list((self.home / "applications").iterdir()), icon.exists()), ([], False))
        self.assertIsNone(desktop.remove_shortcut(self.program))

    def test_an_entry_for_another_copy_stays(self):
        desktop.add_shortcut(self.program)
        self.assertIsNone(desktop.remove_shortcut("/elsewhere/deskcat"))
        self.assertTrue((self.home / "applications/deskcat.desktop").exists())

    def test_starting_it(self):
        self.program.write_text('#!/bin/sh\necho "$PYINSTALLER_RESET_ENVIRONMENT $(pwd)" > out.tmp; mv out.tmp out\n')
        self.program.chmod(0o755)
        desktop.launch(self.program)
        until = time.monotonic() + 5
        while not (out := self.program.with_name("out")).exists() and time.monotonic() < until:
            time.sleep(.02)
        self.assertEqual(out.read_text().strip(), f"1 {self.program.parent}")



@unittest.skipUnless(sys.platform == "linux", "only for Linux")
class SightOfX(unittest.TestCase):
    """What X tells where there is no Wayland, with windows as Xfce describes them."""

    def setUp(self):
        kind, does = "_NET_WM_WINDOW_TYPE", "_NET_WM_ALLOWED_ACTIONS"
        may = {does: ["_NET_WM_ACTION_MINIMIZE"]}
        self.windows = {  # number: (left, top, width, height) without its frame, and what it says of itself
            1: ((0, 0, 1280, 800), {kind: [kind + "_DESKTOP"], "_NET_WM_DESKTOP": [0xFFFFFFFF]}),
            2: ((105, 229, 600, 400), {kind: [kind + "_NORMAL"], "_NET_FRAME_EXTENTS": [5, 5, 29, 5], "_NET_WM_DESKTOP": [0], **may}),
            3: ((175, 75, 650, 450), {"_NET_FRAME_EXTENTS": [0] * 4, "_GTK_FRAME_EXTENTS": [25] * 4, "_NET_WM_DESKTOP": [0], **may}),
            4: ((50, 50, 300, 300), {"_NET_WM_STATE": ["_NET_WM_STATE_HIDDEN"], "_NET_WM_DESKTOP": [0]}),
            5: ((50, 50, 300, 300), {"_NET_WM_DESKTOP": [1]}),
            6: ((0, 0, 1280, 27), {kind: [kind + "_DOCK"], "_NET_WM_DESKTOP": [0xFFFFFFFF]}),
            7: ((9, 9, 1, 1), {kind: [kind + "_SPLASH"]}),
            8: ((600, 300, 200, 100), {})}
        self.root = {"_NET_CLIENT_LIST_STACKING": list(self.windows), "_NET_CURRENT_DESKTOP": [0]}
        self.x = mock.Mock()
        self.x.XTranslateCoordinates.side_effect = self.translate
        for target, name, value in ((gnome, "seen", lambda: None), (linux, "_x", lambda: (self.x, None, 0)), (linux, "_atom", lambda name: name),
                                    (linux, "_property", lambda w, name, most=0: (self.windows[w][1] if w else self.root).get(name, [])),
                                    (linux, "_size", lambda w: self.windows[w][0][2:])):
            self.enterContext(mock.patch.object(target, name, value))
        self.enterContext(mock.patch.dict(os.environ, {"WAYLAND_DISPLAY": ""}))

        linux._is.cache_clear()
        self.addCleanup(linux._is.cache_clear)

    def translate(self, d, window, root, x, y, left, top, child):
        left._obj.value, top._obj.value = self.windows[window][0][:2]
        return 1

    def test_those_on_screen(self):
        self.assertEqual(desktop.open_windows({8}), [(6, (0, 0, 1280, 27), False), (3, (200, 100, 800, 500), True), (2, (100, 200, 710, 634), True)])
        self.assertEqual((desktop.frame(3), desktop.frame(4), desktop.frame(5)), ((200, 100, 800, 500), None, None))

    def test_minimising(self):
        self.assertEqual((round(710 - desktop.minimize_button(2, 1)), desktop.minimize_button(3, 1)), (61, 800 - 97))
        self.assertEqual((desktop.minimize_button(8, 1), desktop.minimize_button(4, 1)), (None, None))
        desktop.minimize(2)
        self.x.XIconifyWindow.assert_called_once_with(None, 2, 0)

    def test_wayland_would_only_tell_half(self):
        with mock.patch.dict(os.environ, {"WAYLAND_DISPLAY": "wayland-0"}):
            self.assertEqual((desktop.open_windows(()), desktop.frame(2), desktop.minimize_button(2, 1)), ([], None, None))


if __name__ == "__main__":
    unittest.main()
