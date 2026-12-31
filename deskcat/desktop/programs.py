"""The programs that are running, the windows they have, and how hard the computer is working."""

import ctypes
import os
import subprocess
import sys
from ctypes import wintypes as wt
from pathlib import Path

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
ntdll = ctypes.WinDLL("ntdll")
user32 = ctypes.WinDLL("user32")
shell32 = ctypes.WinDLL("shell32")
U64 = ctypes.c_ulonglong
OPTIONS = ("-", "/")
CALL = "& "  # for PowerShell


class _Entry(ctypes.Structure):
    _fields_ = [("size", wt.DWORD), ("usage", wt.DWORD), ("pid", wt.DWORD), ("heap", ctypes.c_size_t),
                ("module", wt.DWORD), ("threads", wt.DWORD), ("parent", wt.DWORD), ("priority", wt.LONG),
                ("flags", wt.DWORD), ("exe", wt.WCHAR * 260)]


class _Power(ctypes.Structure):
    _fields_ = [("plugged", ctypes.c_ubyte), ("flag", ctypes.c_ubyte), ("percent", ctypes.c_ubyte),
                ("saver", ctypes.c_ubyte), ("left", wt.DWORD), ("full", wt.DWORD)]


_EnumProc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
for lib, name, result, args in [
    (kernel32, "CreateToolhelp32Snapshot", wt.HANDLE, (wt.DWORD, wt.DWORD)),
    (kernel32, "Process32FirstW", wt.BOOL, (wt.HANDLE, ctypes.POINTER(_Entry))),
    (kernel32, "Process32NextW", wt.BOOL, (wt.HANDLE, ctypes.POINTER(_Entry))),
    (kernel32, "OpenProcess", wt.HANDLE, (wt.DWORD, wt.BOOL, wt.DWORD)),
    (kernel32, "CloseHandle", wt.BOOL, (wt.HANDLE,)),
    (kernel32, "WaitForSingleObject", wt.DWORD, (wt.HANDLE, wt.DWORD)),
    (kernel32, "WaitForMultipleObjects", wt.DWORD, (wt.DWORD, ctypes.POINTER(wt.HANDLE), wt.BOOL, wt.DWORD)),
    (kernel32, "GetExitCodeProcess", wt.BOOL, (wt.HANDLE, ctypes.POINTER(wt.DWORD))),
    (kernel32, "GetProcessTimes", wt.BOOL, (wt.HANDLE, *[ctypes.POINTER(U64)] * 4)),
    (kernel32, "AttachConsole", wt.BOOL, (wt.DWORD,)),
    (kernel32, "GetConsoleTitleW", wt.DWORD, (wt.LPWSTR, wt.DWORD)),
    (user32, "GetWindowTextW", ctypes.c_int, (wt.HWND, wt.LPWSTR, ctypes.c_int)),
    (kernel32, "LocalFree", ctypes.c_void_p, (ctypes.c_void_p,)),
    (ntdll, "NtQueryInformationProcess", ctypes.c_long,
     (wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.ULONG, ctypes.POINTER(wt.ULONG))),
    (user32, "EnumWindows", wt.BOOL, (_EnumProc, wt.LPARAM)),
    (user32, "IsWindowVisible", wt.BOOL, (wt.HWND,)),
    (user32, "GetWindowTextLengthW", ctypes.c_int, (wt.HWND,)),
    (user32, "GetForegroundWindow", wt.HWND, ()),
    (user32, "GetWindowThreadProcessId", wt.DWORD, (wt.HWND, ctypes.POINTER(wt.DWORD))),
    (kernel32, "GetSystemTimes", wt.BOOL, [ctypes.POINTER(U64)] * 3),
    (kernel32, "GetSystemPowerStatus", wt.BOOL, (ctypes.POINTER(_Power),)),
    (shell32, "CommandLineToArgvW", ctypes.POINTER(wt.LPWSTR), (wt.LPCWSTR, ctypes.POINTER(ctypes.c_int))),
]:
    fn = getattr(lib, name)
    fn.restype, fn.argtypes = result, args


def launch(program):
    """Free of the caller's console, and of its job if that is allowed: an agent's tools end whatever they started."""
    for free in (subprocess.CREATE_BREAKAWAY_FROM_JOB, 0):
        try:
            subprocess.Popen([str(program)], cwd=Path(program).parent, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP | free,
                             env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})  # a deskcat.exe of its own, not a part of this one
            return
        except PermissionError:
            if not free:
                raise


def join_console():
    """deskcat.exe has windows, so Windows gives it no output unless that goes to a pipe or a file."""
    if sys.stdout is None and kernel32.AttachConsole(0xFFFFFFFF):
        sys.stdout = sys.stderr = open("CONOUT$", "w", encoding="utf-8")
        print()  # the terminal hasn't waited, and shows its prompt already


def processes():
    snap, out = kernel32.CreateToolhelp32Snapshot(2, 0), {}
    e = _Entry(ctypes.sizeof(_Entry))
    more = kernel32.Process32FirstW(snap, ctypes.byref(e))
    while more:
        out[e.pid] = e.parent, e.exe
        more = kernel32.Process32NextW(snap, ctypes.byref(e))
    kernel32.CloseHandle(snap)
    return out


def open_process(pid):
    """A handle, which keeps the exit code and running time available after the process ends."""
    return kernel32.OpenProcess(0x00100000 | 0x1000, False, pid)  # SYNCHRONIZE | QUERY_LIMITED_INFORMATION


def words(handle):
    """The command line it was started with, split up, or None."""
    size = wt.ULONG()
    ntdll.NtQueryInformationProcess(handle, 60, None, 0, ctypes.byref(size))  # ProcessCommandLineInformation
    if not size.value:
        return None
    data = ctypes.create_string_buffer(size.value)
    if ntdll.NtQueryInformationProcess(handle, 60, data, size, ctypes.byref(size)):
        return None
    length = ctypes.cast(data, ctypes.POINTER(wt.USHORT))[0]
    text = ctypes.cast(data, ctypes.POINTER(ctypes.c_void_p))[1]  # a UNICODE_STRING
    count = ctypes.c_int()
    argv = shell32.CommandLineToArgvW(ctypes.wstring_at(text, length // 2) if length else "?", ctypes.byref(count))
    try:
        return [argv[i] for i in range(count.value)]
    finally:
        kernel32.LocalFree(argv)


def windows_by_process():
    """{pid: [its visible windows, front to back]}"""
    out = {}

    def visit(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            pid = wt.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            out.setdefault(pid.value, []).append(hwnd)
        return True

    user32.EnumWindows(_EnumProc(visit), 0)
    return out


def apps(pids):
    return windows_by_process().keys() & pids


def close_process(handle):
    kernel32.CloseHandle(handle)


def has_ended(handle):
    return kernel32.WaitForSingleObject(handle, 0) == 0


def wait_for(handles, seconds):
    """Sleep until one of these processes ends, but no longer than this. True if one did."""
    handles = handles[:64]  # as many as Windows takes
    return kernel32.WaitForMultipleObjects(len(handles), (wt.HANDLE * len(handles))(*handles), False, round(seconds * 1000)) < 64


def _times(handle):
    """When it was created and ended, and its time in the kernel and outside, in 100 ns, or None."""
    t = [U64() for _ in range(4)]
    return [v.value for v in t] if kernel32.GetProcessTimes(handle, *map(ctypes.byref, t)) else None


def outcome(handle):
    """(exit code, seconds it ran for) of a process that has ended."""
    code, times = wt.DWORD(), _times(handle) or (0, 0)
    kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
    return code.value, (times[1] - times[0]) / 1e7


def time_used(handle):
    times = _times(handle)
    return times and times[2] + times[3]


def has_title(hwnd):
    return user32.GetWindowTextLengthW(hwnd) > 0


def title(hwnd):
    text = ctypes.create_unicode_buffer(1024)
    user32.GetWindowTextW(hwnd, text, len(text))
    return text.value


def console_title(pid):
    """What the console a process runs in calls itself, or "". Only for a process that needs no console of its own, as it loses that."""
    text = ctypes.create_unicode_buffer(1024)
    kernel32.FreeConsole()
    if kernel32.AttachConsole(pid):
        kernel32.GetConsoleTitleW(text, len(text))
        kernel32.FreeConsole()  # at once, or Ctrl+C over there would reach us too
    return text.value


def processor_times():
    """(time spent idle, time in all) so far."""
    idle, kernel, user = U64(), U64(), U64()  # kernel time includes idle time
    kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user))
    return idle.value, kernel.value + user.value


def battery():
    """Percent left if running on battery, else None."""
    p = _Power()
    if not kernel32.GetSystemPowerStatus(ctypes.byref(p)) or p.plugged != 0 or p.percent > 100:
        return None
    return p.percent
