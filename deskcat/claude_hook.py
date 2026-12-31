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
from deskcat.watch import stem, tab, window_of  # noqa: E402

LONG = 30
JUST = 60  # seconds in which the agent's own words, through the cat, make "finished" old news
SAY = "mcp__deskcat__say"  # the tool, as hooks know it
ASK = "AskUserQuestion"  # the one Claude Code asks the user to pick something with
COMMANDS = ("Bash", "PowerShell")  # the ones that run a command
ALLOW, DENY = "Allow once", "Deny"
DENIED = "The user denied this. Don't try to do the same in another way without asking them."
SETTLE = 4  # seconds in which the window a session is in ought to be known
PATIENCE = 3600  # seconds a hook may wait for the user's answer
EXE = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Programs" / "deskcat" / "deskcat.exe"  # where `install` puts it


class Agent(NamedTuple):
    name: str
    home: Path
    settings: str  # the file in there that hooks are listed in
    events: dict  # {event: which of its kind, or None}
    word: str = ""  # added to the command, to tell whose hook it is
    call: str = ""  # what its shell needs in front of a program in quotes
    switch: str = "allow"  # the setting for answering its requests to run a command in the bubble


CLAUDE = Agent("Claude", Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude"), "settings.json",
               {"UserPromptSubmit": None, "Stop": None, "Notification": "permission_prompt", "PostToolUse": f"{SAY}|{ASK}", "PermissionRequest": "|".join((ASK, *COMMANDS))})
CODEX = Agent("Codex", Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex"), "hooks.json",
              {"UserPromptSubmit": None, "Stop": None, "PermissionRequest": None, "PostToolUse": SAY}, "codex", "& ", "allow_codex")  # on Windows it runs hooks in PowerShell


def handle(event, home=HOME, now=None, agent=CLAUDE):
    """Returns what to tell the agent, if anything."""
    now = now or time.time()
    started = _started(event.get("session_id"), home)
    origin = f"{agent.name} {event.get('session_id')}"
    project = Path(event.get("cwd") or ".").name
    kind = event.get("hook_event_name")
    if agent is CLAUDE and (kind in ("UserPromptSubmit", "Stop") or kind == "PostToolUse" and event.get("tool_name") == ASK):
        questions.drop(event.get("session_id"), home)
    if kind == "PermissionRequest":
        if _wanted(agent.switch, home) and event.get("tool_name") in COMMANDS:
            _settle(started)
        reviewer = "user" if agent is CLAUDE else _reviewer(event.get("transcript_path"))
        if reviewer not in ("user", None):
            return None  # Codex has something else decide, and that is asked after us
        window = _window(started)
        if any(_wanted(s, home) for s in ("answer", agent.switch)) and desktop.already_running():
            other_tab = _other_tab(window)
            asks = _question(event) if agent is CLAUDE and event.get("tool_name") == ASK else _permission(event, agent, window, other_tab) if reviewer else None
            if asks and _wanted(asks["switch"], home):
                return _ask(event, f"{agent.name}: {project}", window, origin, home, other_tab=other_tab, **asks)
        if agent is CLAUDE:
            return None  # it sends a notification as well, if it is kept waiting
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
        if questions.pending(event.get("session_id"), home) and (questions.in_other_tab(event.get("session_id"), home) or not (window and window == desktop.focused())):
            return None  # the bubble has the question itself
        post(f"{agent.name}: {project}", "needs your permission", False, home=home, window=window, origin=origin)
    return None


def _question(event):
    """What `_ask` needs for a question with options, or None if it can't be answered in the bubble."""
    if fitting := questions.fits(event.get("tool_input")):
        question, options = fitting
        return {"switch": "answer", "question": question, "options": options, "unanswered": "needs your answer",
                "says": lambda picked: {"behavior": "allow", "updatedInput": {**event["tool_input"], "answers": {question: picked}}}}
    return None


def _permission(event, agent, window, other_tab):
    """The same for a command it wants to run. Only if the user has left the window, or its tab, as it is asked there once they are back."""
    code = questions.command(event.get("tool_input")) if event.get("tool_name") in COMMANDS else None
    def back():
        return desktop.focused() == window and not other_tab()

    if not code or not window or back():
        return None
    return {"switch": agent.switch, "question": "wants to run this:", "code": code, "options": [(ALLOW, ""), (DENY, "")], "unanswered": "needs your permission",
            "over": lambda: back() or not desktop.already_running(),
            "says": {ALLOW: {"behavior": "allow"}, DENY: {"behavior": "deny", "message": DENIED}}.get}


def _ask(event, title, window, origin, home, switch, question, options, unanswered, says, other_tab, over=lambda: False, code=None):
    """Wait for the user to answer in the bubble.

    Claude Code asks in its own window meanwhile, and goes on without us if that is answered. Codex only asks there once we have ended
    without an answer, so with that `over` has to say when the user is back.
    """
    above = _callers()
    picked = questions.wait(event.get("session_id"), title, question, options, window, PATIENCE - 60, lambda: over() or any(map(desktop.has_ended, above)), home,
                            other_tab, code=code, switch=switch, origin=origin)
    if picked is False:  # so that it isn't forgotten
        post(title, unanswered, False, home=home, window=window, origin=origin)
    decision = says(picked) if picked else None
    return {"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": decision}} if decision else None


def _wanted(switch, home):
    try:
        have = json.loads((home / "config.json").read_text("utf-8"))
        return have.get(switch) is True and have.get("messages") is not False
    except (OSError, ValueError, AttributeError):
        return False


def _reviewer(transcript):
    """Who decides on what Codex asks permission for, from its notes on the session: "user", or something automatic. None if they don't say."""
    try:
        with open(transcript, "rb") as f:
            size, look = f.seek(0, os.SEEK_END), 1 << 18
            while True:  # the latest is what counts, and these files get big
                f.seek(max(0, size - look))
                if said := re.findall(rb'"approvals_reviewer":\s*"(\w+)"', f.read()):
                    return said[-1].decode()
                if look >= size or look > 1 << 26:
                    return None
                look *= 8
    except (OSError, TypeError, ValueError):
        return None


def _other_tab(window):
    """A function that says whether the user is in this window, but in another tab than the agent."""
    line = _line()
    shown = tab(line[-1], window) if line and window else None

    def other():
        if not shown or desktop.focused() != window or shown():
            return False
        time.sleep(.15)  # the title of the window is a moment behind when that of the tab changes
        return desktop.focused() == window and not shown()
    return other


def _callers():
    """The processes from the one that started us up to the agent, to follow. When one of them ends, nobody is listening any more."""
    return [p for p in map(desktop.open_process, _line()) if p]


def _line():
    """Their ids, the agent's last."""
    running, pid, found = desktop.processes(), os.getpid(), []
    while len(found) < 6 and pid in running and running[pid][0] in running:
        pid = running[pid][0]
        found.append(pid)
        if stem(running[pid][1]) in ("claude", "node", "codex"):
            return found
    return []


def said(session, home, now=None):
    """The agent has just spoken through the cat, in this session."""
    started = _started(session, home)
    if started.exists():
        started.write_text(" ".join([*started.read_text().split()[:2], str(now or time.time())]))


def _started(session, home):
    """Where a session's turn is noted: when it began, the window it was asked in, and when the agent last spoke."""
    return home / "claude" / "".join(c for c in str(session) if c.isalnum() or c == "-")


def _settle(started):
    """Give the hook that notes the window a moment. It runs in the background, and may be slower than an agent in a hurry."""
    until = time.monotonic() + SETTLE
    while not started.exists() and time.monotonic() < until:
        time.sleep(.05)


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


def _command(agent, waits=False):
    start, *script = ourselves()
    does = f'"{Path(__file__).resolve().as_posix()}"' if script else "hook"  # deskcat.exe has no Python to run this file with
    # PowerShell only waits for deskcat.exe if it is to get its output, and without that the way to the user's window is lost.
    wait = f" | Out-{'String' if waits else 'Null'}" if agent.call and not script else ""
    return f'{agent.call}"{start}" {does} {agent.word}'.strip() + wait


def _is_ours(entry):
    return any(re.search(r'deskcat/claude_hook\.py|deskcat[^/]*\.exe" hook( codex)?( \| Out-(Null|String))?$', str(h.get("command"))) for h in entry.get("hooks", []))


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
        # It has something to say to the agent. Codex doesn't ask the user meanwhile, so there only if they want this.
        waits = event == "PermissionRequest" and (agent is CLAUDE or _wanted(agent.switch, HOME))
        if on:
            entries.append({**({"matcher": matcher} if matcher else {}),
                            "hooks": [{"type": "command", "command": _command(agent, waits), "timeout": PATIENCE if waits else 10,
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
