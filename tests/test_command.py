"""What scripts and AI agents can ask of the cat. Nothing here reaches a real one."""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from deskcat import command, desktop, inbox


class Base(unittest.TestCase):
    out = True

    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.object(inbox, "HOME", self.home))
        self.enterContext(mock.patch.object(desktop, "READY", True))
        self.window = self.enterContext(mock.patch.object(command, "window_of", return_value=77))
        self.enterContext(mock.patch.object(desktop, "already_running", lambda: self.out))

    def got(self):
        return [(m.title, m.detail, m.ok, m.trick) for m in inbox.collect(self.home)]


class Shell(Base):
    def test_claude_saying_it_with_a_command_counts_as_well(self):
        from deskcat import claude_hook
        for session, expected in (("ab-1", []), ("other", ["finished in 2m 0s"]), ("", ["finished in 2m 0s"])):
            now = time.time()
            with mock.patch.dict(os.environ, CLAUDE_CODE_SESSION_ID=session), mock.patch.object(claude_hook, "window_of", return_value=None):
                claude_hook.handle({"hook_event_name": "UserPromptSubmit", "session_id": "ab-1"}, self.home, now - 110)
                self.assertEqual(self.run_it("say", "Tests")[0], 0)
                claude_hook.handle({"hook_event_name": "Stop", "session_id": "ab-1"}, self.home, now + 10)
            got = inbox.collect(self.home)
            self.assertEqual([m.detail for m in got if not m.called], expected, session)
            self.assertEqual(next(m.origin for m in got if m.called), f"Claude {session}" if session else None)

    def test_a_click_can_bring_up_where_it_was_said(self):
        self.run_it("say", "Backup")
        call = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "say", "arguments": {"title": "Tests"}}})

        def lines():
            self.window.return_value = 88  # the user went to another window of the same terminal
            yield call
        self.window.return_value = 66
        command.serve(lines(), io.StringIO())
        self.assertEqual([m.window for m in inbox.collect(self.home)], [77, 66])

    def run_it(self, *args):
        with contextlib.redirect_stdout(io.StringIO()) as said, contextlib.redirect_stderr(said):
            try:
                command.run(args)
                code = 0
            except SystemExit as e:
                code = e.code
        return code, said.getvalue().strip()

    def test_says_things(self):
        self.assertEqual(self.run_it("say", "Backup"), (0, "The cat will show it"))
        self.run_it("say", "Deploy", "went é wrong", "--failed")
        self.assertEqual(self.got(), [("Backup", "", True, None), ("Deploy", "went é wrong", False, None)])

    def test_does_tricks(self):
        self.assertEqual(self.run_it("do", "ball")[0], 0)
        self.assertEqual(self.got(), [("", "", True, "ball")])
        self.assertEqual(self.run_it("do", "taxes")[0], 2)

    def test_a_trick_asked_for_long_ago_is_forgotten(self):
        inbox.request("ball")
        (path,) = (self.home / "inbox").iterdir()
        os.utime(path, (time.time() - 90,) * 2)
        self.assertEqual(self.got(), [])

    def test_without_a_cat_messages_wait_but_tricks_do_not(self):
        self.out = False
        self.assertIn("isn't out", self.run_it("say", "Backup")[1])
        self.assertEqual(self.run_it("do", "nap")[0], "The cat isn't out")
        self.assertEqual(len(self.got()), 1)

    def test_nothing_to_say(self):
        self.assertIn("something", self.run_it("say", " ")[0])
        self.assertEqual(self.got(), [])

    def test_the_exe_is_its_own_hook(self):
        with mock.patch("deskcat.claude_hook.main") as main:
            self.assertEqual(self.run_it("hook"), (0, ""))
            self.assertEqual(self.run_it("hook", "codex"), (0, ""))
        self.assertEqual(main.mock_calls, [mock.call(), mock.call("codex")])

    def test_the_rest_is_passed_on(self):
        from deskcat import connect
        for words, name, arguments in ((("connect", "codex"), "connect", {"agent": "codex"}), (("disconnect",), "disconnect", {"agent": None}),
                                       (("autostart", "off"), "autostart", {"switch": "off"}), (("install",), "install", {}), (("uninstall",), "uninstall", {})):
            with mock.patch.object(connect, name, return_value="fine") as do:
                self.assertEqual(self.run_it(*words), (0, "fine"))
            do.assert_called_once_with(**arguments)
        self.assertEqual(self.run_it("connect", "eliza")[0], 2)
        self.assertRegex(self.run_it("--version")[1], r"^\d+\.\d+\.\d+$")

    def test_arguments_decide_whether_the_cat_comes_out(self):
        with mock.patch.object(command, "run") as run, mock.patch("deskcat.app.main") as main:
            for args, ran, came in ((["say", "x"], 1, 0), ([], 1, 1)):
                with mock.patch.object(sys, "argv", ["run.pyw", *args]):
                    command.start()
                self.assertEqual((run.call_count, main.call_count), (ran, came))


class Mcp(Base):
    def ask(self, method, **params):
        return command.answer(json.dumps({"jsonrpc": "2.0", "id": 7, "method": method, "params": params}))

    def call(self, name, **arguments):
        result = self.ask("tools/call", name=name, arguments=arguments)["result"]
        return result["content"][0]["text"], result["isError"]

    def test_introduces_itself(self):
        hello = self.ask("initialize", protocolVersion="2025-03-26")
        self.assertEqual((hello["id"], hello["result"]["protocolVersion"]), (7, "2025-03-26"))
        self.assertEqual([t["name"] for t in self.ask("tools/list")["result"]["tools"]], ["say", "do"])
        self.assertEqual(self.ask("ping")["result"], {})
        self.assertIsNone(command.answer('{"jsonrpc": "2.0", "method": "notifications/initialized"}'))

    def test_uses_the_tools(self):
        self.assertEqual(self.call("say", title="Tests", detail="3 broke", failed=True), ("The cat will show it", False))
        self.call("do", trick="nap")
        self.assertEqual(self.got(), [("Tests", "3 broke", False, None), ("", "", True, "nap")])

    def test_explains_what_it_can_not_do(self):
        for name, arguments in (("say", {}), ("say", {"title": 5}), ("say", {"title": "x", "colour": "red"}), ("do", {"trick": "taxes"}), ("fly", {})):
            self.assertTrue(self.call(name, **arguments)[1], (name, arguments))
        self.assertEqual([command.answer(t)["error"]["code"] for t in ("oops", "[1]", '{"id": 1, "method": "x"}')], [-32700, -32600, -32601])
        self.assertEqual(self.got(), [])

    @unittest.skipUnless(sys.platform == "win32", "deskcat only runs on Windows so far")
    def test_a_whole_conversation_with_a_real_process(self):
        lines = [{"id": 1, "method": "initialize", "params": {}}, {"method": "notifications/initialized"},
                 {"id": 2, "method": "tools/call", "params": {"name": "say", "arguments": {"title": "é 猫"}}}]
        run = subprocess.run([sys.executable, str(Path(command.__file__).parent.parent / "run.pyw"), "mcp"],
                             input="".join(json.dumps(line, ensure_ascii=False) + "\n" for line in lines).encode(),
                             capture_output=True, env={**os.environ, "APPDATA": str(self.home)})
        self.assertEqual([json.loads(line)["id"] for line in run.stdout.splitlines()], [1, 2], run.stderr)
        self.assertNotIn(b"\r", run.stdout)
        self.assertEqual([m.title for m in inbox.collect(self.home / "deskcat")], ["é 猫"])


if __name__ == "__main__":
    unittest.main()
