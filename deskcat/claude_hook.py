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

from deskcat import desktop, questions  # noqa: E402
from deskcat.inbox import HOME, claim, post, spoken  # noqa: E402
from deskcat.watch import stem, window_of  # noqa: E402

LONG = 30
JUST = 60  # seconds in which the agent's own words, through the cat, make "finished" old news
SAY = "mcp__deskcat__say"  # the tool, as hooks know it
ASK = "AskUserQuestion"  # the one Claude Code asks the user to pick something with
PATIENCE = 3600  # seconds a hook may wait for the user's answer
EXE = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Programs" / "deskcat" / "deskcat.exe"  # where `install` puts it


class Agent(NamedTuple):
    name: str
    home: Path
    settings: str  # the file in there that hooks are listed in
    events: dict  # {event: which of its kind, or None}
    word: str = ""  # added to the command, to tell whose hook it is
    call: str = ""  # what its shell needs in front of a program in quotes


CLAUDE = Agent("Claude", Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude"), "settings.json",
               {"UserPromptSubmit": None, "Stop": None, "Notification": "permission_prompt", "PostToolUse": f"{SAY}|{ASK}", "PermissionRequest": ASK})
CODEX = Agent("Codex", Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex"), "hooks.json",
              {"UserPromptSubmit": None, "Stop": None, "PermissionRequest": None, "PostToolUse": SAY}, "codex", "& ")  # on Windows it runs hooks in PowerShell


def handle(event, home=HOME, now=None, agent=CLAUDE):
    """Returns what to tell the agent, if anything."""
    now = now or time.time()
    started = _started(event.get("session_id"), home)
    origin = f"{agent.name} {event.get('session_id')}"
    project = Path(event.get("cwd") or ".").name
    kind = event.get("hook_event_name")
    if agent is CLAUDE and (kind in ("UserPromptSubmit", "Stop") or kind == "PostToolUse" and event.get("tool_name") == ASK):
        questions.drop(event.get("session_id"), home)
    if agent is CLAUDE and kind == "PermissionRequest":
        return _ask(event, f"{agent.name}: {project}", _window(started), origin, home)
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
        window = _window(started)
        if questions.pending(event.get("session_id"), home) and not (window and window == desktop.focused()):
            return None  # the bubble has the question itself
        post(f"{agent.name}: {project}", "needs your permission", False, home=home, window=window, origin=origin)
    return None


def _ask(event, title, window, origin, home):
    """Wait for the user to answer in the bubble. Claude Code asks in its own window meanwhile, and goes on without us if that is answered."""
    asked = event.get("tool_input")
    fitting = event.get("tool_name") == ASK and questions.fits(asked)
    if not fitting or not _wanted(home) or not desktop.already_running():
        return None
    question, options = fitting
    above = _callers()
    picked = questions.wait(event.get("session_id"), title, question, options, window, PATIENCE - 60, lambda: any(map(desktop.has_ended, above)), home)
    if picked is False:  # so that it isn't forgotten
        post(title, "needs your answer", False, home=home, window=window, origin=origin)
    if not picked:
        return None
    return {"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": {
        "behavior": "allow", "updatedInput": {**asked, "answers": {question: picked}}}}}


def _wanted(home):
    try:
        have = json.loads((home / "config.json").read_text("utf-8"))
        return have.get("answer") is True and have.get("messages") is not False
    except (OSError, ValueError, AttributeError):
        return False


def _callers():
    """The processes from the one that started us up to the agent, to follow. When one of them ends, nobody is listening any more."""
    running, pid, found = desktop.processes(), os.getpid(), []
    while len(found) < 6 and pid in running and running[pid][0] in running:
        pid = running[pid][0]
        found.append(pid)
        if stem(running[pid][1]) in ("claude", "node"):
            return [p for p in map(desktop.open_process, found) if p]
    return []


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
        waits = agent is CLAUDE and event == "PermissionRequest"  # it has something to say to the agent, which asks the user meanwhile
        if on:
            entries.append({**({"matcher": matcher} if matcher else {}),
                            "hooks": [{"type": "command", "command": _command(agent), "timeout": PATIENCE if waits else 10,
                                       # deskcat.exe takes a second to unpack itself, which needn't be waited for
                                       **({"async": True} if getattr(sys, "frozen", False) and not waits else {})}]})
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
        # From the bytes, as Python would take them for the system's own encoding, and questions have to come back as they were.
        if answer := handle(json.loads(sys.stdin.buffer.read()), agent=CODEX if whose == "codex" else CLAUDE):
            print(json.dumps(answer), flush=True)
    except Exception:
        pass  # a cat must never get in the way


if __name__ == "__main__":
    main(*sys.argv[1:2])
