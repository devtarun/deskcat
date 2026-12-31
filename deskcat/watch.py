"""Notices when a command you ran in a terminal finishes. Nothing to install in the shell.

A command is a program whose parent is a shell you type into: one started by a terminal,
without being handed a script to run. Holding on to each one yields its exit code and
running time once it ends. Shell built-ins never start a program, so they go unseen.
"""

import re
import time
from pathlib import PureWindowsPath

from . import desktop
from .inbox import Message, spoken

LONG = 30  # seconds; anything quicker you were probably still watching
SHELLS = {"powershell", "pwsh", "cmd", "bash", "sh", "dash", "ksh", "zsh", "fish", "nu"}
TERMINALS = {"windowsterminal", "openconsole", "conhost", "explorer", "mintty", "code", "cursor", "windsurf",
             "wezterm-gui", "alacritty", "tabby", "hyper", "conemuc64", "idea64", "pycharm64", "webstorm64",
             "ptyxis-agent", "gnome-terminal-server", "kgx", "konsole", "xfce4-terminal", "mate-terminal", "lxterminal", "qterminal", "terminator", "tilix",
             "guake", "yakuake", "tilda", "terminology", "xterm", "urxvt", "st", "kitty", "foot", "ghostty", "codium", "zed-editor", "tmux: server", "zellij",
             "idea", "pycharm", "webstorm", "goland", "clion", "phpstorm", "rider", "rustrover"}
# Programs you sit in rather than wait for.
SESSIONS = {"claude", "codex", "gemini", "vim", "nvim", "nano", "emacs", "less", "more", "man", "ssh", "wsl", "tmux",
            "top", "htop", "btop", "lazygit", "psql", "mysql", "sqlite3", "ipython", "pythonw", "conhost", "ftp",
            "su", "vi", "view", "micro", "hx", "mc", "ranger", "tail", "watch", "journalctl", "gdb", "tmux: client", "screen", "zellij"}
ASKED = {"sudo", "doas"}  # these run another command, with the rights of an administrator
DETACHED = {"codex"}  # these work in a process that isn't below the terminal they are used in
REPLS = {"python", "python3", "py", "node", "irb", "ghci", "deno", "bun"}  # sessions unless given something to run
SERVERS = re.compile(r"(^|[\s:/\\.])(dev|serve|server|start|watch|runserver|preview|storybook)($|[\s:])|--watch|http\.server",
                     re.I)
CANCELLED = {0xC000013A, 130, 129, 141}  # Ctrl+C, its terminal was closed, and nobody read on (as with "| head")


# --- judging a command, given its words -------------------------------------------

def stem(path):
    return re.sub(r"\.(exe|cmd|bat|com)$", "", PureWindowsPath(path).name.lower())


def is_typed_into(args):
    """Whether a shell started like this is waiting for a person, rather than running a script."""
    for a in (a.lower() for a in args[1:]):
        if a in ("/k", "-noexit", "--init-file", "--rcfile", "--init-command"):  # the last ones are how editors start theirs
            return True
        if a in ("/c", "-command", "-file", "-f", "-encodedcommand", "-noninteractive") or re.fullmatch("-[a-z]{0,4}c", a) or not a.startswith(desktop.OPTIONS):
            return False
    return True


def worth_reporting(args):
    name, rest = stem(args[0]), args[1:]
    if name in ASKED:
        while rest and rest[0].startswith("-"):
            rest = rest[2 if rest[0] in ("-u", "-g") else 1:]
        return bool(rest) and worth_reporting(rest)
    if name in SHELLS | SESSIONS or name in REPLS and not rest:
        return False
    return not SERVERS.search(" ".join(rest))


def label(args):
    """A short name for a command. Stops at the first option, as those can carry passwords."""
    words = [stem(args[0])]
    for a in args[1:]:
        if a == "-m" and len(words) == 1:  # "python -m pytest" is just pytest
            words = []
            continue
        if a.startswith(desktop.OPTIONS) or "=" in a or "@" in a or "://" in a or len(words) == 4:
            break
        words.append(PureWindowsPath(a).name)
    if len(words) > 1 and (tool := re.fullmatch(r"(npm|npx|yarn|pnpm)(-cli)?\.c?js", words[1])):
        words[:2] = [tool[1]]  # what "npm test" really runs is "node npm-cli.js test"
    return " ".join(words or [stem(args[0])])[:44]


def commands(processes, args_of):
    """The pids of commands. processes is {pid: (parent, exe)}; args_of(pid) gives its words, or None."""
    typed = {}

    def typed_into(pid, depth=0):
        if pid not in typed:
            parent, exe = processes[pid]
            typed[pid] = False
            if stem(exe) in SHELLS and parent in processes and depth < 6:
                above = stem(processes[parent][1])
                if above in TERMINALS or above in SHELLS and typed_into(parent, depth + 1):
                    args = args_of(pid)
                    typed[pid] = bool(args) and is_typed_into(args)
        return typed[pid]

    return [pid for pid, (parent, exe) in processes.items()
            if parent in processes and stem(exe) not in SHELLS | SESSIONS and typed_into(parent)]


# --- following them ------------------------------------------------------------------

def window_of(pid, processes=None):
    """The terminal, editor or other window a process was started from. Call it while the user is still there.

    An app can have several windows, so the one in use wins, if it is among them.
    """
    processes = processes or desktop.processes()
    around = processes, desktop.windows_by_process(), desktop.focused()
    window, climbed = _climb(pid, *around)
    if window or not climbed or climbed[-1] is None:
        return window
    names = {stem(processes[p][1]) for p in climbed} & DETACHED  # look for the one the user types in
    found = {_climb(p, *around)[0] for p, (_, exe) in processes.items() if p not in climbed and stem(exe) in names} - {None}
    front = around[2]
    return front if front in found else found.pop() if len(found) == 1 else None


def _climb(pid, processes, windows, front):
    """(the window, or None; the processes passed on the way, ending in None if they lead to the desktop)"""
    climbed = []
    while pid in processes and pid not in climbed:
        climbed.append(pid)
        parent, exe = processes[pid]
        if stem(exe) == "explorer":  # a shell from the Start menu, whose terminal is no ancestor of it
            return front if any(front in w and p in processes and stem(processes[p][1]) in TERMINALS - {"explorer"}
                                for p, w in windows.items()) else None, [*climbed, None]
        titled = [w for w in windows.get(pid, []) if desktop.has_title(w)]
        if titled:
            return front if front in titled else titled[0], climbed
        pid = parent
    return None, climbed


def tab(pid, window, processes=None):
    """A function that says whether the tab a process runs in is the one shown in its window, or None if there is no telling.

    Only Windows Terminal is known to put the title of the tab in front, which is that of its console, on the window.
    """
    processes = processes or desktop.processes()
    around = processes, desktop.windows_by_process(), window
    if not any(window in w and p in processes and stem(processes[p][1]) == "windowsterminal" for p, w in around[1].items()):
        return None
    found, climbed = _climb(pid, *around)
    if found != window and climbed[-1:] != [None]:  # it works in the background, for one that may be in there
        name = stem(processes[pid][1]) if pid in processes else ""
        those = [p for p, (_, exe) in processes.items() if name in DETACHED and stem(exe) == name and _climb(p, *around)[0] == window]
        if len(those) != 1:
            return None
        pid = those[0]

    def shown():
        there, ours = (re.sub(r"^\W+", "", t) for t in (desktop.title(window), desktop.console_title(pid)))  # without the sign that turns while it works
        # A console that nobody named, or sees, has the path of its program. And a window may say "Administrator: " first.
        return not there or not ours or ours.lower().endswith(".exe") or there.endswith(ours)
    return shown


class Watcher:
    def __init__(self, long=LONG):
        self.long = long
        self.running = {}  # pid: (handle, args or None if of no interest, shell's pid, window)
        self.shells = {}  # pid: words, as they never change

    def _shell_args(self, pid):
        if pid not in self.shells:
            handle = desktop.open_process(pid)
            self.shells[pid] = desktop.words(handle) if handle else None
            if handle:
                desktop.close_process(handle)
        return self.shells[pid]

    def wait(self, seconds):
        """Sleep, but not past the end of a command."""
        handles = [handle for handle, args, *_ in self.running.values() if args]
        if not handles:
            time.sleep(seconds)
        elif desktop.wait_for(handles, seconds):
            time.sleep(.1)  # the rest of its pipeline is about to end too

    def poll(self, look=True):
        """Messages about commands that ended since last time. Looking for new ones is the slow part."""
        ended = {}
        for pid, (handle, args, shell, window) in list(self.running.items()):
            if desktop.has_ended(handle):
                message = args and self._report(handle, args, window)
                desktop.close_process(handle)
                del self.running[pid]
                if message:
                    message.origin = f"shell {shell}"
                if message and (shell not in ended or not message.ok):  # one per pipeline, failures first
                    ended[shell] = message
        if not look:
            return list(ended.values())
        processes = desktop.processes()
        self.shells = {p: a for p, a in self.shells.items() if p in processes}
        for pid in commands(processes, self._shell_args):
            if pid not in self.running and (handle := desktop.open_process(pid)):
                args = desktop.words(handle)
                shell = processes[pid][0]
                if args and worth_reporting(args):
                    self.running[pid] = handle, args, shell, window_of(shell, processes)
                else:
                    self.running[pid] = handle, None, shell, None
        if any(args for _, args, *_ in self.running.values()):
            for pid in desktop.apps(self.running.keys()):  # not commands
                handle, _, shell, _ = self.running[pid]
                self.running[pid] = handle, None, shell, None
        return list(ended.values())

    def _report(self, handle, args, window):
        code, seconds = desktop.outcome(handle)
        if seconds < self.long or code in CANCELLED:
            return None
        if code is None:
            return Message(label(args), f"ended after {spoken(seconds)}", window=window)
        if code:
            return Message(label(args), f"failed after {spoken(seconds)}", False, window=window)
        return Message(label(args), f"done in {spoken(seconds)}", window=window)
