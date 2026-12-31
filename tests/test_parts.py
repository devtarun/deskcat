"""Parts of the app that can be tried on any system, without opening a window."""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from deskcat import app, claude_hook, desktop, downloads, inbox, pc, toy, watch


class Pause(unittest.TestCase):
    def check(self, pose="sit", doing="sit", cursor=(0, 0), down=False, **ball):
        a = app.App.__new__(app.App)
        a.settings, a.zoom, a.dangle = {"size": "Medium"}, 0, mock.Mock(still=True)
        a.cat = mock.Mock(_pose=pose, doing=doing, x=1000, y=1000, particles=[])
        a.ball = mock.Mock(**{"vx": 0, "vy": 0, "held": False, **ball})
        with mock.patch.object(app.desktop, "mouse_down", return_value=down):
            return a._pause(cursor)

    def test_only_slows_down_when_nothing_is_going_on(self):
        self.assertEqual((self.check(), self.check("loaf"), self.check("den", "focus")), (80, 80, 100))
        for busy in ({"pose": "walk"}, {"cursor": (1050, 950)}, {"down": True}, {"vx": 5}, {"held": True}):
            self.assertEqual(self.check(**busy), 33, busy)


class Ledges(unittest.TestCase):
    def check(self, *windows, bottoms=False):
        return [(l.window, l.left, l.right, l.y) for l in desktop.ledges(windows, (0, 100, 1920, 900), 150, 950)
                if (l.window < 0) == bottoms]

    def test_only_uncovered_reachable_edges_count(self):
        back = (2, (200, 300, 1200, 800), True)
        self.assertEqual(self.check(back), [(2, 200, 1200, 300)])
        self.assertEqual(self.check((1, (500, 200, 800, 600), False), back), [(2, 200, 500, 300), (2, 800, 1200, 300)])
        self.assertEqual(self.check((1, (100, 200, 1300, 600), False), back), [])
        self.assertEqual(self.check((1, (300, 200, 1100, 600), False), back), [])  # slivers
        self.assertEqual(self.check((1, (500, 301, 800, 600), False), back), [(2, 200, 1200, 300)])
        self.assertEqual(self.check((1, (0, 0, 1920, 900), True)), [])  # maximised
        self.assertEqual(self.check((1, (-300, 400, 400, 700), True)), [(1, 0, 400, 400)])


    def test_bottom_edges_count_too(self):
        back = (2, (200, 300, 1200, 800), True)
        self.assertEqual(self.check(back, bottoms=True), [(-2, 200, 1200, 800)])
        over = (1, (500, 600, 800, 940), True)
        self.assertEqual(self.check(over, back, bottoms=True), [(-1, 500, 800, 940), (-2, 200, 500, 800), (-2, 800, 1200, 800)])
        flush = (1, (500, 800, 800, 940), False)  # starts right below the edge, so hides none of it
        self.assertEqual(self.check(flush, back, bottoms=True), [(-2, 200, 1200, 800)])
        self.assertEqual(self.check((1, (0, 0, 1920, 1000), True), bottoms=True), [])  # on the taskbar already


class Prank(unittest.TestCase):
    def test_never_minimises_the_window_you_are_busy_in(self):
        for focused, idle, granted in ((5, 0, False), (5, 3, True), (6, 0, True)):
            a = mock.Mock()
            a.cat.wants = 5
            with mock.patch.object(desktop, "focused", return_value=focused), mock.patch.object(desktop, "minimize") as minimize, \
                    mock.patch.object(desktop, "idle_seconds", return_value=idle):
                app.App._prank(a, 5)
            self.assertEqual((minimize.called, a.cat.wants is None), (granted, granted))


class ToyPicture(unittest.TestCase):
    def test_lifts_the_icon_off_its_background(self):
        plain, red = (20, 40, 44), (220, 30, 30)
        rows = [[red if 8 <= x < 22 and 5 <= y < 20 else plain for x in range(30)] for y in range(26)]
        background, icon = toy.split(rows)
        self.assertEqual((len(background), len(icon)), (30 * 26, 14 * 15))
        self.assertEqual((set(background.values()), set(icon.values())), ({"#14282c"}, {"#dc1e1e"}))
        self.assertIsNone(toy.split([[plain] * 30] * 26))


class Settings(unittest.TestCase):
    def test_bad_settings_fall_back_to_defaults(self):
        default = {"coat": "Ginger", "size": "Medium", "climb": True, "prank": True, "icons": True, "furniture": True, "messages": True, "downloads": True, "folder": None, "name": "", "helper": None, "server": None, "mood": True, "thirst": True, "breaks": True, "answer": False, "allow": False, "allow_codex": False,
                   "stash": [], "glass": [3, 0], "reminders": [], "focus": None,
                   "tree": None, "spots": {"house": .8, "tree": .92}}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(app, "HOME", Path(d)), \
                mock.patch.object(desktop, "CAN", desktop.EVERYTHING):
            self.assertEqual(app.load_settings(), default)
            for text, want in (("{oops", default), ("[1]", default), ('{"coat": "Plaid", "size": []}', default),
                               (json.dumps({"spots": {"house": 7, "tree": "x"}}), {**default, "spots": {"house": 1, "tree": .92}}),
                               (json.dumps({"stash": [["a", "b"], [5], "c", []], "glass": [9, 7]}), {**default, "stash": [["a", "b"]], "glass": [3, 7]}),
                               (json.dumps({"reminders": [[5, "x"], [6, 7]], "focus": [1, 2]}), {**default, "reminders": [[5, "x"]], "focus": [1, 2]}),
                               (json.dumps({"name": " Miso "}), {**default, "name": "Miso"}), (json.dumps({"name": 5}), default),
                               (json.dumps({"reminders": 5, "focus": [2]}), default),
                               (json.dumps({"coat": "Black"}), {**default, "coat": "Black"})):
                (Path(d) / "config.json").write_text(text, "utf-8")
                self.assertEqual(app.load_settings(), want)
            with mock.patch.object(desktop, "CAN", {"mood"}):  # so nothing tries what this system can't do
                got = app.load_settings()
            self.assertEqual({k for k in got if got[k] != want[k]}, {"climb", "prank", "icons"})


class Commands(unittest.TestCase):
    def setUp(self):
        self.enterContext(mock.patch.object(desktop, "OPTIONS", ("-", "/")))  # as on Windows, whose commands most of these are

    def find(self, tree, words):
        return watch.commands({p: (parent, exe) for p, (parent, exe) in tree.items()}, words.get)

    def test_finds_what_was_typed_and_nothing_else(self):
        tree = {1: (0, "WindowsTerminal.exe"), 2: (1, "powershell.exe"), 3: (2, "node.exe"), 4: (3, "node.exe"),
                5: (2, "claude.exe"), 6: (5, "bash.exe"), 7: (6, "cargo.exe"),  # what Claude runs is its business
                8: (0, "Code.exe"), 9: (8, "cmd.exe"), 10: (9, "eslint.exe"),  # an editor's own chores
                11: (2, "bash.exe"), 12: (11, "make.exe"), 13: (99, "orphan.exe")}
        words = {2: ["powershell"], 9: ["cmd.exe", "/d", "/c", "eslint"], 6: ["bash", "-c", "x"], 11: ["bash"]}
        self.assertEqual(self.find(tree, words), [3, 12])

    def test_finds_the_window_a_command_was_typed_in(self):
        tree = {1: (9, "WindowsTerminal.exe"), 2: (1, "powershell.exe"), 3: (2, "claude.exe"), 4: (9, "powershell.exe"),
                5: (8, "python.exe"), 9: (0, "explorer.exe"), 6: (9, "chrome.exe")}
        windows = {1: [11, 12], 9: [90], 6: [60]}

        def find(pid, front):
            with mock.patch.object(desktop, "focused", return_value=front), mock.patch.object(desktop, "has_title", return_value=True), \
                    mock.patch.object(desktop, "windows_by_process", return_value=windows):
                return watch.window_of(pid, tree)
        self.assertEqual((find(3, 12), find(3, 60)), (12, 11))  # the one in use, or else the frontmost
        self.assertEqual((find(4, 12), find(4, 60)), (12, None))  # opened from the Start menu
        self.assertIsNone(find(5, 12))  # nobody typed that

    def test_finds_the_window_of_an_agent_that_works_in_the_background(self):
        tree = {10: (999, "codex.exe"), 11: (10, "powershell.exe"), 12: (11, "python.exe"),  # a hook of the one in the background
                20: (1, "WindowsTerminal.exe"), 21: (20, "codex.exe"), 30: (999, "claude.exe"), 31: (30, "python.exe")}
        windows = {20: [7, 8], 40: [9], 50: [5]}

        def find(pid, front):
            with mock.patch.object(desktop, "focused", return_value=front), mock.patch.object(desktop, "has_title", return_value=True), \
                    mock.patch.object(desktop, "windows_by_process", return_value=windows):
                return watch.window_of(pid, tree)
        self.assertEqual((find(12, 8), find(12, 5)), (8, 7))
        tree[41], tree[40] = (40, "codex.exe"), (1, "ChatGPT.exe")
        self.assertEqual((find(12, 9), find(12, 8), find(12, 5)), (9, 8, None))  # two of them, and the user is in neither
        self.assertIsNone(find(31, 8))  # others are below their terminal, or in none

    def test_tells_the_tabs_of_a_terminal_apart(self):
        tree = {20: (1, "WindowsTerminal.exe"), 21: (20, "pwsh.exe"), 22: (21, "claude.exe"), 23: (20, "claude.exe"), 24: (20, "codex.exe"),
                10: (999, "codex.exe"), 30: (2, "explorer.exe"), 31: (30, "claude.exe"), 32: (30, "claude.exe"), 40: (1, "Code.exe"), 41: (40, "claude.exe")}
        titles = {21: "", 22: "✳ Fix the login", 23: "◑ Write tests", 24: "codex", 31: "Claude Code", 32: "C:\\apps\\claude.exe", 41: "✳ Fix the login"}

        def shown(pid, title, window=7):
            with mock.patch.object(desktop, "has_title", return_value=True), mock.patch.object(desktop, "windows_by_process", return_value={20: [7, 8], 40: [9]}), \
                    mock.patch.object(desktop, "title", return_value=title), mock.patch.object(desktop, "console_title", titles.get):
                is_shown = watch.tab(pid, window, tree)
                return is_shown and is_shown()
        self.assertEqual([shown(p, "◐ Fix the login") for p in (22, 23, 31)], [True, False, False])  # the sign in front turns, and may be behind
        self.assertTrue(shown(23, "Administrator: ◑ Write tests"))
        self.assertTrue(shown(21, "x") and shown(22, "") and shown(32, "x"))  # no telling
        self.assertEqual((shown(10, "codex"), shown(10, "Write tests")), (True, False))  # the one in the background works for the one in there
        tree[25] = (20, "codex.exe")
        self.assertIsNone(shown(10, "codex"))  # for which of the two?
        self.assertEqual((shown(41, "x", 9), shown(22, "x", 99), shown(5, "x")), (None, None, None))  # an editor calls its window something else

    def test_judges_commands(self):
        for line, want in (("cargo build", 1), ("node npm-cli.js test", 1), ("python train.py", 1), ("python", 0),
                           ("npm run dev", 0), ("node npm-cli.js start", 0), ("tsc --watch", 0), ("vim a", 0),
                           ("python -m http.server", 0), ("docker build .", 1), ("pytest tests/test_server_x.py", 1)):
            self.assertEqual(watch.worth_reporting(line.split()), bool(want), line)

    def test_labels_are_short_and_keep_secrets_out(self):
        for args, want in ((["C:\\n\\node.exe", "C:\\n\\npm-cli.js", "run", "build"], "npm run build"),
                           (["python.exe", "-m", "pytest", "-k", "x"], "pytest"),
                           (["curl", "-H", "Authorization: hunter2", "http://x"], "curl"),
                           (["mysqldump", "PASSWORD=hunter2", "db"], "mysqldump"),
                           (["git", "clone", "https://me:hunter2@x.com/y"], "git clone")):
            self.assertEqual(watch.label(args), want)

    def test_commands_as_typed_on_linux(self):
        with mock.patch.object(desktop, "OPTIONS", ("-",)):
            for line, want in (("sudo apt upgrade", 1), ("sudo -u bob make", 1), ("sudo -i", 0), ("sudo vim /etc/hosts", 0), ("sudo", 0), ("/usr/bin/npm run dev", 0),
                               ("npm run build", 1), ("build.sh --fast", 1), ("tmux", 0), ("/usr/bin/codex", 0), ("tail -f x", 0)):
                self.assertEqual(watch.worth_reporting(line.split()), bool(want), line)
            for line, want in (("python3 /home/me/train.py --key x", "python3 train.py"), ("./build.sh all", "build.sh all"), ("sudo apt upgrade -y", "sudo apt upgrade")):
                self.assertEqual(watch.label(line.split()), want)
            for line, want in (("-bash", 1), ("bash --posix", 1), ("bash --init-file /usr/share/code/x.sh", 1), ("zsh -il", 1),
                               ("bash /home/me/x.sh", 0), ("bash -lc x", 0), ("sh -c x", 0), ("bash -ec x", 0)):
                self.assertEqual(watch.is_typed_into(line.split()), bool(want), line)

    def test_an_ending_nobody_was_told_about(self):
        for code, want in ((None, ["make", "ended after 50s", True]), (141, None), (0, ["make", "done in 50s", True])):
            with mock.patch.object(desktop, "outcome", return_value=(code, 50)):
                message = watch.Watcher()._report(None, ["make"], None)
            self.assertEqual(message and [message.title, message.detail, message.ok], want)

    def test_just_sleeps_when_there_is_nothing_to_wait_for(self):
        with mock.patch.object(watch.time, "sleep") as sleep:
            watch.Watcher().wait(.5)
        sleep.assert_called_once_with(.5)


class Download(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_tells_finished_from_cancelled(self):
        d = downloads.Downloads(self.home, long=0)
        a, b, c = (self.home / n for n in ("film.mp4.crdownload", "Unconfirmed 42.crdownload", "gone.zip.crdownload"))
        for path in (a, b, c):
            path.write_text(path.name)
        self.assertEqual(d.poll(), [])
        a.rename(self.home / "film.mp4")
        b.rename(self.home / "report.pdf")  # nothing in the old name gave this away
        c.unlink()
        (self.home / "other.txt").write_text("not a download")
        got = d.poll()
        self.assertEqual({(m.title, Path(m.file).name) for m in got}, {("film.mp4",) * 2, ("report.pdf",) * 2})
        self.assertEqual(d.poll(), [])

    def test_every_kind_of_unfinished_file(self):
        with mock.patch.object(downloads, "PARTIAL", (".crdownload", ".part")):
            d = downloads.Downloads(self.home, long=0)
            (self.home / "film.mp4").write_text("")  # Firefox keeps the place like this
            (self.home / "film.aBc1.mp4.part").write_text("x")
            self.assertEqual(d.poll(), [])
            (self.home / "film.aBc1.mp4.part").replace(self.home / "film.mp4")
            self.assertEqual([m.title for m in d.poll()], ["film.mp4"])

    def test_keeps_quiet_about_quick_ones(self):
        d, path = downloads.Downloads(self.home), self.home / "a.txt.crdownload"
        path.write_text("a")
        d.poll()
        path.rename(self.home / "a.txt")
        self.assertEqual(d.poll(), [])
        self.assertEqual(downloads.Downloads(self.home / "missing").poll(), [])
        self.assertEqual(len(downloads.short("x" * 90 + ".tar.gz")), 40)


class Fed(unittest.TestCase):
    def test_the_menu_fills_an_empty_bowl_but_not_the_users_glass(self):
        a = app.App.__new__(app.App)
        a.cat, a.bowls = mock.Mock(), {"food": app.Bowl(0, 0), "water": app.Bowl(0, 0)}
        a.bowls["water"].yours = True
        a._feed("food")
        a._feed("water")
        self.assertEqual((a.bowls["food"].level, a.bowls["water"].level), (3, 0))
        self.assertEqual(a.cat.dine.mock_calls, [mock.call("food"), mock.call("water")])


class ChosenFolder(unittest.TestCase):
    def test_choosing_a_folder_to_watch(self):
        a = app.App.__new__(app.App)
        a.settings, a.root, a.hwnd = {"folder": None}, None, 0
        usual, films = desktop.downloads_folder(), str(Path("/films"))
        self.assertEqual(a._folder(), usual)
        with mock.patch.object(a, "_save"), mock.patch.object(a, "_resize"), mock.patch.object(desktop, "return_focus"), \
                mock.patch.object(app.filedialog, "askdirectory") as ask:
            for answer, want in (("/films", films), ("", films), (usual.as_posix(), None)):  # "" is Cancel
                ask.return_value = answer
                a._choose_folder()
                self.assertEqual((a.settings["folder"], a.menu_open), (want, False))


class Clicked(unittest.TestCase):
    def test_a_click_opens_what_the_message_is_about_and_dismisses_it(self):
        a = app.App.__new__(app.App)
        a.settings, a.cat = {"focus": None, "reminders": []}, mock.Mock(thought=None)
        a.mail = [inbox.Message("a", "b", window=5), inbox.Message("c", "d", file=__file__),
                  inbox.Message("e", "f", file="gone"), inbox.Message("g", "h", window=6)]
        with mock.patch.object(desktop, "bring_up") as up, mock.patch.object(desktop, "reveal") as reveal:
            for _ in range(3):
                a._open_message()
            a._dismiss()
        self.assertEqual((up.mock_calls, reveal.mock_calls, a.mail), ([mock.call(5)], [mock.call(__file__)], []))


class Mail(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_post_then_collect_once(self):
        inbox.post("a", "b", False, self.home)
        (self.home / "inbox" / "0.json").write_text("junk")
        got = inbox.collect(self.home)
        self.assertEqual([(m.title, m.detail, m.ok) for m in got], [("a", "b", False)])
        self.assertEqual(inbox.collect(self.home), [])

    def test_the_hook_runs_by_itself_and_never_complains(self):
        env = {**os.environ, "APPDATA": str(self.home)}

        def hook(text):
            run = subprocess.run([sys.executable, claude_hook.__file__], input=text, capture_output=True, text=True, env=env)
            self.assertEqual((run.returncode, run.stdout, run.stderr), (0, "", ""))
        started = self.home / "deskcat" / "claude" / "ab"
        hook(json.dumps({"hook_event_name": "UserPromptSubmit", "session_id": "ab"}))
        self.assertTrue(started.exists())
        started.write_text("1000 what")  # long ago, and mangled
        hook(json.dumps({"hook_event_name": "Stop", "session_id": "ab", "cwd": "/work/app"}))
        hook("junk")
        (message,) = inbox.collect(self.home / "deskcat")
        self.assertEqual((message.title, message.window), ("Claude: app", None))

    def test_a_message_that_can_not_be_deleted_is_no_disaster(self):
        inbox.post("a", "b", home=self.home)
        with mock.patch.object(Path, "unlink", side_effect=PermissionError):
            self.assertEqual(len(inbox.collect(self.home)), 1)

    def test_claude_reports_long_answers_and_questions(self):
        def event(kind, now):
            claude_hook.handle({"hook_event_name": kind, "session_id": "ab-1/..", "cwd": "/work/app"}, self.home, now)
        event("UserPromptSubmit", 100)
        event("Stop", 110)
        event("Stop", 900)
        self.assertEqual(inbox.collect(self.home), [])
        with mock.patch.object(claude_hook, "window_of", return_value=77):
            event("UserPromptSubmit", 1000)
        event("Notification", 1010)
        event("Stop", 1095)
        self.assertEqual([(m.detail, m.window) for m in inbox.collect(self.home)],
                         [("needs your permission", 77), ("finished in 1m 35s", 77)])

    def test_not_finished_as_well_when_the_agent_just_said_something(self):
        def event(kind, now, session="a", tool=claude_hook.SAY):
            claude_hook.handle({"hook_event_name": kind, "session_id": session, "cwd": "/work/app", "tool_name": tool}, self.home, now)

        def told():
            return [m.detail for m in inbox.collect(self.home) if not m.claims]
        for said, tool, session, expected in ((1090, claude_hook.SAY, "a", []), (1010, claude_hook.SAY, "a", ["finished in 1m 40s"]),
                                              (1090, "mcp__deskcat__do", "a", ["finished in 1m 40s"]), (1090, claude_hook.SAY, "b", ["finished in 1m 40s"])):
            event("UserPromptSubmit", 1000)
            event("PostToolUse", said, session, tool)
            event("Stop", 1100)
            self.assertEqual(told(), expected, (said, tool, session))
        event("UserPromptSubmit", 1000)
        event("PostToolUse", 1090)
        event("Notification", 1095)
        event("UserPromptSubmit", 1100)  # a new turn forgets what was said in the last
        event("Stop", 1140)
        self.assertEqual(told(), ["needs your permission", "finished in 40s"])

    def test_messages_say_which_session_they_are_from(self):
        for agent in (claude_hook.CLAUDE, claude_hook.CODEX):
            for kind, now, more in (("UserPromptSubmit", 1000, {}), ("PermissionRequest" if agent is claude_hook.CODEX else "Notification", 1005, {}),
                                    ("PostToolUse", 1010, {"tool_name": claude_hook.SAY, "tool_input": {"title": " Tests "}}), ("Stop", 1100, {})):
                claude_hook.handle({"hook_event_name": kind, "session_id": "ab", "cwd": "/work/app", **more}, self.home, now, agent)
            got = inbox.collect(self.home)
            self.assertEqual([m.claims for m in got], [None, "Tests", None])
            self.assertEqual({m.origin for m in got}, {f"{agent.name} ab"})

    def test_the_exe_can_be_connected_too(self):
        path = self.home / "settings.json"
        with mock.patch.object(sys, "frozen", True, create=True), mock.patch.object(sys, "executable", str(Path("/my apps/deskcat-1.0.exe"))), \
                mock.patch.object(claude_hook, "EXE", self.home / "none"):
            claude_hook.set_installed(True, path)
        hook = json.loads(path.read_text("utf-8"))["hooks"]["Stop"][0]["hooks"][0]
        self.assertEqual((hook["command"], hook["async"]), ('"/my apps/deskcat-1.0.exe" hook', True))
        ask, = json.loads(path.read_text("utf-8"))["hooks"]["PermissionRequest"]
        self.assertEqual((ask["matcher"], ask["hooks"][0]["timeout"], "async" in ask["hooks"][0]), ("AskUserQuestion|Bash|PowerShell", claude_hook.PATIENCE, False))  # its answer is waited for
        self.assertTrue(claude_hook.installed(path))
        for program, ours in (("/home/me/.local/share/deskcat/deskcat", True), ("/tmp/deskcat-linux", True), ("/usr/bin/other", False), ("/opt/deskcat/deskcat.sh", False)):
            self.assertEqual(claude_hook._is_ours({"hooks": [{"command": f'"{program}" hook codex'}]}), ours, program)
        codex = self.home / "hooks.json"
        with mock.patch.object(sys, "frozen", True, create=True), mock.patch.object(sys, "executable", "/my apps/deskcat.exe"), \
                mock.patch.object(claude_hook, "EXE", self.home / "none"), mock.patch.object(claude_hook, "HOME", self.home):
            powershell = claude_hook.CODEX._replace(call="& ")  # as on Windows
            claude_hook.set_installed(True, codex, powershell)
            plain, = json.loads(codex.read_text("utf-8"))["hooks"]["PermissionRequest"][0]["hooks"]
            (self.home / "config.json").write_text('{"allow_codex": true}')
            claude_hook.set_installed(True, codex, powershell)
            (waits,), = (e["hooks"] for e in json.loads(codex.read_text("utf-8"))["hooks"]["PermissionRequest"])
        self.assertEqual((plain["command"][-10:], plain["timeout"], plain["async"]), ("| Out-Null", 10, True))  # Codex would be kept waiting for nothing
        self.assertEqual((waits["command"][-12:], waits["timeout"], "async" in waits), ("| Out-String", claude_hook.PATIENCE, False))
        self.assertRegex(json.loads(codex.read_text("utf-8"))["hooks"]["Stop"][0]["hooks"][0]["command"], r'^& ".*deskcat\.exe" hook codex \| Out-Null$')
        claude_hook.set_installed(False, codex, claude_hook.CODEX)
        self.assertEqual(json.loads(codex.read_text("utf-8")), {})
        claude_hook.set_installed(True, path)  # now from Python: it takes the other's place
        (entry,) = json.loads(path.read_text("utf-8"))["hooks"]["Stop"]
        self.assertNotIn("async", entry["hooks"][0])
        claude_hook.set_installed(False, path)
        self.assertNotIn("hooks", json.loads(path.read_text("utf-8")))

    def test_codex_reports_too(self):
        path = self.home / "hooks.json"
        claude_hook.set_installed(True, path, claude_hook.CODEX)
        hooks = json.loads(path.read_text("utf-8"))["hooks"]
        self.assertEqual(set(hooks), {"UserPromptSubmit", "Stop", "PermissionRequest", "PostToolUse"})
        self.assertEqual(hooks["PostToolUse"][0]["matcher"], claude_hook.SAY)
        self.assertTrue(hooks["Stop"][0]["hooks"][0]["command"].endswith('claude_hook.py" codex'))
        line = hooks["Stop"][0]["hooks"][0]["command"]
        run = subprocess.run(["powershell", "-NoProfile", "-Command", line] if os.name == "nt" else line, shell=os.name != "nt", input=json.dumps(
            {"hook_event_name": "PermissionRequest", "session_id": "x", "cwd": "/work/app"}), capture_output=True, text=True, env={**os.environ, "APPDATA": str(self.home)})
        self.assertEqual((run.returncode, run.stdout, run.stderr), (0, "", ""))
        (message,) = inbox.collect(self.home / "deskcat")
        self.assertEqual((message.title, message.detail), ("Codex: app", "needs your permission"))
        claude_hook.set_installed(False, path, claude_hook.CODEX)
        self.assertEqual(json.loads(path.read_text("utf-8")), {})

    def test_claude_settings_survive_connecting_and_disconnecting(self):
        path = self.home / "settings.json"
        mine = {"model": "é", "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "mine"}]}]}}
        path.write_text(json.dumps(mine), "utf-8")
        for _ in range(2):
            claude_hook.set_installed(True, path)
        self.assertTrue(claude_hook.installed(path))
        self.assertEqual(len(json.loads(path.read_text("utf-8"))["hooks"]["Stop"]), 2)
        claude_hook.set_installed(False, path)
        self.assertEqual(json.loads(path.read_text("utf-8")), mine)
        path.write_text("{broken")
        self.assertRaises(ValueError, claude_hook.set_installed, True, path)
        self.assertFalse(claude_hook.installed(path))
        self.assertEqual(path.read_text(), "{broken")


class Pc(unittest.TestCase):
    def test_only_lasting_load_is_hot(self):
        load = pc.Load()
        for percent, seconds, hot in ((10, 60, False), (100, 10, False), (10, 60, False), (100, 60, True),
                                      (75, 100, True), (30, 60, False)):
            for _ in range(seconds // 2):
                load.feel(percent, 2)
            self.assertEqual(load.hot, hot, (percent, load.level))


class Stash(unittest.TestCase):
    def app(self, *stash):
        a = app.App.__new__(app.App)
        a.settings, a.mail, a.cat, a.shelf = {"stash": list(stash)}, [], mock.Mock(), mock.Mock(open=False)
        a._set = a.settings.__setitem__
        return a

    def test_keeps_what_is_dropped_together_together(self):
        a = self.app()
        for paths in (["a", "b"], ["c"], ["a", "b"], []):
            a._receive(paths)
        self.assertEqual(a.settings["stash"], [["c"], ["a", "b"]])
        a._taken(["a", "c"])
        self.assertEqual(a.settings["stash"], [["b"]])

    def test_says_so_when_full_instead_of_losing_something(self):
        full = [[str(i)] for i in range(app.MOST)]
        a = self.app(*full)
        a._receive(["new"])
        self.assertEqual((a.settings["stash"], len(a.mail)), (full, 1))
        a.cat.keep.assert_not_called()


class Time(unittest.TestCase):
    def app(self, **settings):
        a = app.App.__new__(app.App)
        a.settings = {"reminders": [], "focus": None, "breaks": True, **settings}
        a.mail, a.cat, a.stage, a.idle = [], mock.Mock(thought=None), (None, 0), 0
        a._set = a.settings.__setitem__
        return a

    def test_a_reminder_is_kept_until_it_is_seen(self):
        a = self.app(reminders=[[1000, "Tea"], [9e9, "Later"]])
        a._keep_time(999)
        self.assertIsNone(a._mail())
        for now in (1000, 1001, 5000):
            a._keep_time(now)
        self.assertEqual([m.title for m in a.mail], ["Tea"])
        self.assertEqual(len(a.settings["reminders"]), 2)  # so quitting now would not lose it
        a._dismiss()
        self.assertEqual((a.mail, a.settings["reminders"]), ([], [[9e9, "Later"]]))

    def sit(self, a, start, end, idle=0):
        a.idle = idle
        for now in range(start, end, 60):
            a._keep_time(now)

    def test_an_hour_without_a_break_makes_you_stiff(self):
        a = self.app()
        self.sit(a, 0, 3540)
        self.assertFalse(a._stiff(3599))
        self.sit(a, 3540, 3660, idle=100)  # reading is no break
        a.idle = 0
        self.assertTrue(a._stiff(3660))
        a.idle = 40
        self.assertFalse(a._stiff(3660))  # nobody would see it
        self.sit(a, 3660, 3780, idle=200)
        self.sit(a, 3780, 3900)
        self.assertFalse(a._stiff(3900))
        a._keep_time(9000)  # the computer was asleep
        self.assertFalse(a._stiff(9000))

    def test_no_stretching_while_focusing_or_if_switched_off(self):
        a = self.app()
        self.sit(a, 0, 4000)
        self.assertTrue(a._stiff(4000))
        for change in ({"breaks": False}, {"focus": [0, 9e9]}):
            with mock.patch.dict(a.settings, change):
                self.assertFalse(a._stiff(4000))
        a.stage = "break", 4000
        self.assertFalse(a._stiff(4000))

    def test_late_ones_say_so_and_can_be_put_off(self):
        a = self.app(reminders=[[1000, "Tea"]])
        a._keep_time(4000)
        self.assertTrue(a._mail().detail.startswith("was due at"))
        a._press_button()
        self.assertEqual(a.mail, [])
        ((due, what),) = a.settings["reminders"]
        self.assertEqual(what, "Tea")
        self.assertAlmostEqual(due, time.time() + 600, delta=5)

    def test_only_urgent_messages_interrupt_focus(self):
        a = self.app(focus=[0, 9e9])
        done, needs = inbox.Message("make", "finished"), inbox.Message("Claude", "needs your permission", False)
        a.mail = [done]
        self.assertIsNone(a._mail())
        a.mail.append(needs)
        self.assertIs(a._mail(), needs)
        a._dismiss()
        self.assertEqual(a.mail, [done])
        a._ask_end_focus()
        self.assertIs(a._mail(), done)

    def test_a_session_ends_in_a_break_and_an_offer_of_another(self):
        a = self.app(focus=[0, 3000])
        a._keep_time(2999)
        self.assertIsNone(a._mail())
        a._keep_time(3000)
        self.assertEqual((a._mail().title, a.settings["focus"]), ("50 minutes done", None))
        a.idle = 200
        a._keep_time(3300)
        self.assertIsNone(a._mail())
        a.idle = 0
        a._keep_time(3600)
        self.assertEqual(a._mail().button, "Focus for 50 min")
        a._press_button()
        start, end = a.settings["focus"]
        self.assertEqual((end - start, a.mail), (3000, []))

    def test_dismissing_the_break_ends_it(self):
        a = self.app(focus=[0, 3000])
        a._keep_time(3000)
        a._dismiss()
        a._keep_time(3010)
        a.idle = 200
        a._keep_time(3300)
        a.idle = 0
        a._keep_time(3600)
        self.assertEqual((a.mail, a.stage[0]), ([], None))

    def test_an_ignored_welcome_goes_away_and_so_does_old_news(self):
        a = self.app(focus=[0, 3000])
        a._keep_time(3000)
        a.idle = 200
        a._keep_time(3300)
        a.idle = 0
        a._keep_time(3600)
        a._keep_time(3700)
        self.assertEqual((a.mail, a.stage[0]), ([], None))
        a = self.app(focus=[0, 3000])
        a._keep_time(9000)
        self.assertEqual((a.mail, a.settings["focus"]), ([], None))


if __name__ == "__main__":
    unittest.main()
