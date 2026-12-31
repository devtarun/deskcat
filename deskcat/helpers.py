"""Finds an AI that is already on this PC, and puts the user's questions to it. No Tk in here.

There are two kinds: servers on this computer that speak OpenAI's format, and command-line tools
the user has signed in to. deskcat never sees their keys. Nothing is sent anywhere until the user
picks one in the menu. An agent with tools of its own (Codex, OpenClaw) doesn't belong here: what is
typed to a cat should not be able to do more than get an answer.
"""

import atexit
import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
import time
from datetime import datetime
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from typing import NamedTuple

from . import desktop

LOCAL, HOME = Path(os.environ.get("LOCALAPPDATA", "")), Path.home()
LIMIT = 60  # seconds to wait for an answer
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # which only Windows needs


class Server(NamedTuple):
    name: str
    address: str
    program: str
    folder: Path  # where the program is, if not on the PATH
    start: tuple = ()
    stop: tuple = ()  # or it stops along with the process that was started


SERVERS = {
    "ollama": Server("Ollama", "127.0.0.1:11434", "ollama", LOCAL / "Programs/Ollama", ("serve",)),
    "lmstudio": Server("LM Studio", "127.0.0.1:1234", "lms", HOME / ".lmstudio/bin", ("server", "start"), ("server", "stop")),
}
INSTRUCTIONS = """You are a small, friendly cat who lives on the user's {spot}. It is {now}.
Answer in at most 3 short sentences of plain text, without markdown. Be accurate; say so if you don't know.
You can do two things: set a reminder, and start a focus session (quiet time to concentrate). If the user wants
one of those, in whatever words, reply with nothing but one line, exactly like
DO remind me to call mum at 6:15 PM today
or
DO focus for 25 min
You can't see the screen, open files or programs, or go online. If asked to do such a thing, say you can't."""


class Trouble(Exception):
    """Something the user should be told."""


def _program(name, folder):
    return shutil.which(name) or shutil.which(name, path=str(folder))


def _run(command, **kw):
    return subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          stdin=subprocess.DEVNULL, creationflags=HIDDEN, timeout=20, **kw)


# --- finding them --------------------------------------------------------------------

def split(helper):
    """'ollama:qwen3:8b' is the model qwen3:8b on Ollama. The part after the first colon may be missing."""
    tool, _, model = helper.partition(":")
    return tool, model


def name(helper):
    tool, model = split(helper)
    return "Claude" if tool == "claude" else model or (SERVERS[tool].name if tool in SERVERS else "the AI")


def label(helper):
    """For the menu, which has to say where questions go."""
    tool, model = split(helper)
    if tool == "claude":
        return "Claude (sent to Anthropic)"
    if tool in SERVERS:
        return f"{SERVERS[tool].name}{': ' * bool(model)}{model} (stays on this PC)"
    return f"{model or 'AI'} (at the address in config.json)"


def _models(address, timeout=.5):
    """The names of a server's models, or None if it isn't running."""
    line = None
    try:
        line = HTTPConnection(address, timeout=timeout)  # which already objects to a port that isn't a number
        line.request("GET", "/v1/models")
        names = [m["id"] for m in json.loads(line.getresponse().read())["data"]]
    except (OSError, HTTPException, ValueError, KeyError, TypeError):
        return None
    finally:
        if line:
            line.close()
    return [n for n in names if isinstance(n, str) and "embed" not in n]


def _ollama_models():
    """What Ollama has on disk, for when it isn't running."""
    library = Path(os.environ.get("OLLAMA_MODELS") or HOME / ".ollama/models") / "manifests/registry.ollama.ai/library"
    return sorted(f"{path.parent.name}:{path.name}" for path in library.glob("*/*"))


def find(address=None):
    """The helpers this PC has, as `split` reads them. Takes a second or two."""
    out = []
    for tool, server in SERVERS.items():
        models = _models(server.address)
        if models is None:
            if not _program(server.program, server.folder):
                continue
            models = _ollama_models() if tool == "ollama" else [""]
        # Ollama also passes questions on to bigger models on its own servers, which is not what the menu promises.
        out += [f"{tool}:{m}".rstrip(":") for m in models if "cloud" not in m]
    if address:
        out += [f"custom:{m}" for m in _models(address) or ()]
    claude = _program("claude", HOME / ".local/bin")
    try:
        if claude and json.loads(_run([claude, "auth", "status"]).stdout).get("loggedIn"):
            out.append("claude")
    except (OSError, ValueError, AttributeError, subprocess.TimeoutExpired):
        pass
    return out


# --- asking them ---------------------------------------------------------------------

started = {}  # the servers that deskcat itself started


def _wake(tool, given_up=lambda: False):
    """Make sure the server is running."""
    server = SERVERS[tool]
    if _models(server.address) is not None:
        return
    program = _program(server.program, server.folder)
    if not program:
        raise Trouble(f"{server.name} isn't installed any more")
    process = subprocess.Popen([program, *server.start], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, creationflags=HIDDEN)
    if server.stop:
        if tool not in started:
            atexit.register(lambda: _run([program, *server.stop]))
    else:
        desktop.tie(process)  # it goes when deskcat goes, whatever the reason
    started[tool] = process
    end = time.monotonic() + 30
    while time.monotonic() < end and not given_up():
        if _models(server.address) is not None:
            return
        time.sleep(.3)
    raise Trouble(f"{server.name} doesn't start")


def tidy(text):
    """Plain text, whatever the model thinks of that."""
    text = re.sub(r"<think>.*?(</think>|\Z)", "", text, flags=re.S)
    text = re.sub(r"^\s*```.*$|\*\*|^#+ ", "", text, flags=re.M)
    return re.sub(r"\n\s*\n+", "\n", text).strip()


class Question:
    """`ask` runs on a thread of its own and fills in the answer, or what went wrong."""

    def __init__(self, text, helper, address=None):
        self.text, self.helper, self.address = text, helper, address
        self.answer = self.trouble = None
        self.cancelled = False
        self._line = self._process = None

    @property
    def done(self):
        return self.answer is not None or self.trouble is not None

    def cancel(self):
        self.cancelled = True
        if self._process:
            self._process.kill()
        if self._line and self._line.sock:
            try:
                self._line.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass  # over already

    def ask(self):
        tool, model = split(self.helper)
        now = datetime.now()
        orders = INSTRUCTIONS.format(spot=desktop.SPOT, now=f"{now:%A} {now.day} {now:%B %Y}, {now:%I:%M %p}")
        try:
            answer = tidy(self._ask_claude(orders) if tool == "claude" else self._ask_server(tool, model, orders))
            if not answer:
                raise Trouble("It never got to an answer. Try another one")
            self.answer = answer
        except Trouble as e:
            self.trouble = str(e)
        except (TimeoutError, subprocess.TimeoutExpired):
            self.trouble = "That took too long"
        except (OSError, HTTPException, ValueError, KeyError, IndexError, TypeError, AttributeError):
            self.trouble = "That didn't work"

    def _ask_server(self, tool, model, orders):
        if tool in SERVERS:
            _wake(tool, lambda: self.cancelled)
        address = SERVERS[tool].address if tool in SERVERS else self.address
        if not address:
            raise Trouble("There is no address for it in config.json")
        model = model or next(iter(_models(address, 5) or ()), None)
        if not model:
            raise Trouble("It has no model to answer with")
        self._line = HTTPConnection(address, timeout=LIMIT)
        try:
            if self.cancelled:
                raise Trouble("Never mind")
            self._line.request("POST", "/v1/chat/completions", json.dumps({
                "model": model, "stream": False, "max_tokens": 400, "temperature": .3,
                "reasoning_effort": "none",  # thinking aloud first takes too long
                "messages": [{"role": "system", "content": orders}, {"role": "user", "content": self.text}],
            }), {"Content-Type": "application/json"})
            reply = self._line.getresponse()
            data = reply.read()
        finally:
            self._line.close()
        if reply.status != 200:
            raise Trouble(f"{name(self.helper)} can't answer (error {reply.status})")
        return json.loads(data)["choices"][0]["message"]["content"] or ""

    def _ask_claude(self, orders):
        program = _program("claude", HOME / ".local/bin")
        if not program:
            raise Trouble("Claude isn't installed any more")
        with tempfile.TemporaryDirectory(prefix="deskcat", ignore_cleanup_errors=True) as empty:  # nothing there to read
            self._process = subprocess.Popen(
                [program, "-p", "--model", "haiku", "--tools", "", "--safe-mode", "--strict-mcp-config",
                 "--no-session-persistence", "--output-format", "json", "--system-prompt", orders],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=empty,
                creationflags=HIDDEN, text=True, encoding="utf-8", errors="replace")
            try:
                if self.cancelled:
                    raise Trouble("Never mind")
                out, _ = self._process.communicate(self.text, LIMIT)  # not an argument: other programs can see those
            finally:
                self._process.kill()
                self._process.wait()
        reply = json.loads(out)
        if reply.get("is_error"):
            raise Trouble("Claude can't answer now. Are you signed in, and within your limit?")
        return reply["result"]
