"""Puts deskcat, as one program, in its place, or takes it away again, and connects the cat to Claude Code and Codex. Run from the command line; no Tk in here.

Connecting an agent takes three things: the MCP server (command.py), a skill that says when to use it, and the hooks
(claude_hook.py). Each says what it changed. Something called deskcat that isn't ours is left alone, here and when disconnecting.
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import NamedTuple

from . import claude_hook, desktop, helpers, inbox
from .claude_hook import EXE, ourselves
from .command import Refused

EDITION = ""  # what a build with more in it than this one calls itself, so that this one won't replace it
MARK = "<!-- Written by deskcat, which replaces it when connecting and removes it when disconnecting. -->"
OURS = re.compile(r'''deskcat[^\\/"]*\.exe|deskcat[^\\/"]*[\\/]+run\.pyw|/deskcat/deskcat(?![\w./-])|/deskcat-linux[^/"\s]*''', re.I)
SKILL = """---
name: deskcat
description: Speak to the user through deskcat, the pixel-art cat on their {spot}. Use it when something they are waiting for ends or fails while they may be looking elsewhere, when you need a decision from them, and when they mention the cat.
---

{mark}

The cat shows a short message in a speech bubble that stays until the user dismisses it, so it reaches them in any window.

Use the `say` and `do` tools of the `deskcat` MCP server. Without them, run{how}:

    {command} say "Tests" "3 of 210 failed" --failed
    {command} do ball

**Say something when**
- a long job has a result: a build, a test run, a deployment, a download
- something failed, and they would want to know now (with `failed`)
- you can't go on without a decision
- the user asks for it: "tell me when...", "have the cat..."

**Don't**
- announce small steps, or anything they are watching you do
- say only that you are done or need permission: the cat notices that by itself
- put passwords, tokens, or private details in a message, as anyone near the screen can read it

**How**
- Title: what it is about, in a few words. Detail: the outcome, in one short sentence.
- A new message replaces the last one with the same title, so keep to one title for one job.
- `do` has the cat do a trick: come, nap, eat, drink, climb, icon, scratch or ball. Only when the user asks for one.
- If the cat isn't out, don't try again and don't start it. The message waits for it.
"""


class Tool(NamedTuple):
    name: str
    program: str
    agent: claude_hook.Agent
    skills: Path
    scope: tuple = ()  # for adding a server for all projects, rather than this one


TOOLS = {
    "claude": Tool("Claude Code", "claude", claude_hook.CLAUDE, claude_hook.CLAUDE.home / "skills", ("--scope", "user")),
    "codex": Tool("Codex", "codex", claude_hook.CODEX, Path.home() / ".agents" / "skills"),
}


def _find(tool):
    return helpers._program(tool.program, Path.home() / ".local/bin")


def _ask(program, *words):
    """(whether it went well, what it said) of a command of the agent's own."""
    try:
        run = helpers._run([program, *words], cwd=Path.home())  # away from any project, which may have servers of its own
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, str(e)
    return run.returncode == 0, (run.stdout + run.stderr).strip()


# --- the three things. Each returns what it did, or raises Refused -----------------------------

def _is_ours(said):
    """Whether that server is a deskcat. This very copy is, whatever the folder it is in is called."""
    this = rf'''(?<![^\s"'\[]){re.escape(ourselves()[-1])}(?![^\s"',\]])'''  # all of the path, not the start of a longer one
    return bool(OURS.search(said) or re.search(this, said.replace("\\", "/"), re.I))


def _server(tool, on):
    program = _find(tool)
    if not program:
        if on:
            raise Refused(f"No MCP server added, as the `{tool.program}` command can't be found")
        return None
    there, said = _ask(program, "mcp", "get", "deskcat")
    if there and not _is_ours(said):
        if on:
            raise Refused("There is another MCP server called deskcat already. It was left alone")
        return None
    if there:
        gone, said = _ask(program, "mcp", "remove", *tool.scope, "deskcat")
        if not gone:
            raise Refused(f"The MCP server couldn't be removed: {said}")
    if on:
        words = [*ourselves(), "mcp"]
        added, said = _ask(program, "mcp", "add", *tool.scope, "deskcat", "--", *words)
        if not added:
            raise Refused(f"The MCP server couldn't be added: {said}")
        return f"MCP server deskcat: {' '.join(words)}"
    return "MCP server deskcat removed" if there else None


def _skill(tool, on):
    path = tool.skills / "deskcat" / "SKILL.md"
    if path.exists() and MARK not in path.read_text("utf-8", "replace"):
        if on:
            raise Refused(f"There is another skill called deskcat already. It was left alone: {path}")
        return None
    if on:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(SKILL.format(mark=MARK, spot=desktop.SPOT, how=" (in PowerShell, with `&` in front)" * bool(desktop.CALL),
                                     command=" ".join(f'"{word}"' for word in ourselves())), "utf-8", newline="\n")
        return f"Skill: {path}"
    if not path.exists():
        return None
    path.unlink()
    try:
        path.parent.rmdir()
    except OSError:
        pass  # the user keeps something else in there
    return f"Skill removed: {path}"


def _hooks(tool, on):
    path = tool.agent.home / tool.agent.settings
    if not on and not claude_hook.installed(agent=tool.agent):
        return None
    try:
        claude_hook.set_installed(on, agent=tool.agent)
    except (OSError, ValueError, AttributeError, TypeError):
        raise Refused(f"Hooks unchanged, as {path} can't be read or written") from None
    return f"Hooks {'in' if on else 'removed from'} {path}" + (", for when it is done or needs you" if on else "")


def _each(tool, on):
    """(what was done, what was not) to connect or disconnect one agent."""
    done, not_done = [], []
    for part in (_server, _skill, _hooks):
        try:
            if did := part(tool, on):
                done.append(did)
        except Refused as e:
            not_done.append(str(e))
        except OSError as e:
            not_done.append(f"{part.__name__[1:].capitalize()}: {e}")
    return done, not_done


# --- the commands --------------------------------------------------------------------------------

def connect(agent):
    tool = TOOLS[agent]
    if not _find(tool) and not tool.agent.home.exists():
        raise Refused(f"{tool.name} isn't on this PC")
    done, not_done = _each(tool, True)
    lines = [f"Connected to {tool.name}:" if done else f"Not connected to {tool.name}:", *(f"  {d}" for d in done), *(f"  ! {n}" for n in not_done)]
    if done:
        lines.append(f"Restart {tool.name} for it to notice.")
        if agent == "codex":
            lines.append("Then type /hooks there and trust deskcat's, or Codex won't run them.")
    if not_done:
        raise Refused("\n".join(lines))
    return "\n".join(lines)


def disconnect(agent=None):
    lines, failed = [], False
    for name in [agent] if agent else TOOLS:
        done, not_done = _each(TOOLS[name], False)
        lines += [f"{TOOLS[name].name}: {d}" for d in done] + [f"{TOOLS[name].name}: ! {n}" for n in not_done]
        failed = failed or bool(not_done)
    if failed:
        raise Refused("\n".join(lines))
    return "\n".join(lines) or "There was nothing to disconnect"


def autostart(switch):
    desktop.set_autostart(switch == "on")
    return "The cat will come out when you sign in" if switch == "on" else "The cat won't come out by itself"


def install(wait=15):
    """Copy this program to where it stays, and let the cat out. Doing it again updates it."""
    if not getattr(sys, "frozen", False):
        raise Refused("Only the download needs installing. With Python, just start run.pyw")
    if desktop.already_running():
        raise Refused("The cat is out. Right-click it, choose Goodbye, and try again")
    source, lines = Path(sys.executable), []
    if not (EXE.exists() and EXE.samefile(source)):
        update, beside = EXE.exists(), _beside()
        if update and beside.exists() and (there := beside.read_text("utf-8")) != EDITION:
            raise Refused(f"{there} is installed, and this would replace it. If that is what you want, uninstall it first")
        EXE.parent.mkdir(parents=True, exist_ok=True)
        _tidy()
        new = EXE.with_name("new.tmp")
        shutil.copyfile(source, new)
        new.chmod(0o755)  # which a download isn't on Linux, and Windows doesn't care
        if update:  # an agent may be using it, and a program that runs can be renamed but not replaced
            EXE.rename(EXE.with_name(f"old-{time.time_ns()}.tmp"))
        new.rename(EXE)
        if EDITION:
            beside.write_text(EDITION, "utf-8")
        _tidy()
        lines.append(f"{'Updated' if update else 'Installed in'} {EXE}")
    try:
        if place := desktop.add_shortcut(EXE):
            lines.append(f"Added to {place}")
    except OSError:
        lines.append("It couldn't be added to your other apps")
    desktop.launch(EXE)
    until = time.monotonic() + wait
    while not desktop.already_running():
        if time.monotonic() > until:
            raise Refused("\n".join([*lines, "The cat didn't come out. " + desktop.HINT]))
        time.sleep(.2)
    return "\n".join([*lines, "The cat is out"])


def uninstall():
    """Undo `install`, `connect` and `autostart`. The user's settings stay."""
    if not getattr(sys, "frozen", False):
        raise Refused("Only the download can be uninstalled. With Python, run disconnect and autostart off, and delete the folder")
    if desktop.already_running():
        raise Refused("The cat is out. Right-click it, choose Goodbye, and try again")
    try:
        lines = [disconnect()]
    except Refused as e:  # an agent would go on calling a program that is gone
        raise Refused(f"{e}\nThe rest was left in place, so that nothing breaks. Put this right and try again") from None
    if desktop.autostart_enabled(EXE) or desktop.autostart_enabled(sys.executable):  # and not another copy of the user's
        desktop.set_autostart(False)
        lines.append("It won't come out when you sign in any more")
    if desktop.sight() in ("on", "waiting"):
        try:
            desktop.set_sight(False)
            lines.append("It can't see your windows any more")
        except OSError:
            lines.append("Its GNOME extension couldn't be removed. Do that in GNOME's own app for extensions")
    try:
        if place := desktop.remove_shortcut(EXE):
            lines.append(f"Removed from {place}")
    except OSError:
        lines.append("It couldn't be removed from your other apps")
    if inbox.HOME.exists():
        lines.append(f"Your settings are still in {inbox.HOME}. Delete that folder to forget them too")
    if EXE.exists():
        # Last, as this may be the very program that is running, which then finds no more of itself to load.
        lines.append(f"Removed {EXE}" if _remove() else f"{EXE.parent} couldn't be removed. Delete it yourself")
    return "\n".join(lines)


def _beside():
    """Where another edition than this one leaves its name."""
    return EXE.with_name("edition.txt")


def _remove():
    """A program that runs can't be deleted, only moved: then it goes to the temporary files, which Windows clears."""
    try:
        for path in (*EXE.parent.glob("*.tmp"), *EXE.parent.glob(_beside().name), EXE):
            try:
                path.unlink()
            except PermissionError:
                os.replace(path, Path(tempfile.gettempdir(), f"deskcat-removed-{time.time_ns()}.tmp"))
        EXE.parent.rmdir()
    except OSError:
        pass  # the user may keep something else in the folder
    return not EXE.exists()


def _tidy():
    """Throw away older versions that nothing uses any more."""
    for path in EXE.parent.glob("*.tmp"):
        try:
            path.unlink()
        except OSError:
            pass
