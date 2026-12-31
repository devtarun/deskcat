"""What is asked of Windows itself, mostly for real."""

import ctypes
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import unittest
from pathlib import Path
from unittest import mock

if sys.platform != "win32":
    raise unittest.SkipTest("only for Windows")

import winreg

from deskcat import desktop, downloads, pc, watch
from deskcat.desktop import files, programs, uia, win32


class Fullscreen(unittest.TestCase):
    def check(self, rect, style=0, name="Game"):
        user32 = mock.Mock()
        user32.GetForegroundWindow.return_value = 1
        user32.GetSystemMetrics.side_effect = [1920, 1080] * 2
        user32.GetWindowLongPtrW.return_value = style
        user32.GetClassNameW.side_effect = lambda _, buf, n: setattr(buf, "value", name)
        with mock.patch.object(win32, "user32", user32), mock.patch.object(win32, "_rect", return_value=rect):
            return bool(win32.fullscreen_app())

    def test_only_real_fullscreen_apps_hide_the_cat(self):
        self.assertTrue(self.check((0, 0, 1920, 1080)))
        self.assertFalse(self.check((0, 0, 1920, 1040)))
        self.assertFalse(self.check((-8, -8, 1928, 1088), win32.WS_CAPTION))  # maximised, taskbar auto-hidden
        self.assertFalse(self.check((0, 0, 1920, 1080), name="WorkerW"))  # the desktop itself


class Covered(unittest.TestCase):
    CAT, HOUSE, BAR, OTHER = 1, 2, 3, 4
    RECTS = {1: (100, 0, 200, 110), 2: (150, 0, 300, 100), 3: (0, 100, 2000, 150), 4: (500, 0, 600, 90)}

    def check(self, *stack, unseen=()):
        """stack is every window, front to back; the cat belongs in front of the house."""
        user32 = mock.Mock()
        user32.GetTopWindow.return_value = stack[0]
        user32.GetWindow.side_effect = lambda hwnd, _: dict(zip(stack, stack[1:])).get(hwnd)
        with mock.patch.object(win32, "user32", user32), mock.patch.object(win32, "_rect", self.RECTS.get), \
                mock.patch.object(win32, "_on_screen", lambda hwnd: hwnd not in unseen):
            return win32.covered((self.HOUSE, self.CAT))

    def test_knows_when_she_has_to_come_back_in_front(self):
        self.assertFalse(self.check(self.CAT, self.HOUSE, self.BAR))
        self.assertTrue(self.check(self.BAR, self.CAT, self.HOUSE))
        self.assertTrue(self.check(self.HOUSE, self.CAT, self.BAR))  # wrong way round
        self.assertFalse(self.check(self.OTHER, self.CAT, self.HOUSE, self.BAR))  # nowhere near
        self.assertFalse(self.check(self.BAR, self.CAT, self.HOUSE, unseen=[self.BAR]))
        self.assertTrue(self.check(self.CAT, self.BAR))  # not there at all


class Perch(unittest.TestCase):
    def check(self, rect):
        user32 = mock.Mock()
        user32.GetSystemMetrics.side_effect = [1920, 1080]
        with mock.patch.object(win32, "user32", user32), mock.patch.object(win32, "_rect", return_value=rect):
            return win32.perch()

    def test_stands_on_the_taskbar_or_failing_that_the_screen_edge(self):
        self.assertEqual(self.check((0, 1032, 1920, 1080)), (0, 1920, 1032))
        self.assertEqual(self.check((0, 1078, 1920, 1126)), (0, 1920, 1078))  # auto-hidden
        self.assertEqual(self.check((0, 0, 1920, 48)), (0, 1920, 1080))  # on top
        self.assertEqual(self.check((0, 0, 60, 1080)), (0, 1920, 1080))  # on the left
        self.assertEqual(self.check(None), (0, 1920, 1080))


class Autostart(unittest.TestCase):
    KEY = r"Software\deskcat-test"

    def test_round_trip(self):
        winreg.CreateKey(winreg.HKEY_CURRENT_USER, self.KEY).Close()
        self.addCleanup(winreg.DeleteKey, winreg.HKEY_CURRENT_USER, self.KEY)
        with mock.patch.object(win32, "RUN_KEY", self.KEY):
            self.assertFalse(win32.autostart_enabled())
            win32.set_autostart(True)
            self.assertTrue(win32.autostart_enabled())
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self.KEY) as key:
                python, script = winreg.QueryValueEx(key, "deskcat")[0].strip('"').split('" "')
            self.assertTrue(Path(python).exists() and Path(script).exists())
            with mock.patch.object(win32, "FROZEN", True), mock.patch.object(sys, "executable", "C:\\my apps\\deskcat.exe"):
                win32.set_autostart(True)
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self.KEY) as key:
                self.assertEqual(winreg.QueryValueEx(key, "deskcat")[0], '"C:\\my apps\\deskcat.exe"')
            self.assertEqual([win32.autostart_enabled(Path("C:/my apps", name)) for name in ("deskcat.exe", "other.exe")], [True, False])
            win32.set_autostart(False)
            win32.set_autostart(False)
            self.assertFalse(win32.autostart_enabled())


class Launching(unittest.TestCase):
    def test_a_shortcut_that_opens_the_program(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, APPDATA=folder):
            place = Path(folder, "Microsoft/Windows/Start Menu/Programs")
            place.mkdir(parents=True)
            self.assertIn("Start", desktop.add_shortcut(sys.executable))
            (link,) = place.iterdir()
            self.assertEqual(link.name, Path(sys.executable).stem + ".lnk")
            self.assertIn(Path(sys.executable).name.encode("utf-16-le"), link.read_bytes())
            self.assertIn("Start", desktop.remove_shortcut(sys.executable))
            self.assertEqual((list(place.iterdir()), desktop.remove_shortcut(sys.executable)), ([], None))

    def test_a_program_of_its_own(self):
        with mock.patch.object(programs.subprocess, "Popen", side_effect=(PermissionError, None)) as start:
            desktop.launch("C:/x/deskcat.exe")  # some jobs can't be left
        first, second = (call.kwargs for call in start.call_args_list)
        self.assertNotEqual(first["creationflags"], second["creationflags"])
        self.assertEqual(second["env"]["PYINSTALLER_RESET_ENVIRONMENT"], "1")


class Processes(unittest.TestCase):
    def test_watches_real_processes(self):
        me, everything = watch.stem(sys.executable), desktop.processes

        def ours():
            """Only what this test started, as others may be running at the same time."""
            found, mine = everything(), {os.getpid()}
            while more := {pid for pid, (parent, _) in found.items() if parent in mine} - mine:
                mine |= more
            return {pid: found[pid] for pid in mine if pid in found}
        with mock.patch.object(watch, "TERMINALS", {me}), mock.patch.object(desktop, "processes", ours):
            w = watch.Watcher(long=1)
            shell = subprocess.Popen(["cmd.exe", "/q", "/k"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, text=True)
            code = "import time,sys; time.sleep(1.6); sys.exit(3)"
            shell.stdin.write(f'"{sys.executable}" -c "{code}"\nping -n 3 127.0.0.1\nping -n 1 127.0.0.1\nexit\n')
            shell.stdin.flush()
            got, end = [], time.time() + 15
            while time.time() < end and (shell.poll() is None or w.running):
                got += w.poll()
                time.sleep(.1)
            shell.stdin.close()
        self.assertEqual([(m.title, m.ok) for m in got], [(me, False), ("ping", True)])
        self.assertTrue(all(re.fullmatch(r"shell \d+", m.origin) for m in got))


class Consoles(unittest.TestCase):
    def test_reads_the_title_of_another_console(self):
        """From a process of its own, as whoever asks loses its console."""
        hidden = subprocess.CREATE_NO_WINDOW
        with subprocess.Popen([sys.executable, "-c", "import ctypes; ctypes.windll.kernel32.SetConsoleTitleW('✳ Tea é'); print(1, flush=True); input()"],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, creationflags=hidden) as other:
            other.stdout.readline()
            read = subprocess.run([sys.executable, "-X", "utf8", "-c", f"from deskcat import desktop as d; print([d.console_title(p) for p in ({other.pid}, 0, {other.pid})])"],
                                  capture_output=True, encoding="utf-8", cwd=Path(watch.__file__).parent.parent, creationflags=hidden)
            other.stdin.write(b"\n")
        self.assertEqual((read.stdout.strip(), read.stderr), ("['✳ Tea é', '', '✳ Tea é']", ""))


class Waiting(unittest.TestCase):
    def watcher(self, code, seconds=.4):
        run = subprocess.Popen([sys.executable, "-c", f"import time, sys; time.sleep({seconds}); sys.exit({code})"])
        self.addCleanup(run.wait)
        w = watch.Watcher(long=0)
        w.running[run.pid] = desktop.open_process(run.pid), ["make"], 0, 7
        return w

    def test_wakes_as_soon_as_a_command_ends(self):
        for code, want in ((0, "done in"), (3, "failed after")):
            w, start = self.watcher(code), time.perf_counter()
            self.assertEqual(w.poll(look=False), [])
            w.wait(20)
            self.assertLess(time.perf_counter() - start, 10)
            (message,) = w.poll(look=False)
            self.assertTrue(message.detail.startswith(want) and message.window == 7)
            self.assertEqual(w.running, {})

    def test_says_nothing_of_one_you_stopped(self):
        w = self.watcher(130, 0)
        w.wait(20)
        self.assertEqual(w.poll(look=False), [])

    def test_apps_are_not_commands(self):
        w = self.watcher(0, 0)
        (pid,) = w.running
        with mock.patch.object(watch, "commands", return_value=[]), mock.patch.object(desktop, "windows_by_process", return_value={pid: [1]}), \
                mock.patch.object(desktop, "has_ended", return_value=False):  # still running
            w.poll()
        self.assertIsNone(w.running[pid][1])
        w.wait(0)


class Machine(unittest.TestCase):
    def test_the_battery_only_counts_when_unplugged(self):
        for plugged, percent, want in ((0, 15, 15), (1, 15, None), (0, 255, None)):  # 255 means there is none
            def status(out):
                out._obj.plugged, out._obj.percent = plugged, percent
                return True
            with mock.patch.object(programs, "kernel32", mock.Mock(GetSystemPowerStatus=status)):
                self.assertEqual(desktop.battery(), want)

    def test_reads_this_machine(self):
        load = pc.Load()
        load.update(1)
        time.sleep(.1)
        load.update(1)
        self.assertTrue(0 <= load.level <= 100)
        self.assertIn(type(desktop.battery()), (int, type(None)))
        self.assertTrue(pc.busiest(.2))

    def test_finds_the_folder_even_if_windows_does_not_say(self):
        self.assertTrue(win32.downloads_folder().is_absolute())
        with mock.patch.object(win32.winreg, "OpenKey", side_effect=FileNotFoundError):
            self.assertEqual(win32.downloads_folder(), Path.home() / "Downloads")
        self.assertEqual(downloads.Downloads("C:/no/such/folder").poll(), [])


class Files(unittest.TestCase):
    def test_a_real_drop_reaches_a_tk_widget(self):
        root, got = tk.Tk(), []
        root.geometry("50x50+-9000+-9000")
        label = tk.Label(root, text="x")
        label.pack()
        root.update()
        files.accept_files(label, got.append)
        paths = ["C:\\a b.txt", "C:\\é\\猫.png"]
        for hwnd in (label.winfo_id(), int(root.wm_frame(), 16)):
            win32.user32.PostMessageW(hwnd, files.WM_DROPFILES, files._bundle(paths), 0)
        for _ in range(300):  # and plenty of ordinary messages go through the hook too
            root.geometry(f"{50 + _ % 9}x50")
            root.update()
        root.destroy()
        self.assertEqual(got, [paths, paths])

    def test_copies_like_explorer_does(self):
        with mock.patch.object(files, "user32") as user32:  # so as not to touch the user's clipboard
            user32.OpenClipboard.side_effect = True, False  # the second time, something else is using it
            files.copy_files([__file__, "C:\\é.txt"], 5)
            files.copy_files([__file__], 5)
        self.assertEqual([c[0] for c in user32.mock_calls],
                         ["OpenClipboard", "EmptyClipboard", "SetClipboardData", "CloseClipboard", "OpenClipboard"])
        kind, block = user32.SetClipboardData.call_args[0]
        self.assertEqual((kind, files._names(block)), (files.CF_HDROP, [__file__, "C:\\é.txt"]))
        files.shell32.DragFinish(block)

    def test_shows_a_file_in_its_folder(self):
        with mock.patch.object(files.subprocess, "Popen") as run:
            files.reveal("C:\\a b.txt")
        run.assert_called_once_with('explorer /select,"C:\\a b.txt"')

    def test_opens_a_file(self):
        with mock.patch.object(files.os, "startfile") as start:
            files.open_file("C:\\a b.txt")
        start.assert_called_once_with("C:\\a b.txt")

    def test_a_drag_says_whether_someone_took_the_files(self):
        def drag(result, effect):
            def do(hwnd, data, source, allowed, out):
                self.assertTrue(data)
                out._obj.value = effect
                return result
            return do
        dropped, cancelled = 0x40100, 0x40101
        for result, effect, want in ((dropped, 2, True), (dropped, 0, False), (cancelled, 0, False)):
            with mock.patch.object(files.shell32, "SHDoDragDrop", side_effect=drag(result, effect)):
                self.assertEqual(files.drag_out([__file__], 0), want)
        with mock.patch.object(files.shell32, "SHDoDragDrop") as never:
            self.assertFalse(files.drag_out(["C:\\no\\such\\file"], 0))
        never.assert_not_called()


class Real(unittest.TestCase):
    """What Windows says about a window of our own, off the screen."""

    def setUp(self):
        self.root = root = tk.Tk()
        self.addCleanup(root.destroy)
        root.title("deskcat test")
        root.geometry("300x200+-9000+-9000")
        root.update()
        self.hwnd = int(root.wm_frame(), 16)

    def listed(self):
        return {h: solid for h, _, solid in win32.open_windows(())}

    def test_finds_it_unless_hidden_or_ignored(self):
        self.assertIs(self.listed().get(self.hwnd), True)
        self.assertNotIn(self.hwnd, [h for h, *_ in win32.open_windows({self.hwnd})])
        for visible in (False, True):
            win32.set_visible(self.hwnd, visible)
            self.assertEqual(self.hwnd in self.listed(), visible)

    def test_measures_it(self):
        l, t, r, b = win32.frame(self.hwnd)
        self.assertTrue(l < r and t < b and l < -8000)
        self.assertAlmostEqual(win32.minimize_button(self.hwnd, 1), r - 115)
        style = win32.user32.GetWindowLongPtrW(self.hwnd, win32.GWL_STYLE)
        win32.user32.SetWindowLongPtrW(self.hwnd, win32.GWL_STYLE, style & ~win32.WS_MINIMIZEBOX)
        self.assertIsNone(win32.minimize_button(self.hwnd, 1))
        self.assertIsNone(win32.frame(0))
        self.assertIsNone(win32._rect(0))

    def test_overlays_are_nothing_to_stand_on(self):
        win32.make_overlay(self.hwnd)
        self.assertIs(self.listed()[self.hwnd], False)
        win32.raise_above_taskbar(self.hwnd)
        self.assertTrue(win32.user32.GetWindowLongPtrW(self.hwnd, win32.GWL_EXSTYLE) & 8)  # topmost
        win32.make_overlay(self.hwnd, click_through=True)
        self.assertNotIn(self.hwnd, self.listed())

    def test_minimises_it(self):
        win32.minimize(self.hwnd)
        for _ in range(100):
            self.root.update()
            if win32.user32.IsIconic(self.hwnd):
                break
            time.sleep(.01)
        self.assertTrue(win32.user32.IsIconic(self.hwnd))
        self.assertNotIn(self.hwnd, self.listed())

    def test_reads_its_title(self):
        self.root.title("Tea é")
        self.assertEqual((desktop.title(self.hwnd), desktop.title(0)), ("Tea é", ""))

    def test_reads_the_desktop(self):
        rows = win32.screen_pixels(0, 0, 6, 4)
        self.assertEqual((len(rows), {len(r) for r in rows}), (4, {6}))
        self.assertTrue(all(0 <= v < 256 for r in rows for p in r for v in p))
        self.assertGreaterEqual(win32.idle_seconds(), 0)
        self.assertEqual([type(v) for v in win32.cursor()], [int, int])
        self.assertIn(files.mouse_down(), (True, False))

    def test_icons_are_on_the_taskbar(self):
        got = []

        def look():  # on a thread, as the app does
            bar = uia.Taskbar()
            got.append((bar.icons(win32.taskbar()), bar.icons(0)))
        thread = threading.Thread(target=look)
        thread.start()
        thread.join()
        icons, none = got[0]
        self.assertEqual(none, [])
        self.assertEqual(icons, sorted(icons))
        for l, t, r, b in icons:  # there may be none, on a machine without this kind of taskbar
            self.assertTrue(l < r and t < b)


class FocusBack(unittest.TestCase):
    def test_brings_up_only_what_is_still_there(self):
        for there, visible, small, calls in ((False, True, False, []), (True, False, False, []),
                                             (True, True, False, ["SetForegroundWindow"]),
                                             (True, True, True, ["ShowWindowAsync", "SetForegroundWindow"])):
            with mock.patch.object(win32, "user32") as user32:
                user32.IsWindow.return_value, user32.IsWindowVisible.return_value, user32.IsIconic.return_value = there, visible, small
                win32.bring_up(5)
            self.assertEqual([c[0] for c in user32.mock_calls if not c[0].startswith("Is")], calls)

    def test_leaves_the_focus_alone_if_the_user_moved_on(self):
        for front, before, given in ((5, 9, True), (7, 9, False), (5, None, False)):
            with mock.patch.object(win32, "user32") as user32:
                user32.GetForegroundWindow.return_value = front
                win32.return_focus(5, before)
            self.assertEqual(user32.SetForegroundWindow.called, given)


class Alone(unittest.TestCase):
    def test_a_second_cat_is_noticed(self):
        make = win32.kernel32.CreateMutexW  # with another name, as a cat may well be out
        with mock.patch.object(win32.kernel32, "CreateMutexW", lambda a, b, name: make(a, b, f"{name}-test-{os.getpid()}")):
            first = win32.claim_single_instance()
            self.assertTrue(first)
            self.assertIsNone(win32.claim_single_instance())
            with mock.patch.object(win32, "INSTANCE", f"{win32.INSTANCE}-test-{os.getpid()}"):
                self.assertTrue(win32.already_running())
            with mock.patch.object(win32, "INSTANCE", "no such cat"):
                self.assertFalse(win32.already_running())
        win32.kernel32.CloseHandle(ctypes.c_void_p(first))

    def test_what_she_starts_ends_with_her(self):
        out = subprocess.run([sys.executable, "-c", "import subprocess, sys; from deskcat.desktop import win32\n"
                              "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n"
                              "print(p.pid, win32.tie(p), win32.tie(p), flush=True); import os; os._exit(1)"],
                             capture_output=True, text=True, cwd=Path(__file__).parent.parent)
        pid, tied, _ = out.stdout.split()
        self.assertEqual(tied, "True", out.stderr)
        for _ in range(100):
            if int(pid) not in desktop.processes():
                return
            time.sleep(.05)
        self.fail("it is still running")


if __name__ == "__main__":
    unittest.main()
