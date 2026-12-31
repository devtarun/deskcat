"""What agents ask, answered in the bubble: what the hook leaves, how it waits, and what it tells the agent."""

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

    def test_a_command_is_shown_whole_or_not_at_all(self):
        self.assertEqual(questions.command({"command": " git push\n  echo é \n", "description": "Push", "timeout": 5}), " git push\n  echo é \n")  # just as it is
        self.assertEqual(questions.command({"command": "ls", "dangerouslyDisableSandbox": False}), "ls")
        for no in (None, {}, [], {"command": 5}, {"command": " "}, {"command": "x" * 401}, {"command": "\n".join("abcdefghijklm")},
                   {"command": "ls", "dangerouslyDisableSandbox": True}, {"command": "ls", "something new": 1},
                   {"command": "echo \u202egnp.exe"}, {"command": "rm a\u200bb"}, {"command": "echo hi\rrm -rf /"}, {"command": "ls\r\npwd"}, {"command": "rm 'a\tb'"}, {"command": "\tls"}, {"command": "ls\u2028"}, {"command": "\x1cls"}, {"command": "a\x1b[2Kb"}):
            self.assertIsNone(questions.command(no), no)


class Base(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.home / "config.json").write_text('{"answer": true}')
        for name, value in (("already_running", lambda: True), ("focused", lambda: 5)):
            self.enterContext(mock.patch.object(desktop, name, value))
        self.enterContext(mock.patch.object(claude_hook, "_callers", lambda: []))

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


class Waiting(Base):
    def hook(self, kind="PermissionRequest", session="ab-1", asked=TEA, tool=claude_hook.ASK, agent=claude_hook.CLAUDE):
        return claude_hook.handle({"hook_event_name": kind, "session_id": session, "cwd": "/work/app", "tool_name": tool, "tool_input": asked}, self.home, agent=agent)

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
                           ({me: (3, "deskcat.exe"), 3: (2, "powershell.exe"), 2: (1, "codex.exe"), 1: (0, "WindowsTerminal.exe")}, [3, 2]),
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


class Permission(Base):
    """Commands, which are only asked about in the bubble while the user is away from the agent's window."""

    def setUp(self):
        super().setUp()
        (self.home / "config.json").write_text('{"allow": true, "allow_codex": true}')
        self.front = 5
        self.enterContext(mock.patch.object(desktop, "focused", lambda: self.front))
        self.notes = self.home / "session.jsonl"
        self.reviewer("user")
        with mock.patch.object(claude_hook, "window_of", return_value=77):
            for agent in (claude_hook.CLAUDE, claude_hook.CODEX):
                self.hook("UserPromptSubmit", agent=agent)

    def reviewer(self, *names):
        self.notes.write_text("".join(json.dumps({"type": "turn_context", "payload": {"approvals_reviewer": n}}, separators=(",", ":")) + "\n" + "x" * 300_000 + "\n" for n in names))

    def hook(self, kind="PermissionRequest", asked=None, tool="Bash", agent=claude_hook.CLAUDE, **more):
        return claude_hook.handle({"hook_event_name": kind, "session_id": "ab-1", "cwd": "/work/app", "tool_name": tool, "transcript_path": str(self.notes),
                                   "tool_input": asked or {"command": "git push", "description": "Harmless, really"}, **more}, self.home, agent=agent)

    def test_what_is_clicked_reaches_either_agent(self):
        for agent, switch in ((claude_hook.CLAUDE, "allow"), (claude_hook.CODEX, "allow_codex")):
            for label, want in ((claude_hook.ALLOW, {"behavior": "allow"}), (claude_hook.DENY, {"behavior": "deny", "message": claude_hook.DENIED}), (None, None), ("Yes", None)):
                message, end = self.ask(agent=agent)
                self.assertEqual((message.title, message.code, [l for l, _ in message.options], message.window, message.origin, message.switch),
                                 (f"{agent.name}: app", "git push", ["Allow once", "Deny"], 77, f"{agent.name} ab-1", switch))
                self.assertNotIn("Harmless", message.detail)  # the agent's own word for it
                questions.answer(message.question, label)
                said = end()
                self.assertEqual(said and said["hookSpecificOutput"], want and {"hookEventName": "PermissionRequest", "decision": want})
        self.assertEqual(self.posted(), [])

    def test_ends_when_the_user_is_back_or_the_cat_has_gone(self):
        for agent in (claude_hook.CLAUDE, claude_hook.CODEX):
            _, end = self.ask(agent=agent)
            self.front = 77
            self.assertIsNone(end())
            self.front = 5
            _, end = self.ask(agent=agent)
            with mock.patch.object(desktop, "already_running", lambda: False):
                self.assertIsNone(end())
        self.assertEqual((self.posted(), questions.waiting(self.home)), ([], []))

    def test_what_isnt_asked_in_the_bubble_is_told_as_ever(self):
        def no(want, **kw):
            self.assertIsNone(self.hook(agent=claude_hook.CODEX, **kw))
            self.assertEqual(self.posted(), ["needs your permission"] * want)
            for p in (self.home / "inbox").glob("*.json"):
                p.unlink()
            self.assertIsNone(self.hook(**kw) if want else None)  # Claude Code sends a notification for that
            self.assertEqual((self.posted(), (self.home / "questions").exists()), ([], False))
        no(1, tool="apply_patch")
        no(1, asked={"command": "x" * 500})
        self.front = 77
        no(1)
        self.front = 5
        (self.home / "config.json").write_text('{"answer": true}')
        no(1)
        (self.home / "config.json").write_text('{"allow": true, "allow_codex": true}')
        with mock.patch.object(desktop, "already_running", lambda: False):
            no(1)
        self.enterContext(mock.patch.object(claude_hook, "SETTLE", .1))
        (self.home / "claude" / "ab-1").unlink()  # without the window there is no telling when the user is back
        no(1)

    def test_another_tab_of_the_same_window_is_somewhere_else(self):
        shown = False
        self.enterContext(mock.patch.object(claude_hook, "_line", lambda: [3, 2]))
        self.enterContext(mock.patch.object(claude_hook, "tab", lambda pid, window: (lambda: shown) if (pid, window) == (2, 77) else None))
        self.front = 77
        for agent in (claude_hook.CLAUDE, claude_hook.CODEX):
            message, end = self.ask(agent=agent)
            time.sleep(.3)
            self.assertTrue(questions.waiting(self.home)[0].elsewhere)
            self.hook("Notification")
            self.assertEqual(self.posted(), [])  # the bubble has it
            questions.answer(message.question, claude_hook.ALLOW)
            self.assertEqual(end()["hookSpecificOutput"]["decision"], {"behavior": "allow"})
            _, end = self.ask(agent=agent)
            shown = True  # and now they are back in that tab
            self.assertIsNone(end())
            self.assertIsNone(self.hook(agent=agent))  # asked while they are there
            shown = False
            self.assertEqual(list((self.home / "questions").iterdir()), [])
            for p in (self.home / "inbox").glob("*.json"):
                p.unlink()

    def test_a_title_that_is_a_moment_behind_is_no_other_tab(self):
        looks = iter((False, True))
        with mock.patch.object(claude_hook, "_line", lambda: [2]), mock.patch.object(claude_hook, "tab", lambda pid, window: lambda: next(looks)):
            self.front = 77
            self.assertFalse(claude_hook._other_tab(77)())
            self.front = 5
            self.assertFalse(claude_hook._other_tab(77)())  # not in that window at all
            self.assertFalse(claude_hook._other_tab(None)())

    def test_waits_a_moment_for_the_window_to_be_noted(self):
        noted = self.home / "claude" / "ab-1"
        text = noted.read_text()
        noted.unlink()
        threading.Timer(.4, noted.write_text, (text,)).start()
        message, end = self.ask(agent=claude_hook.CODEX)
        self.assertEqual(message.window, 77)
        questions.answer(message.question)
        end()

    def test_quiet_when_codex_has_something_else_decide(self):
        self.reviewer("user", "auto_review")
        self.assertIsNone(self.hook(agent=claude_hook.CODEX))
        self.assertEqual((self.posted(), (self.home / "questions").exists()), ([], False))
        self.reviewer("auto_review", "user")
        message, end = self.ask(agent=claude_hook.CODEX)
        questions.answer(message.question)
        end()
        for path in (None, "nowhere", self.home / "config.json"):  # it doesn't say, so it is told but not waited for
            self.assertIsNone(self.hook(agent=claude_hook.CODEX, transcript_path=path and str(path)))
        self.assertEqual(self.posted(), ["needs your permission"] * 3)

    def test_leaves_word_if_nobody_answers(self):
        with mock.patch.object(claude_hook, "PATIENCE", 60):
            self.assertIsNone(self.hook(agent=claude_hook.CODEX))
        self.assertEqual(self.posted(), ["needs your permission"])


CALLERS = claude_hook._callers

if __name__ == "__main__":
    unittest.main()
