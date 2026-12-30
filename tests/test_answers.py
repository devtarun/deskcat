import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from socketserver import TCPServer
from unittest import mock

from deskcat import answers, app, ask, helpers


class Fake(BaseHTTPRequestHandler):
    """A local AI. Each test sets what it says, and how long that takes."""
    says, wait, status, heard, hung_up = "Canberra.", 0, 200, None, False

    def reply(self, data):
        body = json.dumps(data).encode()
        self.send_response(self.status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.reply({"data": [{"id": "tiny:1b"}, {"id": "nomic-embed-text"}, {"id": "huge:cloud"}]})

    def do_POST(self):
        type(self).heard = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.connection.settimeout(self.wait or .01)
        try:
            type(self).hung_up = self.connection.recv(1) == b""
        except TimeoutError:
            pass
        try:
            self.reply({"choices": [{"message": {"content": self.says}}]})
        except OSError:
            pass  # they hung up

    def log_message(self, *_):
        pass


class Server(ThreadingHTTPServer):
    def server_bind(self):
        """Without looking up this computer's name, which takes half a minute on a Mac."""
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address


class Base(unittest.TestCase):
    def setUp(self):
        Fake.says, Fake.wait, Fake.status, Fake.heard, Fake.hung_up = "Canberra.", 0, 200, None, False
        self.server = Server(("127.0.0.1", 0), Fake)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.address = f"127.0.0.1:{self.server.server_port}"

    def patch(self, target, name, value):
        p = mock.patch.object(target, name, value)
        p.start()
        self.addCleanup(p.stop)


class Helpers(Base):
    def ask(self, helper="custom:tiny:1b"):
        q = helpers.Question("Capital of Australia?", helper, self.address)
        q.ask()
        return q

    def test_finds_what_is_there(self):
        running = helpers.SERVERS["ollama"]._replace(address=self.address)
        absent = helpers.SERVERS["lmstudio"]._replace(address="127.0.0.1:9", program="no-such-program", folder=Path("."))
        self.patch(helpers, "SERVERS", {"ollama": running, "lmstudio": absent})
        for signed_in in (True, False):
            self.patch(helpers, "_program", lambda name, folder: "claude" if name == "claude" else None)
            self.patch(helpers, "_run", lambda *a, **k: mock.Mock(stdout=json.dumps({"loggedIn": signed_in})))
            self.assertEqual(helpers.find(), ["ollama:tiny:1b"] + ["claude"] * signed_in)  # not the cloud one: it isn't local
        self.assertIn("stays on this PC", helpers.label("ollama:tiny:1b"))
        self.assertIn("sent to Anthropic", helpers.label("claude"))

    def test_a_mistyped_address_does_not_hide_the_others(self):
        self.patch(helpers, "SERVERS", {"ollama": helpers.SERVERS["ollama"]._replace(address=self.address)})
        self.patch(helpers, "_program", lambda *_: None)
        for address in ("127.0.0.1:abc", "127.0.0.1:9"):
            self.assertEqual(helpers.find(address), ["ollama:tiny:1b"], address)
            q = helpers.Question("?", "custom:x", address)
            q.ask()
            self.assertEqual(q.trouble, "That didn't work", address)

    def test_lists_what_ollama_has_while_it_is_off(self):
        with tempfile.TemporaryDirectory() as folder:
            for model, tag in (("qwen3", "8b"), ("big", "cloud")):
                path = Path(folder, "manifests/registry.ollama.ai/library", model, tag)
                path.parent.mkdir(parents=True)
                path.write_text("{}")
            self.patch(helpers, "SERVERS", {"ollama": helpers.SERVERS["ollama"]._replace(address="127.0.0.1:9")})
            self.patch(helpers, "_program", lambda name, folder: name)
            self.patch(helpers, "_run", mock.Mock(side_effect=subprocess.TimeoutExpired("claude", 20)))
            with mock.patch.dict(helpers.os.environ, OLLAMA_MODELS=folder):
                self.assertEqual(helpers.find(), ["ollama:qwen3:8b"])

    def test_starts_a_server_that_is_off(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        code = ("import sys; sys.path.insert(0, '.'); from tests.test_answers import Fake, Server; "
                f"Server(('127.0.0.1', {port}), Fake).serve_forever()")
        server = helpers.Server("Ollama", f"127.0.0.1:{port}", "ollama", Path("."), ("-c", code))
        self.patch(helpers, "SERVERS", {"ollama": server})
        self.patch(helpers, "started", {})
        self.patch(helpers, "_program", lambda *_: None)
        self.assertIn("isn't installed", self.ask("ollama:tiny:1b").trouble)
        self.patch(helpers, "_program", lambda *_: sys.executable)
        self.assertEqual(self.ask("ollama:tiny:1b").answer, "Canberra.")
        process = helpers.started["ollama"]
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        self.assertEqual(self.ask("ollama").answer, "Canberra.")  # its first model, without starting it again
        self.assertIs(helpers.started["ollama"], process)

    def test_one_that_never_starts(self):
        server = helpers.Server("LM Studio", "127.0.0.1:9", "lms", Path("."), ("-c", ""), ("-c", "stop"))
        self.patch(helpers, "SERVERS", {"lmstudio": server})
        self.patch(helpers, "started", {})
        self.patch(helpers, "_program", lambda *_: sys.executable)
        with mock.patch.object(helpers.atexit, "register") as register, mock.patch.object(helpers.time, "monotonic", side_effect=(0, 1, 99)):
            self.assertIn("doesn't start", self.ask("lmstudio").trouble)
        with mock.patch.object(helpers, "_run") as run:
            register.call_args[0][0]()  # what happens when the cat goes
        run.assert_called_once_with([sys.executable, "-c", "stop"])
        helpers.started["lmstudio"].wait()

    def test_nothing_to_ask(self):
        self.address = None
        self.assertIn("no address", self.ask().trouble)
        self.patch(helpers, "_program", lambda *_: None)
        self.assertIn("isn't installed", self.ask("claude").trouble)
        self.assertEqual([helpers.name(h) for h in ("claude", "ollama:a:b", "lmstudio", "custom")], ["Claude", "a:b", "LM Studio", "the AI"])
        self.assertIn("config.json", helpers.label("custom:x"))

    def test_looks_on_the_path_then_where_it_is_usually_installed(self):
        with tempfile.TemporaryDirectory() as folder:
            tool = Path(folder, "some-ai-tool.exe" if os.name == "nt" else "some-ai-tool")
            tool.touch(0o755)
            self.assertEqual(Path(helpers._program("some-ai-tool", folder)), tool)
            self.assertIsNone(helpers._program("no-such-tool", folder))
        self.assertEqual(helpers._run([sys.executable, "-c", "print('é')"]).returncode, 0)

    def test_asks_a_server(self):
        self.assertEqual(self.ask().answer, "Canberra.")
        self.assertEqual((Fake.heard["model"], Fake.heard["messages"][1]["content"]), ("tiny:1b", "Capital of Australia?"))

    def test_leaves_out_thoughts_and_markdown(self):
        Fake.says = "<think>Hmm, Sydney?</think>\n\n**Canberra**\n\n```\nyes\n```"
        self.assertEqual(self.ask().answer, "Canberra\nyes")
        Fake.says = "<think>Hmm, but then again"
        self.assertIn("never got to an answer", self.ask().trouble)

    def test_says_what_went_wrong(self):
        Fake.status = 500
        self.assertIn("error 500", self.ask().trouble)
        Fake.status = 200
        self.patch(helpers, "LIMIT", .2)
        Fake.wait = 1
        self.assertEqual(self.ask().trouble, "That took too long")
        self.address = "127.0.0.1:9"
        self.assertTrue(self.ask().trouble)

    def test_cancelling_tells_the_ai_to_stop(self):
        Fake.wait = 5
        q = helpers.Question("?", "custom:tiny:1b", self.address)
        thread = threading.Thread(target=q.ask, daemon=True)
        thread.start()
        while Fake.heard is None:
            time.sleep(.01)
        q.cancel()
        end = time.time() + 2
        while not Fake.hung_up and time.time() < end:
            time.sleep(.01)
        self.assertTrue(Fake.hung_up)

    def test_asks_claude_without_showing_the_question_to_other_programs(self):
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder, "claude.py")
            script.write_text("import sys, json, os\nq = sys.stdin.read()\n"
                              "print(json.dumps({'result': q.upper(), 'is_error': q in ' '.join(sys.argv) or bool(os.listdir('.'))}))")
            real = subprocess.Popen
            self.patch(helpers, "_program", lambda *_: "claude")
            self.patch(helpers.subprocess, "Popen", lambda args, **k: real([sys.executable, str(script), *args[1:]], **k))
            self.assertEqual(self.ask("claude").answer, "CAPITAL OF AUSTRALIA?")
            script.write_text("print('{\"is_error\": true}')")
            self.assertIn("signed in", self.ask("claude").trouble)


class Asking(Base):
    def app(self, **settings):
        a = app.App.__new__(app.App)
        a.settings = {**app.default_settings(), "helper": "custom:tiny:1b", "server": self.address, **settings}
        a.mail, a.cat, a.stage, a.idle = [], mock.Mock(thought=None, speaking=False), (None, 0), 0
        a._set, a._copy = a.settings.__setitem__, mock.Mock()
        return a

    def answer(self, a, text="capital?"):
        a._asked(ask.Ask("question", "", (text,)))
        end = time.time() + 5
        while a.question and time.time() < end:
            a._hear()
            time.sleep(.01)
        return a._mail()

    def test_off_until_chosen(self):
        self.assertIsNone(app.default_settings()["helper"])
        a = self.app(helper=None)
        with mock.patch.object(answers, "Question") as question:
            a._asked(ask.Ask("question", "", ("capital?",)))
        question.assert_not_called()
        self.assertIsNone(ask.understand("what is the capital of australia").does)

    def test_her_own_skills_come_first(self):
        for text, does in (("tea in 10 min", "remind"), ("do laundry at 5", "remind"), ("focus for 25 min", "focus"),
                           ("can you remind me to stretch at 5?", "remind"), ("what happened at 5 pm in 1914?", "question"),
                           ("write a haiku", "question"), ("remind me when it's quarter past six", "question"), ("", None)):
            self.assertEqual(ask.understand(text, helper="Claude").does, does, text)

    def test_shows_the_answer_even_during_focus(self):
        Fake.says = "word " * 300
        a = self.app(focus=[0, 9e9])
        message = self.answer(a)
        self.assertEqual((message.title, message.button), ("capital?", "Copy"))
        self.assertLessEqual(len(message.detail), answers.LONGEST + 1)
        a._press_button()
        a._copy.assert_called_with(Fake.says.strip())
        self.assertEqual(a.mail, [])

    def test_an_answer_can_set_a_reminder(self):
        Fake.says = "DO remind me to check the oven at 6:15 PM tomorrow"
        a = self.app()
        self.assertIn("6:15 PM: check the oven", self.answer(a).detail)
        self.assertEqual([what for _, what in a.settings["reminders"]], ["Check the oven"])

    def test_and_nothing_else(self):
        for says in ("DO rm -rf /", "DO end focus", "DO", "DO question what", "DO _dismiss", "DO your name is Rex"):
            Fake.says = says
            a = self.app(focus=[0, 9e9])
            before = json.dumps(a.settings)
            self.answer(a)
            self.assertEqual(json.dumps(a.settings), before, says)

    def test_says_what_went_wrong_and_what_it_did_not_get(self):
        Fake.status = 500
        self.assertIn("error 500", self.answer(self.app()).detail)
        Fake.status, Fake.says = 200, "DO a dance"
        self.assertIn("didn't get that", self.answer(self.app()).title)

    def test_dismissing_the_wait_cancels(self):
        Fake.wait = 3
        a = self.app()
        a._asked(ask.Ask("question", "", ("capital?",)))
        q, a.cat.thought = a.question, a.note
        self.assertTrue(a._sticky())
        a._dismiss()
        self.assertTrue(q.cancelled and a.question is None and a.note is None)


if __name__ == "__main__":
    unittest.main()
