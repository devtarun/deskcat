"""Questions of Claude Code, answered in the bubble: what the hook leaves, how it waits, and what it tells Claude."""

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from deskcat import claude_hook, desktop, questions

TEA = {"questions": [{"question": "Thé ou café?", "header": "Drink", "multiSelect": False,
                      "options": [{"label": "Thé", "description": "Hot"}, {"label": "Café", "description": ""}]}]}


def changed(**more):
    return {"questions": [{**TEA["questions"][0], **more}]}


class Fits(unittest.TestCase):
    def test_only_what_can_be_shown_whole(self):
        self.assertEqual(questions.fits(TEA), ("Thé ou café?", [("Thé", "Hot"), ("Café", "")]))
        for no in (None, {}, {"questions": []}, {"questions": TEA["questions"] * 2}, changed(multiSelect=True), changed(options=[]), changed(question=""),
                   changed(question="x" * 700), changed(options=[{"label": "a", "preview": "+--+"}]), changed(options=[{"label": 5}]), changed(options=["a"])):
            self.assertIsNone(questions.fits(no), no)


class Waiting(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.home / "config.json").write_text('{"answer": true}')
        for name, value in (("already_running", lambda: True), ("focused", lambda: 5)):
            self.enterContext(mock.patch.object(desktop, name, value))
        self.enterContext(mock.patch.object(claude_hook, "_callers", lambda: []))

    def hook(self, kind="PermissionRequest", session="ab-1", asked=TEA, tool=claude_hook.ASK, agent=claude_hook.CLAUDE):
        return claude_hook.handle({"hook_event_name": kind, "session_id": session, "cwd": "/work/app", "tool_name": tool, "tool_input": asked}, self.home, agent=agent)

    def ask(self, **kw):
        """Start the hook, and return the question it leaves, and what gives its answer in the end."""
        got = []
        thread = threading.Thread(target=lambda: got.append(self.hook(**kw)), daemon=True)
        thread.start()
        until = time.monotonic() + 5
        while not (left := questions.waiting(self.home)) and time.monotonic() < until:
            time.sleep(.02)

        def end():
            thread.join(5)
            self.assertFalse(thread.is_alive())
            return got[0]
        return left[0], end

    def posted(self):
        return [json.loads(p.read_text())["detail"] for p in (self.home / "inbox").glob("*.json")]

    def test_what_is_picked_reaches_claude(self):
        message, end = self.ask()
        self.assertEqual((message.title, message.detail, message.options, message.origin),
                         ("Claude: app", "Thé ou café?", [("Thé", "Hot"), ("Café", "")], "Claude ab-1"))
        questions.answer(message.question, "Café")
        self.assertEqual(questions.waiting(self.home), [])  # at once, or it would be shown again
        self.assertEqual(end(), {"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": {
            "behavior": "allow", "updatedInput": {**TEA, "answers": {"Thé ou café?": "Café"}}}}})
        self.assertEqual(list((self.home / "questions").iterdir()), [])
        questions.answer(message.question, "Thé")  # too late, which is no trouble
        self.assertEqual((self.posted(), list((self.home / "questions").iterdir())), ([], []))

    def test_no_answer_when_it_is_dismissed_or_the_session_goes_on(self):
        message, end = self.ask()
        questions.answer(message.question)
        self.assertIsNone(end())
        for kind, tool in (("PostToolUse", claude_hook.ASK), ("UserPromptSubmit", None), ("Stop", None)):
            _, end = self.ask()
            self.hook(kind, tool="Bash", session="other")
            self.hook("PostToolUse", tool="mcp__deskcat__say", asked={})
            self.assertEqual(len(questions.waiting(self.home)), 1)
            self.hook(kind, tool=tool)
            self.assertEqual(questions.waiting(self.home), [])
            self.assertIsNone(end())

    def test_a_newer_question_takes_the_place_of_an_older(self):
        first, end = self.ask()
        with mock.patch.object(questions, "LOOK", .02):
            thread = threading.Thread(target=self.hook, daemon=True)
            thread.start()
            self.assertIsNone(end())
        second, = questions.waiting(self.home)
        questions.answer(first.question, "Thé")  # a click on what was still on the screen
        self.assertEqual([m.question for m in questions.waiting(self.home)], [second.question])
        questions.answer(second.question)
        thread.join(5)

    def test_a_hook_that_was_stopped_leaves_nothing_behind(self):
        path = self.home / "questions" / "a.json"
        path.parent.mkdir()
        path.write_text(json.dumps({"id": "1", "title": "t", "question": "q", "options": [["a", ""]], "window": None}))
        self.assertEqual(len(questions.waiting(self.home)), 1)
        for age, there in ((10, True), (100, False)):
            os.utime(path, (time.time() - age,) * 2)
            self.assertEqual((questions.waiting(self.home), path.exists()), ([], there))
        path.write_text("{oops")
        self.assertEqual(questions.waiting(self.home), [])

    def test_ends_with_whoever_started_it(self):
        with mock.patch.object(claude_hook, "_callers", lambda: [1, 2]), mock.patch.object(desktop, "has_ended", lambda p: p == 2):
            self.assertIsNone(self.hook())
        self.assertEqual((questions.waiting(self.home), self.posted()), ([], []))

    def test_leaves_word_if_nobody_answers(self):
        with mock.patch.object(claude_hook, "PATIENCE", 60):
            self.assertIsNone(self.hook())
        self.assertEqual(self.posted(), ["needs your answer"])

    def test_doesnt_wait_unless_it_is_wanted_and_can_be_shown(self):
        for config in ("{}", '{"answer": false}', '{"answer": true, "messages": false}', "[]", "{oops"):
            (self.home / "config.json").write_text(config)
            self.assertIsNone(self.hook(), config)
        (self.home / "config.json").write_text('{"answer": true}')
        self.assertIsNone(self.hook(asked=changed(multiSelect=True)))
        self.assertIsNone(self.hook(tool="Bash", asked={"command": "rm -rf /"}))
        with mock.patch.object(desktop, "already_running", lambda: False):
            self.assertIsNone(self.hook())
        self.assertFalse((self.home / "questions").exists())
        self.assertIsNone(self.hook(agent=claude_hook.CODEX))  # whose hook of that name only says so
        self.assertEqual(self.posted(), ["needs your permission"])

    def test_says_it_once(self):
        """Claude Code also reports a question as a wait for permission, some seconds later."""
        with mock.patch.object(claude_hook, "window_of", return_value=77):
            self.hook("UserPromptSubmit")
        message, end = self.ask()
        self.assertEqual(message.window, 77)
        self.hook("Notification")
        self.assertEqual(self.posted(), [])
        with mock.patch.object(desktop, "focused", lambda: 77):  # there the bubble doesn't have it, so it is told as ever
            self.hook("Notification")
        self.assertEqual(self.posted(), ["needs your permission"])
        questions.answer(message.question)
        end()

    def test_who_is_listening(self):
        mock.patch.stopall()
        me = os.getpid()
        for tree, want in (({me: (3, "python.exe"), 3: (2, "bash.exe"), 2: (1, "claude.exe"), 1: (0, "WindowsTerminal.exe")}, [3, 2]),
                           ({me: (3, "python.exe"), 3: (0, "bash.exe")}, []), ({}, [])):
            with mock.patch.object(desktop, "processes", lambda t=tree: t), mock.patch.object(desktop, "open_process", lambda p: p):
                self.assertEqual(CALLERS(), want)

    def test_as_claude_code_runs_it(self):
        """In a process of its own, with letters that Python would take for others in the encoding of the system."""
        if not desktop.READY:
            self.skipTest("no cat here yet")
        home = self.home / "deskcat"
        home.mkdir()
        (home / "config.json").write_text('{"answer": true}')
        code = "import sys; from deskcat import claude_hook as c, desktop; desktop.already_running = lambda: True; c.main()"
        event = {"hook_event_name": "PermissionRequest", "session_id": "s", "cwd": "/work/app", "tool_name": claude_hook.ASK, "tool_input": TEA}
        run = subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE, cwd=Path(claude_hook.__file__).parent.parent,
                               env={**os.environ, "APPDATA": str(self.home), "PYTHONUTF8": "0"})
        run.stdin.write(json.dumps(event, ensure_ascii=False).encode())
        run.stdin.close()
        until = time.monotonic() + 15
        while not (left := questions.waiting(home)) and time.monotonic() < until:
            time.sleep(.05)
        questions.answer(left[0].question, "Café")
        said = json.loads(run.stdout.read())
        run.stdout.close()
        run.wait(5)
        self.assertEqual(said["hookSpecificOutput"]["decision"]["updatedInput"]["answers"], {"Thé ou café?": "Café"})


CALLERS = claude_hook._callers

if __name__ == "__main__":
    unittest.main()
