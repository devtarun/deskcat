"""Files going in and out of the cat's stash: dropped on a window, or put on the clipboard."""

import ctypes
import os
import struct
import subprocess
from ctypes import wintypes as wt
from pathlib import Path

from .uia import _call, _guid, _release
from .uia import ole32 as com  # whose calls raise when they fail
from .win32 import user32

shell32, kernel32, ole32 = ctypes.WinDLL("shell32"), ctypes.WinDLL("kernel32"), ctypes.WinDLL("ole32")
_Proc = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
WM_DROPFILES, WM_NCDESTROY, CF_HDROP = 0x233, 0x82, 15
for lib, name, result, args in [
    (shell32, "DragAcceptFiles", None, (wt.HWND, wt.BOOL)),
    (shell32, "DragQueryFileW", wt.UINT, (ctypes.c_void_p, wt.UINT, wt.LPWSTR, wt.UINT)),
    (shell32, "DragFinish", None, (ctypes.c_void_p,)),
    (shell32, "ILCreateFromPathW", ctypes.c_void_p, (wt.LPCWSTR,)),
    (shell32, "ILFree", None, (ctypes.c_void_p,)),
    (shell32, "SHCreateShellItemArrayFromIDLists", ctypes.c_long, (wt.UINT, ctypes.c_void_p, ctypes.c_void_p)),
    (shell32, "SHDoDragDrop", ctypes.c_long, (wt.HWND, ctypes.c_void_p, ctypes.c_void_p, wt.DWORD, ctypes.c_void_p)),
    (user32, "CallWindowProcW", ctypes.c_ssize_t, (ctypes.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)),
    (user32, "GetParent", wt.HWND, (wt.HWND,)),
    (user32, "OpenClipboard", wt.BOOL, (wt.HWND,)),
    (user32, "SetClipboardData", wt.HANDLE, (wt.UINT, wt.HANDLE)),
    (user32, "GetAsyncKeyState", ctypes.c_short, (ctypes.c_int,)),
    (kernel32, "GlobalAlloc", ctypes.c_void_p, (wt.UINT, ctypes.c_size_t)),
    (kernel32, "GlobalLock", ctypes.c_void_p, (ctypes.c_void_p,)),
    (kernel32, "GlobalUnlock", wt.BOOL, (ctypes.c_void_p,)),
]:
    fn = getattr(lib, name)
    fn.restype, fn.argtypes = result, args

# Kept here because addressof does not keep what it points at alive.
_HANDLER = _guid("{b8c0bd9f-ed24-455c-83e6-d5390c4fe8c4}")  # BHID_DataObject
_DATA_OBJECT = _guid("{0000010e-0000-0000-c000-000000000046}")  # IID_IDataObject
_PERSIST_FILE = _guid("{0000010b-0000-0000-C000-000000000046}")  # IID_IPersistFile
_hooks = []  # Windows keeps calling these, so they must never be collected


def accept_files(widget, receive):
    """Call receive([paths]) when files are dropped on a Tk widget.

    receive runs inside a window procedure, where calling Tk is not safe: only queue things.
    """
    hwnd = widget.winfo_id()
    while hwnd:  # Tk nests a widget in two or three windows
        _hook(hwnd, receive)
        hwnd = user32.GetParent(hwnd)


def _hook(hwnd, receive):
    original = user32.GetWindowLongPtrW(hwnd, -4)  # GWLP_WNDPROC

    def proc(window, message, w, l):
        if message == WM_DROPFILES:
            receive(_names(w))
            shell32.DragFinish(w)
            return 0
        if message == WM_NCDESTROY:
            user32.SetWindowLongPtrW(window, -4, original)
        return user32.CallWindowProcW(original, window, message, w, l)

    hook = _Proc(proc)
    _hooks.append(hook)
    user32.SetWindowLongPtrW(hwnd, -4, ctypes.cast(hook, ctypes.c_void_p).value)
    shell32.DragAcceptFiles(hwnd, True)


def _names(drop):
    out = []
    for i in range(shell32.DragQueryFileW(drop, 0xFFFFFFFF, None, 0)):
        text = ctypes.create_unicode_buffer(shell32.DragQueryFileW(drop, i, None, 0) + 1)
        shell32.DragQueryFileW(drop, i, text, len(text))
        out.append(text.value)
    return out


def _bundle(paths):
    """The memory block Windows uses for a list of files, a DROPFILES."""
    data = struct.pack("<IiiII", 20, 0, 0, 0, 1) + ("\0".join(paths) + "\0\0").encode("utf-16-le")
    block = kernel32.GlobalAlloc(0x42, len(data))
    ctypes.memmove(kernel32.GlobalLock(block), data, len(data))
    kernel32.GlobalUnlock(block)
    return block


def copy_files(paths, hwnd):
    """Put files on the clipboard, as Ctrl+C in Explorer does."""
    if user32.OpenClipboard(hwnd):
        user32.EmptyClipboard()
        user32.SetClipboardData(CF_HDROP, _bundle(paths))
        user32.CloseClipboard()


def drag_out(paths, hwnd):
    """Drag files from here, as if from Explorer. Returns once the user lets go of them.

    Whoever they are dropped on does the moving or copying. True if someone took them.
    """
    ole32.OleInitialize(None)
    ids = [i for i in map(shell32.ILCreateFromPathW, paths) if i]
    items, data, effect = ctypes.c_void_p(), ctypes.c_void_p(), wt.DWORD()
    try:
        if not ids or shell32.SHCreateShellItemArrayFromIDLists(
                len(ids), (ctypes.c_void_p * len(ids))(*ids), ctypes.byref(items)):
            return False
        _call(items, 3, (ctypes.c_void_p, None),  # BindToHandler, for a data object
              (ctypes.c_void_p, ctypes.addressof(_HANDLER)), (ctypes.c_void_p, ctypes.addressof(_DATA_OBJECT)),
              (ctypes.c_void_p, ctypes.addressof(data)))
        user32.ReleaseCapture()  # Tk took it when the button went down
        result = shell32.SHDoDragDrop(hwnd, data, None, 1 | 2 | 4, ctypes.byref(effect))  # copy, move or link
        return result == 0x40100 and effect.value != 0  # DRAGDROP_S_DROP
    except OSError:
        return False
    finally:
        _release(data)
        _release(items)
        for i in ids:
            shell32.ILFree(i)


def open_file(path):
    os.startfile(path)


def _shortcut(program):
    return Path(os.environ["APPDATA"], "Microsoft/Windows/Start Menu/Programs", Path(program).stem + ".lnk")


def remove_shortcut(program):
    try:
        _shortcut(program).unlink()
    except FileNotFoundError:
        return None
    return "the Start menu"


def add_shortcut(program):
    """Put a program in the Start menu, through the shell's own object for it."""
    try:
        com.CoInitializeEx(None, 2)
    except OSError:
        pass  # already initialised some other way
    place = _shortcut(program)
    text, link, file = ctypes.c_wchar_p, ctypes.c_void_p(), ctypes.c_void_p()
    com.CoCreateInstance(_guid("{00021401-0000-0000-C000-000000000046}"), None, 1,
                           _guid("{000214F9-0000-0000-C000-000000000046}"), ctypes.byref(link))
    try:
        _call(link, 20, (text, str(program)))  # SetPath
        _call(link, 9, (text, str(Path(program).parent)))  # SetWorkingDirectory
        _call(link, 7, (text, "A cat for your taskbar"))  # SetDescription
        _call(link, 0, (ctypes.c_void_p, ctypes.addressof(_PERSIST_FILE)),
              (ctypes.c_void_p, ctypes.addressof(file)))  # as an IPersistFile
        _call(file, 6, (text, str(place)), (ctypes.c_int, 1))  # Save
    finally:
        _release(file)
        _release(link)
    return "the Start menu"


def reveal(path):
    """Show a file in its folder."""
    subprocess.Popen(f'explorer /select,"{path}"')


def mouse_down():
    return user32.GetAsyncKeyState(1) < 0
