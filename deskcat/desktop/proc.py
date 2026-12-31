"""The programs that are running on Linux, and how hard the computer is working. All of it is in /proc and /sys."""

import fcntl
import os
import re
import select
import struct
import time
from pathlib import Path

PROC, POWER = Path("/proc"), Path("/sys/class/power_supply")
TICKS = os.sysconf("SC_CLK_TCK")  # in a second
SHELLS = {"bash", "sh", "dash", "zsh", "fish", "ksh"}
INTERPRETERS = re.compile(r"(python|pypy|node|perl|ruby|php|lua)[\d.]*")
WORKERS = {"MainThread", "node-MainThread"}  # what some versions of Node call themselves
TOOLKITS = re.compile(rb"/lib(gtk-[34]|Qt[56]Gui|tk[89]|tcl9tk)")  # what programs with windows are made with


def _read(pid, file):
    """What /proc says, or b"" once the process is gone."""
    try:
        return (PROC / str(pid) / file).read_bytes()
    except OSError:
        return b""


def _stat(pid):
    """(name, the fields after it), or None. The name can have spaces and brackets in it."""
    name, bracket, rest = _read(pid, "stat").rpartition(b")")
    return (name.partition(b"(")[2].decode("utf-8", "replace"), rest.split()) if bracket else None


def _words(pid):
    return [w.decode("utf-8", "replace") for w in data.split(b"\0")] if (data := _read(pid, "cmdline").rstrip(b"\0")) else []


# --- what to call a program -----------------------------------------------------------------

def _script(words, name=""):
    """A command line without the program that runs the script in it, as nobody knows a script by that."""
    runs = os.path.basename(words[0]).lstrip("-") if words else ""
    if runs in SHELLS:
        for i, word in enumerate(words[1:], 1):
            if not word.startswith(("-", "+")):
                return words[i:]
            if re.fullmatch(r"-[a-zA-Z]*[cs]|[-+][oO]|--(init-file|rcfile|init-command|command)", word):
                break  # a command, or a shell to type in. Not a script
    elif len(words) > 1 and INTERPRETERS.fullmatch(runs) and "/" in words[1]:
        script = os.path.basename(words[1])
        if "." not in script or script[:15] == name:
            return words[1:]
    return words


def _name(pid, name):
    """The kernel only keeps 15 letters, and not always of what one would expect."""
    if name in SHELLS:
        words = _words(pid)
        return os.path.basename(script[0]) if (script := _script(words)) != words else name
    if len(name.encode()) < 15 and name not in WORKERS:
        return name
    try:
        program = os.path.basename(os.readlink(PROC / str(pid) / "exe"))
    except OSError:  # another user's
        program = name
    return next((n for n in (program, *map(os.path.basename, _words(pid)[:2])) if n.startswith(name)), program)


def processes():
    """{pid: (parent's pid, name of the program, or of the script it runs)}. The kernel's own are left out."""
    out = {}
    for pid in map(int, filter(str.isdigit, os.listdir(PROC))):
        if (stat := _stat(pid)) and (parent := int(stat[1][1])) != 2 and pid != 2:
            out[pid] = parent, _name(pid, stat[0])
    return out


# --- following one ----------------------------------------------------------------------------

class _Process:
    def __init__(self, pid):
        self.pid, self.fd = pid, os.pidfd_open(pid)
        stat = _stat(pid)
        self.began, self.ended = int(stat[1][19]) / TICKS if stat else _now(), None

    def note_end(self):
        self.ended = self.ended or _now()


def _now():
    """In seconds since the computer was started, as /proc counts."""
    return time.clock_gettime(time.CLOCK_BOOTTIME)


def open_process(pid):
    try:
        return _Process(pid)
    except OSError:
        return None


def close_process(process):
    os.close(process.fd)


def words(process):
    """The command line it was started with, split up, or None."""
    found = _words(process.pid)
    if len(found) == 1 and "/" not in found[0].split(" ")[0]:
        found = found[0].split()  # npm and others write down something else, in one piece
    stat = _stat(process.pid)
    return _script(found, stat[0] if stat else "") or None


def _ended(running, wait):
    poll = select.poll()
    for process in running:
        poll.register(process.fd, select.POLLIN)
    ready = {fd for fd, _ in poll.poll(wait)}
    for process in running:
        if process.fd in ready:
            process.note_end()
    return bool(ready)


def has_ended(process):
    return _ended([process], 0)


def wait_for(running, seconds):
    return _ended(running, round(seconds * 1000))


def outcome(process):
    """(exit code, seconds it ran for). The time is right if `wait_for` was waiting for it."""
    process.note_end()
    return _exit_code(process.fd), process.ended - process.began


def _exit_code(fd):
    """As a shell would give it, or None: only its parent is told, except by Linux 6.15 and later."""
    asked = 1 << 3  # PIDFD_INFO_EXIT
    info = bytearray(struct.pack("QQ12i", asked, *[0] * 13))
    try:
        fcntl.ioctl(fd, 0xC000FF0B | len(info) << 16, info)  # PIDFD_GET_INFO
    except OSError:
        return None
    got, _, *rest = struct.unpack("QQ12i", info)
    if not got & asked:
        return None
    code = os.waitstatus_to_exitcode(rest[-1])
    return code if code >= 0 else 128 - code


def time_used(process):
    stat = _stat(process.pid)
    return int(stat[1][11]) + int(stat[1][12]) if stat else None


def draws(pid):
    """Whether a program was made to have windows. Wayland doesn't tell whether it has any."""
    return bool(TOOLKITS.search(_read(pid, "maps")))


# --- how the computer is doing ------------------------------------------------------------------

def processor_times():
    """(time spent idle, time in all) so far."""
    times = [int(n) for n in (PROC / "stat").read_bytes().split(b"\n", 1)[0].split()[1:9]]
    return times[3] + times[4], sum(times)  # waiting for a disk is idle too


def battery():
    """Percent left if running on battery, else None."""
    left = []
    for supply in POWER.glob("*"):
        def says(what):
            try:
                return (supply / what).read_text().strip()
            except OSError:
                return ""
        if says("type") == "Battery" and says("scope") != "Device":  # and not that of a mouse
            if says("status") != "Discharging":
                return None
            if (percent := says("capacity")).isdigit():
                left.append(int(percent))
    return round(sum(left) / len(left)) if left else None

