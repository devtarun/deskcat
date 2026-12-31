"""Installing deskcat.exe and connecting it to agents, with pretend agents in a home folder of their own."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deskcat import claude_hook, connect, desktop, inbox
from deskcat.command import Refused


class Agents(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.servers = {"claude": {}, "codex": {}}  # what each has been told about, by name
        self.missing = set()
        tools = {name: t._replace(agent=t.agent._replace(home=self.home / name), skills=self.home / name / "skills") for name, t in connect.TOOLS.items()}
        for name in tools:
            (self.home / name).mkdir()
        self.enterContext(mock.patch.object(connect, "TOOLS", tools))
        self.enterContext(mock.patch.object(connect, "_find", lambda tool: None if tool.program in self.missing else tool.program))
        self.enterContext(mock.patch.object(connect, "_ask", self.ask))

    def ask(self, program, mcp, verb, *words):
        self.assertEqual(mcp, "mcp")
        servers = self.servers[program]
        if program == "claude" and verb != "get":
            self.assertEqual(words[:2], ("--scope", "user"))
            words = words[2:]
        name, *rest = words
        if verb == "add":
            self.assertEqual((rest[0], name in servers), ("--", False))
            servers[name] = " ".join(rest[1:])
        elif name not in servers:
            return False, "No such server"
        elif verb == "remove":
            del servers[name]
        return True, servers.get(name, "")

    def files(self):
        return {str(p.relative_to(self.home)): p.read_text("utf-8") for p in self.home.rglob("*") if p.is_file()}

    def test_connecting_twice_is_like_once_and_disconnecting_undoes_it(self):
        for name, file in (("claude", "settings.json"), ("codex", "hooks.json")):
            said = connect.connect(name)
            for word in ("MCP server", "Skill", "Hooks", "Restart"):
                self.assertIn(word, said)
            self.assertEqual("/hooks" in said, name == "codex")
            before = self.files(), dict(self.servers[name])
            connect.connect(name)
            self.assertEqual((self.files(), self.servers[name]), before)
            self.assertTrue(self.servers[name]["deskcat"].endswith("run.pyw mcp"))
            self.assertEqual(len(json.loads((self.home / name / file).read_text("utf-8"))["hooks"]["Stop"]), 1)
        self.assertIn("Codex", connect.disconnect())
        self.assertEqual(self.servers, {"claude": {}, "codex": {}})
        self.assertEqual({text.strip() for text in self.files().values()}, {"{}"})
        self.assertFalse((self.home / "claude/skills/deskcat").exists())
        self.assertIn("nothing", connect.disconnect())

    def test_only_one_of_them(self):
        connect.connect("claude")
        connect.connect("codex")
        connect.disconnect("codex")
        self.assertEqual([bool(s) for s in self.servers.values()], [True, False])

    def test_what_is_someone_elses_is_left_alone(self):
        self.servers["claude"]["deskcat"] = "npx another-deskcat"
        skill = self.home / "claude/skills/deskcat/SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_text("mine")
        settings = self.home / "claude/settings.json"
        settings.write_text("{broken")
        with self.assertRaises(Refused) as e:
            connect.connect("claude")
        self.assertEqual(str(e.exception).count("  ! "), 3)
        self.assertIn("Not connected", str(e.exception))
        self.assertIn("nothing", connect.disconnect())
        self.assertEqual((self.servers["claude"]["deskcat"], skill.read_text(), settings.read_text()), ("npx another-deskcat", "mine", "{broken"))

    def test_a_folder_the_user_keeps_things_in_stays(self):
        connect.connect("claude")
        note = self.home / "claude/skills/deskcat/note.txt"
        note.write_text("x")
        connect.disconnect("claude")
        self.assertEqual([p.name for p in note.parent.iterdir()], ["note.txt"])

    def test_without_its_command_the_rest_is_still_connected(self):
        self.missing = {"claude"}
        with self.assertRaises(Refused) as e:
            connect.connect("claude")
        self.assertTrue(str(e.exception).startswith("Connected") and "can't be found" in str(e.exception))
        self.assertTrue((self.home / "claude/skills/deskcat/SKILL.md").exists())
        (self.home / "codex").rmdir()
        self.missing = {"codex"}
        self.assertRaisesRegex(Refused, "isn't on this PC", connect.connect, "codex")

    def test_the_skill_is_one(self):
        connect.connect("codex")
        text = (self.home / "codex/skills/deskcat/SKILL.md").read_text("utf-8")
        _, head, body = text.split("---\n", 2)
        self.assertEqual([line.split(":")[0] for line in head.splitlines()], ["name", "description"])
        self.assertNotIn(": ", head.splitlines()[1].partition(": ")[2])  # or it would have to be quoted
        self.assertNotIn("{", body)
        self.assertIn('run.pyw" say', body)

    def test_from_a_folder_of_any_name(self):
        for start in (["C:/Python/python.exe", "C:/work/My Cat/run.pyw"], ["C:/work/cat.exe"]):
            with mock.patch.object(connect, "ourselves", lambda: start):
                connect.connect("claude")
                connect.connect("claude")
                self.assertEqual(self.servers["claude"]["deskcat"], " ".join([*start, "mcp"]))
                self.assertTrue(connect._is_ours(self.servers["claude"]["deskcat"].replace("/", "\\")))
                for other in ("C:/work/another/run.pyw", start[-1] + "-helper.exe", start[-1] + "/server.exe", "D:/old/" + start[-1]):
                    self.assertFalse(connect._is_ours(other + " mcp"), other)
                for said in (f"  Args: {start[-1]} mcp", f"  Command: {start[-1]}\n  Args: mcp", f'args: ["{start[-1]}", "mcp"]'):
                    self.assertTrue(connect._is_ours(said), said)
                self.assertIn("MCP server deskcat removed", connect.disconnect("claude"))
            self.assertEqual(self.servers["claude"], {})

    def test_ours_or_not(self):
        for words, ours in (("C:/Users/a b/Programs/deskcat/deskcat.exe mcp", True), (r"D:\deskcat-main\run.pyw mcp", True),
                            ("npx deskcat", False), ("C:/deskcat/other.exe", False),
                            ("/home/me/.local/share/deskcat/deskcat mcp", True), ("  Command: /home/me/Downloads/deskcat-linux\n  Args: mcp", True),
                            ("/usr/bin/deskcat mcp", False), ("node /opt/deskcat/deskcat.js", False), ("/opt/deskcat/deskcat/server mcp", False), ("npx deskcat-linux", False)):
            self.assertEqual(bool(connect.OURS.search(words)), ours, words)


class Installing(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.exe, self.source = self.home / "Programs/deskcat/deskcat.exe", self.home / "deskcat (1).exe"
        self.source.write_bytes(b"one")
        self.out = False
        for target, name, value in ((connect, "EXE", self.exe), (claude_hook, "EXE", self.exe), (sys, "executable", str(self.source)),
                                    (desktop, "already_running", lambda: self.out), (desktop, "add_shortcut", lambda _: "the Start menu"),
                                    (desktop, "launch", self.launch), (desktop, "sight", lambda: None)):  # not whoever runs the tests
            self.enterContext(mock.patch.object(target, name, value))
        self.enterContext(mock.patch.object(sys, "frozen", True, create=True))

    def launch(self, program):
        self.assertEqual(program, self.exe)
        self.out = True

    def test_installs_updates_and_lets_the_cat_out(self):
        self.assertEqual(claude_hook.ourselves(), [self.source.as_posix()])
        said = connect.install()
        self.assertTrue(all(w in said for w in ("Installed", "Start menu", "is out")), said)
        self.assertEqual((self.exe.read_bytes(), claude_hook.ourselves()), (b"one", [self.exe.as_posix()]))
        self.assertRaisesRegex(Refused, "Goodbye", connect.install)
        self.out = False
        self.source.write_bytes(b"two")
        self.assertIn("Updated", connect.install())
        self.assertEqual((self.exe.read_bytes(), [p.name for p in self.exe.parent.iterdir()]), (b"two", ["deskcat.exe"]))

    def test_does_not_replace_an_edition_with_more_in_it(self):
        connect.install()
        self.source.write_bytes(b"more")
        for _ in range(2):  # in place of this one, and then of itself
            self.out = False
            with mock.patch.object(connect, "EDITION", "deskcat Deluxe"):
                self.assertIn("Updated", connect.install())
        self.out = False
        self.source.write_bytes(b"plain")
        self.assertRaisesRegex(Refused, "deskcat Deluxe is installed", connect.install)
        self.assertEqual((self.exe.read_bytes(), self.out), (b"more", False))
        self.uninstall()
        self.assertFalse(self.exe.parent.exists())
        self.assertIn("Installed", connect.install())

    def test_the_installed_one_only_starts(self):
        connect.install()
        self.out = False
        with mock.patch.object(sys, "executable", str(self.exe)):
            self.assertNotIn("Updated", connect.install())
        self.assertEqual(self.exe.read_bytes(), b"one")

    def test_a_cat_that_does_not_come_out(self):
        with mock.patch.object(desktop, "launch", lambda _: None):
            self.assertRaisesRegex(Refused, "didn't come out", connect.install, 0)

    def test_python_needs_no_installing(self):
        with mock.patch.object(sys, "frozen", False):
            self.assertRaisesRegex(Refused, "run.pyw", connect.install)
            self.assertRaisesRegex(Refused, "delete the folder", connect.uninstall)

    def uninstall(self, starts=None, disconnect=lambda: "Codex: gone"):
        settings = self.home / "deskcat"
        settings.mkdir(exist_ok=True)
        with mock.patch.object(connect, "disconnect", disconnect), mock.patch.object(inbox, "HOME", settings), \
                mock.patch.object(desktop, "remove_shortcut", return_value="the Start menu"), mock.patch.object(desktop, "set_autostart") as switch, \
                mock.patch.object(desktop, "autostart_enabled", lambda program: str(program) == str(starts)), \
                mock.patch.object(connect.tempfile, "gettempdir", lambda: str(self.home)):
            try:
                return connect.uninstall(), switch.call_args_list
            finally:
                self.assertTrue(settings.exists())

    def test_uninstalling_leaves_only_the_settings(self):
        connect.install()
        self.assertRaisesRegex(Refused, "Goodbye", self.uninstall)
        self.out = False
        said, switched = self.uninstall(starts=self.exe)
        for words in ("Codex: gone", "sign in", "Start menu", "still in", "Removed " + str(self.exe)):
            self.assertIn(words, said)
        self.assertEqual((switched, self.exe.parent.exists(), self.source.exists()), ([mock.call(False)], False, True))
        said, switched = self.uninstall(starts="C:/work/run.pyw")  # another copy of the user's
        self.assertNotIn("sign in", said)
        self.assertEqual(switched, [])

    def test_uninstalling_the_one_that_runs(self):
        connect.install()
        self.out = False
        with mock.patch.object(Path, "unlink", side_effect=PermissionError):
            self.assertIn("Removed " + str(self.exe), self.uninstall()[0])
        self.assertFalse(self.exe.parent.exists())
        self.assertEqual(len(list(self.home.glob("deskcat-removed-*.tmp"))), 1)

    def test_uninstalling_takes_its_sight_away(self):
        for sight, asked in (("on", 1), ("waiting", 1), ("off", 0), (None, 0)):
            connect.install()
            self.out = False
            with mock.patch.object(desktop, "sight", lambda: sight), mock.patch.object(desktop, "set_sight") as switch:
                said = self.uninstall()[0]
            self.assertEqual((switch.call_args_list, "windows" in said), ([mock.call(False)] * asked, bool(asked)))
        connect.install()
        self.out = False
        with mock.patch.object(desktop, "sight", lambda: "on"), mock.patch.object(desktop, "set_sight", side_effect=OSError):
            self.assertIn("extension couldn't", self.uninstall()[0])

    def test_stays_while_an_agent_still_counts_on_it(self):
        connect.install()
        self.out = False
        self.assertRaisesRegex(Refused, "left in place", self.uninstall, disconnect=mock.Mock(side_effect=Refused("! Hooks unchanged")))
        self.assertTrue(self.exe.exists())

    def test_autostart(self):
        with mock.patch.object(desktop, "set_autostart") as switch:
            connect.autostart("on"), connect.autostart("off")
        self.assertEqual([c.args for c in switch.call_args_list], [(True,), (False,)])


if __name__ == "__main__":
    unittest.main()
