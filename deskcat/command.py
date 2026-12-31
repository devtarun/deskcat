"""For scripts, scheduled jobs and AI agents: `say` something through the cat, have it `do` a trick, or serve both over MCP.

They leave a file for the cat that is out (`inbox.py`), so this is over at once and needs no window.
"""

import argparse
import json
import os
import sys
from functools import partial

from . import __version__, desktop, inbox
from .watch import window_of

TRICKS = {"come": "Come here", "nap": "Nap time", "eat": "Eat", "drink": "Drink", "climb": "Climb",
          "icon": "Take an icon", "scratch": "Scratch", "ball": "Play ball"}  # by their names in the menu
SAY = "Show a message in the cat's speech bubble, until the user dismisses it"
DO = "Have the cat do a trick, unless the user has switched it off or is concentrating"
# In MCP's words.
TOOLS = [
    {"name": "say", "description": SAY + ". Use it to say that something is finished, or needs the user.", "inputSchema": {
        "type": "object", "required": ["title"], "properties": {
            "title": {"type": "string", "description": "What it is about, in a few words"},
            "detail": {"type": "string", "description": "What happened, in a sentence"},
            "failed": {"type": "boolean", "description": "Whether it is bad news"}}}},
    {"name": "do", "description": DO + ".", "inputSchema": {
        "type": "object", "required": ["trick"], "properties": {"trick": {"type": "string", "enum": list(TRICKS)}}}}]


class Refused(Exception):
    """With the reason, for whoever asked."""


def say(title, detail="", failed=False):
    session = os.environ.get("CLAUDE_CODE_SESSION_ID")
    answer = _say(window_of(os.getpid()), title, detail, failed, f"Claude {session}" if session else None)
    if session:  # Claude Code ran this as a command, which its hook for the tool misses
        from . import claude_hook
        try:
            claude_hook.said(session, inbox.HOME)
        except OSError:
            pass  # it has been said, which is what counts
    return answer


def _say(window, title, detail="", failed=False, origin=None):
    """The window is what clicking the message brings up."""
    if not isinstance(title, str) or not isinstance(detail, str) or not title.strip():
        raise Refused("Give the cat something to say")
    inbox.post(title.strip(), detail.strip(), not failed, window=window, called=True, origin=origin)
    return "The cat will show it" if desktop.already_running() else "The cat isn't out. It will show this if it is let out in the next 12 hours"


def do(trick):
    if trick not in TRICKS:
        raise Refused(f"The cat can: {', '.join(TRICKS)}")
    if not desktop.already_running():
        raise Refused("The cat isn't out")
    inbox.request(trick)
    return "The cat has been asked"


# --- on the command line -----------------------------------------------------------------

def run(args):
    if list(args[:1]) == ["hook"]:  # how Claude Code and Codex call the program; with Python they run claude_hook.py itself
        from .claude_hook import main
        main(*args[1:2])
        return
    desktop.join_console()
    parser = argparse.ArgumentParser("deskcat", description="Without any arguments, lets the cat out.")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("say", help=SAY)
    one.add_argument("title")
    one.add_argument("detail", nargs="?", default="")
    one.add_argument("--failed", action="store_true", help="show it as bad news")
    commands.add_parser("do", help=DO).add_argument("trick", choices=TRICKS)
    commands.add_parser("mcp", help="serve say and do to an AI agent, over MCP on standard input and output")
    commands.add_parser("install", help="copy this program to where it stays, and let the cat out; again to update it")
    commands.add_parser("uninstall", help="remove it from there, and undo connect and autostart")
    agents = "claude", "codex"
    commands.add_parser("connect", help="let an AI agent use the cat: adds an MCP server, a skill and hooks").add_argument("agent", choices=agents)
    commands.add_parser("disconnect", help="undo that, for one agent or all").add_argument("agent", nargs="?", choices=agents)
    commands.add_parser("autostart", help="whether the cat comes out when you sign in").add_argument("switch", choices=("on", "off"))
    given = vars(parser.parse_args(args))
    command = given.pop("command")
    if not desktop.READY:
        sys.exit("deskcat only runs on Windows and Linux so far.")
    if command == "mcp":
        serve(sys.stdin, sys.stdout)
        return
    try:
        if command in ("say", "do"):
            print({"say": say, "do": do}[command](**given))
        else:
            from . import connect  # only now, as saying something should be quick
            print(getattr(connect, command)(**given))
    except Refused as e:
        sys.exit(str(e))


def start():
    """What run.pyw and `python -m deskcat` do."""
    if sys.argv[1:]:
        run(sys.argv[1:])
    else:
        from .app import main  # only now, as Tk takes a while to load
        main()


# --- over MCP ------------------------------------------------------------------------------

def serve(lines, out):
    """Answer JSON-RPC, a line each way, until the agent hangs up."""
    for stream in (lines, out):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", newline="\n")
    window = window_of(os.getpid())  # now, as the user has only just started the agent and is still there
    for line in lines:
        if line.strip() and (reply := answer(line, window)):
            out.write(json.dumps(reply) + "\n")
            out.flush()


def answer(line, window=None):
    """The reply to one message, or None if it doesn't want one."""
    try:
        message = json.loads(line)
    except ValueError:
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Not JSON"}}
    if not isinstance(message, dict) or "method" not in message:
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Not a request"}}
    if "id" not in message:
        return None
    reply, params = {"jsonrpc": "2.0", "id": message["id"]}, message.get("params")
    params = params if isinstance(params, dict) else {}
    match message["method"]:
        case "initialize":
            reply["result"] = {"protocolVersion": params.get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {}},
                               "serverInfo": {"name": "deskcat", "version": __version__}}
        case "ping":
            reply["result"] = {}
        case "tools/list":
            reply["result"] = {"tools": TOOLS}
        case "tools/call":
            tool = {"say": partial(_say, window or window_of(os.getpid())), "do": do}.get(params.get("name"))
            try:
                if not tool:
                    raise Refused("There are only two tools: say and do")
                text, bad = tool(**(params.get("arguments") or {})), False
            except Refused as e:
                text, bad = str(e), True
            except (TypeError, OSError):  # not the arguments it takes, or nowhere to write
                text, bad = "That didn't work", True
            reply["result"] = {"content": [{"type": "text", "text": text}], "isError": bad}
        case _:
            reply["error"] = {"code": -32601, "message": "No such method"}
    return reply
