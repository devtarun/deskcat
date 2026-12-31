"""Everything that asks Windows a question, through ctypes. Coordinates are physical pixels."""

import ctypes
import os
import struct
import sys
import winreg
from ctypes import wintypes as wt
from pathlib import Path

NAME = "Windows"
SPOT = "Windows taskbar"
HINT = "Windows or an antivirus may be holding it back"
PROGRAM = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Programs" / "deskcat" / "deskcat.exe"
user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")
gdi32 = ctypes.WinDLL("gdi32")
_EnumProc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)


class _LastInput(ctypes.Structure):
    _fields_ = [("cbSize", wt.UINT), ("dwTime", wt.DWORD)]


# Without these ctypes would cut 64-bit handles down to 32 bits.
for name, result, args in [
    ("FindWindowW", wt.HWND, (wt.LPCWSTR, wt.LPCWSTR)),
    ("GetForegroundWindow", wt.HWND, ()),
    ("GetTopWindow", wt.HWND, (wt.HWND,)),
    ("GetWindow", wt.HWND, (wt.HWND, wt.UINT)),
    ("SetForegroundWindow", wt.BOOL, (wt.HWND,)),
    ("GetWindowRect", wt.BOOL, (wt.HWND, ctypes.POINTER(wt.RECT))),
    ("GetClassNameW", ctypes.c_int, (wt.HWND, wt.LPWSTR, ctypes.c_int)),
    ("GetWindowLongPtrW", ctypes.c_ssize_t, (wt.HWND, ctypes.c_int)),
    ("SetWindowLongPtrW", ctypes.c_ssize_t, (wt.HWND, ctypes.c_int, ctypes.c_ssize_t)),
    ("SetWindowPos", wt.BOOL, (wt.HWND, wt.HWND, *[ctypes.c_int] * 4, wt.UINT)),
    ("EnumWindows", wt.BOOL, (_EnumProc, wt.LPARAM)),
    ("IsWindowVisible", wt.BOOL, (wt.HWND,)),
    ("IsWindow", wt.BOOL, (wt.HWND,)),
    ("ShowWindowAsync", wt.BOOL, (wt.HWND, ctypes.c_int)),
    ("IsIconic", wt.BOOL, (wt.HWND,)),
    ("GetWindowTextLengthW", ctypes.c_int, (wt.HWND,)),
    ("PostMessageW", wt.BOOL, (wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)),
    ("GetDC", wt.HDC, (wt.HWND,)),
    ("ReleaseDC", ctypes.c_int, (wt.HWND, wt.HDC)),
    ("ShowWindow", wt.BOOL, (wt.HWND, ctypes.c_int)),
    ("GetCursorPos", wt.BOOL, (ctypes.POINTER(wt.POINT),)),
    ("GetLastInputInfo", wt.BOOL, (ctypes.POINTER(_LastInput),)),
    ("GetSystemMetrics", ctypes.c_int, (ctypes.c_int,)),
    ("GetDpiForSystem", wt.UINT, ()),
    ("SetProcessDpiAwarenessContext", wt.BOOL, (ctypes.c_ssize_t,)),
]:
    fn = getattr(user32, name)
    fn.restype, fn.argtypes = result, args
for name, result, args in [
    ("CreateCompatibleDC", wt.HDC, (wt.HDC,)),
    ("CreateCompatibleBitmap", wt.HBITMAP, (wt.HDC, ctypes.c_int, ctypes.c_int)),
    ("SelectObject", wt.HGDIOBJ, (wt.HDC, wt.HGDIOBJ)),
    ("BitBlt", wt.BOOL, (wt.HDC, *[ctypes.c_int] * 4, wt.HDC, ctypes.c_int, ctypes.c_int, wt.DWORD)),
    ("GetDIBits", ctypes.c_int, (wt.HDC, wt.HBITMAP, wt.UINT, wt.UINT, ctypes.c_void_p, ctypes.c_void_p, wt.UINT)),
    ("DeleteObject", wt.BOOL, (wt.HGDIOBJ,)),
    ("DeleteDC", wt.BOOL, (wt.HDC,)),
]:
    fn = getattr(gdi32, name)
    fn.restype, fn.argtypes = result, args
dwmapi.DwmGetWindowAttribute.argtypes = (wt.HWND, wt.DWORD, ctypes.c_void_p, wt.DWORD)
kernel32.CreateMutexW.restype = wt.HANDLE
kernel32.CreateMutexW.argtypes = (ctypes.c_void_p, wt.BOOL, wt.LPCWSTR)
kernel32.GetTickCount.restype = wt.DWORD

kernel32.OpenMutexW.restype = wt.HANDLE
kernel32.OpenMutexW.argtypes = (wt.DWORD, wt.BOOL, wt.LPCWSTR)

INSTANCE = "deskcat-single-instance"
GWL_STYLE, GWL_EXSTYLE = -16, -20
WS_CAPTION, WS_MINIMIZEBOX = 0x00C00000, 0x00020000
WS_EX_TRANSPARENT, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = 0x20, 0x80, 0x08000000
HWND_TOPMOST = -1
SWP_KEEP = 0x1 | 0x2 | 0x10  # no size, no move, no activate

FROZEN = getattr(sys, "frozen", False)  # built into deskcat.exe by tools/exe.py
if FROZEN:
    kernel32.SetDllDirectoryW(None)  # or the programs we start would look for their libraries among ours

# Shell surfaces that cover the whole screen without being a fullscreen app.
SHELL = {"Progman", "WorkerW", "Shell_TrayWnd", "Windows.UI.Core.CoreWindow",
         "XamlExplorerHostIslandWindow", "ForegroundStaging", "MultitaskingViewFrame"}


def become_dpi_aware():
    """Must run before Tk creates a window, or Windows blurs the pixels."""
    user32.SetProcessDpiAwarenessContext(-4)  # per monitor, v2
    return user32.GetDpiForSystem() / 96


def claim_single_instance():
    """The returned handle has to stay referenced. None means a cat is already out."""
    handle = kernel32.CreateMutexW(None, False, INSTANCE)
    return None if ctypes.get_last_error() == 183 else handle  # ERROR_ALREADY_EXISTS


def already_running():
    """Whether a cat is out, without getting in the way of one that wants to be."""
    handle = kernel32.OpenMutexW(0x100000, False, INSTANCE)  # SYNCHRONIZE
    if handle:
        kernel32.CloseHandle(wt.HANDLE(handle))
    return bool(handle)


def _rect(hwnd):
    r = wt.RECT()
    return (r.left, r.top, r.right, r.bottom) if user32.GetWindowRect(hwnd, ctypes.byref(r)) else None


def taskbar():
    return user32.FindWindowW("Shell_TrayWnd", None)


def screen_pixels(x, y, w, h):
    """Rows of (r, g, b) as currently shown on screen."""
    screen = user32.GetDC(None)
    memory = gdi32.CreateCompatibleDC(screen)
    bitmap = gdi32.CreateCompatibleBitmap(screen, w, h)
    before = gdi32.SelectObject(memory, bitmap)
    gdi32.BitBlt(memory, 0, 0, w, h, screen, x, y, 0x00CC0020)  # SRCCOPY
    gdi32.SelectObject(memory, before)
    # A 40-byte BITMAPINFOHEADER; negative height means top row first.
    header = ctypes.create_string_buffer(struct.pack("<IiiHHIIiiII", 40, w, -h, 1, 32, 0, 0, 0, 0, 0, 0), 40)
    data = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(memory, bitmap, 0, h, data, header, 0)
    gdi32.DeleteObject(bitmap)
    gdi32.DeleteDC(memory)
    user32.ReleaseDC(None, screen)
    raw = data.raw
    return [[(raw[i + 2], raw[i + 1], raw[i]) for i in range(r * w * 4, (r + 1) * w * 4, 4)] for r in range(h)]


def perch():
    """(left, right, floor) of the ledge the cat lives on: the primary taskbar's top edge.

    Falls back to the bottom of the screen when the taskbar is hidden or on another side.
    """
    w, h = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    bar = user32.FindWindowW("Shell_TrayWnd", None)
    rect = _rect(bar) if bar else None
    if rect and rect[2] - rect[0] > w / 2 and rect[1] > h / 2:
        return max(0, rect[0]), min(w, rect[2]), min(h, rect[1])
    return 0, w, h


def frame(hwnd):
    """A window's visible bounds. GetWindowRect would include the invisible resize border."""
    r = wt.RECT()
    if dwmapi.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(r), ctypes.sizeof(r)):  # EXTENDED_FRAME_BOUNDS
        return None
    return r.left, r.top, r.right, r.bottom


def _on_screen(hwnd):
    if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
        return False
    cloaked = wt.DWORD()  # suspended store apps and other virtual desktops count as "visible"
    dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), 4)
    return not cloaked.value


def open_windows(ignore):
    """[(hwnd, bounds, can it be stood on)] for what is on screen, front to back."""
    found = []

    def visit(hwnd, _):
        if hwnd not in ignore and _on_screen(hwnd):
            style, bounds = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE), frame(hwnd)
            if bounds and not style & WS_EX_TRANSPARENT:  # click-through overlays aren't really there
                name = ctypes.create_unicode_buffer(64)
                user32.GetClassNameW(hwnd, name, 64)
                found.append((hwnd, bounds, name.value not in SHELL
                              and not style & (WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)
                              and user32.GetWindowTextLengthW(hwnd) > 0))
        return True

    user32.EnumWindows(_EnumProc(visit), 0)
    return found


def minimize_button(hwnd, dpi):
    """Roughly where a window's minimise button is: third from the right, 46 units each."""
    bounds = frame(hwnd)
    if bounds and user32.GetWindowLongPtrW(hwnd, GWL_STYLE) & WS_MINIMIZEBOX:
        return bounds[2] - 115 * dpi
    return None


def minimize(hwnd):
    """Ask, exactly as the button does, so the app can handle it its own way."""
    user32.PostMessageW(hwnd, 0x112, 0xF020, 0)  # WM_SYSCOMMAND, SC_MINIMIZE


def fullscreen_app():
    """True while a game, video or presentation covers the primary screen."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return False
    name = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(hwnd, name, 64)
    r = _rect(hwnd)
    if name.value in SHELL or not r:
        return False
    covers = (r[0] <= 0 and r[1] <= 0
              and r[2] >= user32.GetSystemMetrics(0) and r[3] >= user32.GetSystemMetrics(1))
    # A maximised window also covers the screen when the taskbar auto-hides, but keeps its caption.
    return covers and user32.GetWindowLongPtrW(hwnd, GWL_STYLE) & WS_CAPTION != WS_CAPTION


def cursor():
    p = wt.POINT()
    user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def idle_seconds():
    info = _LastInput(ctypes.sizeof(_LastInput))
    user32.GetLastInputInfo(ctypes.byref(info))
    return ((kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 1000


def see_through(window, key):
    """Show nothing where a Tk window has the colour key, and let clicks there through."""
    window.attributes("-transparentcolor", key)


def unseen(window, key):
    """All but invisible, as clicks go through where a window is see-through."""
    window.configure(bg="black")
    window.attributes("-alpha", .01)


def font(size, bold=False, code=False):
    """What to give Tk as a font. The size is in points, or in pixels if negative."""
    return "Consolas" if code else "Segoe UI Semibold" if bold else "Segoe UI", size


def handle(window):
    """The outermost window that Windows has for a Tk window."""
    return int(window.wm_frame(), 16)


def make_overlay(hwnd, click_through=False):
    """Keep the window out of Alt+Tab and stop clicks on it from stealing focus."""
    style = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
    user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, style | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
                             | (WS_EX_TRANSPARENT if click_through else 0))


def focused():
    """The window the user is typing in, or None."""
    return user32.GetForegroundWindow()


def focus(hwnd):
    user32.SetForegroundWindow(hwnd)


def return_focus(hwnd, before):
    """Give focus back to `before`, unless the user has already moved on from hwnd."""
    if before and user32.GetForegroundWindow() == hwnd:
        user32.SetForegroundWindow(before)


def bring_up(hwnd):
    """Put a window in front, as its taskbar button would. Windows allows it right after a click on the cat."""
    if user32.IsWindow(hwnd) and user32.IsWindowVisible(hwnd):
        if user32.IsIconic(hwnd):
            user32.ShowWindowAsync(hwnd, 9)  # SW_RESTORE, without waiting for a program that is stuck
        user32.SetForegroundWindow(hwnd)


def raise_above_taskbar(hwnd):
    """The taskbar is topmost too, and puts itself back in front whenever it is used."""
    user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_KEEP)


def covered(hwnds):
    """Whether these windows, given back to front, are out of order or have another in front of them."""
    waiting, above = list(hwnds), []
    hwnd = user32.GetTopWindow(None)
    while waiting and hwnd:
        if hwnd in waiting:
            if hwnd != waiting.pop():
                return True
            l, t, r, b = _rect(hwnd)
            if any(l < right and left < r and t < bottom and top < b for left, top, right, bottom in above):
                return True
        elif _on_screen(hwnd) and (rect := _rect(hwnd)):
            above.append(rect)
        hwnd = user32.GetWindow(hwnd, 2)  # GW_HWNDNEXT, the one behind it
    return bool(waiting)


def set_visible(hwnd, visible):
    user32.ShowWindow(hwnd, 4 if visible else 0)  # SW_SHOWNOACTIVATE / SW_HIDE


# --- start with Windows ----------------------------------------------------------

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def autostart_enabled(program=None, name="deskcat"):
    """Whether the cat starts with Windows; given a program, whether it is that one which starts."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            command = winreg.QueryValueEx(key, name)[0]
            return program is None or Path(command.strip('"')) == Path(program)
    except FileNotFoundError:
        return False


def set_autostart(on, name="deskcat"):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if on:
            python = Path(sys.executable).with_name("pythonw.exe")
            script = Path(__file__).resolve().parents[2] / "run.pyw"
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, f'"{sys.executable}"' if FROZEN else f'"{python}" "{script}"')
        else:
            try:
                winreg.DeleteValue(key, name)
            except FileNotFoundError:
                pass


def downloads_folder():
    """The user's Downloads folder, which may have been moved."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
            return Path(os.path.expandvars(winreg.QueryValueEx(key, "{374DE290-123F-4565-9164-39C4925E467B}")[0]))
    except OSError:
        return Path.home() / "Downloads"


# --- processes -----------------------------------------------------------------------

class _JobLimits(ctypes.Structure):  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
    _fields_ = [("times", ctypes.c_int64 * 2), ("flags", wt.DWORD), ("sizes", ctypes.c_size_t * 2), ("active", wt.DWORD),
                ("affinity", ctypes.c_size_t), ("priority", wt.DWORD * 2), ("io", ctypes.c_uint64 * 6), ("memory", ctypes.c_size_t * 4)]


_job = None


def tie(process):
    """End this process, and any it starts, when deskcat ends, even if that is by crashing."""
    global _job
    if _job is None:
        kernel32.CreateJobObjectW.restype = wt.HANDLE
        _job = wt.HANDLE(kernel32.CreateJobObjectW(None, None))
        limits = _JobLimits(flags=0x2000)  # KILL_ON_JOB_CLOSE, and Windows closes it for us
        kernel32.SetInformationJobObject(_job, 9, ctypes.byref(limits), ctypes.sizeof(limits))
    return bool(kernel32.AssignProcessToJobObject(_job, wt.HANDLE(int(process._handle))))
