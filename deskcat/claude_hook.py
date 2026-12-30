"""Lets Claude Code and Codex tell the cat when they have finished, or need an answer.

They run this file as a hook, with the event as JSON on stdin, and Codex with "codex" after it.
`set_installed` adds it to the settings of either and takes it out again, leaving the rest alone.
The file keeps its name, as it is written down in settings already.
"""

import json
import os
import re
import sys
import time
from pathlib import Path
from typing import NamedTuple

if __name__ == "__main__":
    sys.path[0] = str(Path(__file__).resolve().parent.parent)

from deskcat.inbox import HOME, claim, post, spoken  # noqa: E402
from deskcat.watch import window_of  # noqa: E402

LONG = 30
JUST = 60  # seconds in which the agent's own words, through the cat, make "finished" old news
SAY = "mcp__deskcat__say"  # the tool, as hooks know it
EXE = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Programs" / "deskcat" / "deskcat.exe"  # where `install` puts it


class Agent(NamedTuple):
    name: str
    home: Path
    settings: str  # the file in there that hooks are listed in
    events: dict  # {event: which of its kind, or None}
    word: str = ""  # added to the command, to tell whose hook it is
    call: str = ""  # what its shell needs in front of a program in quotes


CLAUDE = Agent("Claude", Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude"), "settings.json",
               {"UserPromptSubmit": None, "Stop": None, "Notification": "permission_prompt", "PostToolUse": SAY})
CODEX = Agent("Codex", Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex"), "hooks.json",
              {"UserPromptSubmit": None, "Stop": None, "PermissionRequest": None, "PostToolUse": SAY}, "codex", "& ")  # on Windows it runs hooks in PowerShell


def handle(event, home=HOME, now=None, agent=CLAUDE):
    now = now or time.time()
    started = _started(event.get("session_id"), home)
    origin = f"{agent.name} {event.get('session_id')}"
    project = Path(event.get("cwd") or ".").name
    kind = event.get("hook_event_name")
    if kind == "UserPromptSubmit":
        started.parent.mkdir(parents=True, exist_ok=True)
        started.write_text(f"{now} {window_of(os.getpid()) or 0}")  # the window the user is typing in
    elif kind == "PostToolUse" and event.get("tool_name") == SAY:
        said(event.get("session_id"), home, now)
        if title := (event.get("tool_input") or {}).get("title"):
            claim(title, origin, home)  # the tool itself doesn't know its session
    elif kind == "Stop" and started.exists():
        window, (start, _, *spoke) = _window(started), started.read_text().split()
        started.unlink()
        seconds = now - float(start)
        if seconds >= LONG and not (spoke and now - float(spoke[0]) < JUST):
            post(f"{agent.name}: {project}", f"finished in {spoken(seconds)}", home=home, window=window, origin=origin)
    elif kind in ("Notification", "PermissionRequest"):
        post(f"{agent.name}: {project}", "needs your permission", False, home=home, window=_window(started), origin=origin)


def said(session, home, now=None):
    """The agent has just spoken through the cat, in this session."""
    started = _started(session, home)
    if started.exists():
        started.write_text(" ".join([*started.read_text().split()[:2], str(now or time.time())]))


def _started(session, home):
    """Where a session's turn is noted: when it began, the window it was asked in, and when the agent last spoke."""
    return home / "claude" / "".join(c for c in str(session) if c.isalnum() or c == "-")


def _window(started):
    try:
        return int(started.read_text().split()[1]) or None
    except (OSError, IndexError, ValueError):
        return None


def ourselves():
    """The words that start deskcat, for others to write down. The installed .exe comes first, as a download may be thrown away."""
    if getattr(sys, "frozen", False):
        return [(EXE if EXE.exists() else Path(sys.executable)).as_posix()]
    python = Path(sys.executable)
    return [python.with_name(python.name.replace("pythonw", "python")).as_posix(), (Path(__file__).resolve().parent.parent / "run.pyw").as_posix()]


def _command(agent):
    start, *script = ourselves()
    does = f'"{Path(__file__).resolve().as_posix()}"' if script else "hook"  # deskcat.exe has no Python to run this file with
    # PowerShell only waits for deskcat.exe if it is to get its output, and without that the way to the user's window is lost.
    wait = " | Out-Null" if agent.call and not script else ""
    return f'{agent.call}"{start}" {does} {agent.word}'.strip() + wait


def _is_ours(entry):
    return any(re.search(r'deskcat/claude_hook\.py|deskcat[^/]*\.exe" hook( codex)?( \| Out-Null)?$', str(h.get("command"))) for h in entry.get("hooks", []))


def installed(path=None, agent=CLAUDE):
    try:
        hooks = json.loads((path or agent.home / agent.settings).read_text("utf-8-sig")).get("hooks", {})
        return any(_is_ours(e) for entries in hooks.values() for e in entries)
    except (OSError, ValueError, AttributeError):
        return False


def set_installed(on, path=None, agent=CLAUDE):
    """Raises ValueError rather than overwrite settings it can't read."""
    path = path or agent.home / agent.settings
    settings = json.loads(path.read_text("utf-8-sig")) if path.exists() else {}
    hooks = settings.setdefault("hooks", {})
    for event, matcher in agent.events.items():
        entries = [e for e in hooks.get(event, []) if not _is_ours(e)]
        if on:
            entries.append({**({"matcher": matcher} if matcher else {}),
                            "hooks": [{"type": "command", "command": _command(agent), "timeout": 10,
                                       # deskcat.exe takes a second to unpack itself, which needn't be waited for
                                       **({"async": True} if getattr(sys, "frozen", False) else {})}]})
        hooks[event] = entries
        if not entries:
            del hooks[event]
    if not hooks:
        del settings["hooks"]
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = path.with_suffix(".deskcat-tmp")
    draft.write_text(json.dumps(settings, indent=2, ensure_ascii=False) + "\n", "utf-8")
    draft.replace(path)


def main(whose=""):
    try:
        handle(json.load(sys.stdin), agent=CODEX if whose == "codex" else CLAUDE)
    except Exception:
        pass  # a cat must never get in the way


if __name__ == "__main__":
    main(*sys.argv[1:2])
