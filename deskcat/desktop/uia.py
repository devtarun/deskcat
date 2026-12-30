"""Finds the app icons on the taskbar, using UI Automation through bare COM calls.

The Windows 11 taskbar draws its own buttons, so there are no child windows to ask.
"""

import ctypes
from ctypes import wintypes as wt

ole32, oleaut32 = ctypes.OleDLL("ole32"), ctypes.WinDLL("oleaut32")
oleaut32.SysFreeString.argtypes = (ctypes.c_void_p,)
PTR = ctypes.c_void_p
BUTTON = "Taskbar.TaskListButtonAutomationPeer"


def _guid(text):
    g = (ctypes.c_byte * 16)()
    ole32.CLSIDFromString(ctypes.c_wchar_p(text), g)
    return g


def _call(obj, slot, *args):
    """Call the COM method at this position in the object's vtable. args are (type, value) pairs."""
    table = ctypes.cast(ctypes.cast(obj, ctypes.POINTER(PTR))[0], ctypes.POINTER(PTR))
    kinds, values = zip(*args) if args else ((), ())
    return ctypes.WINFUNCTYPE(ctypes.HRESULT, PTR, *kinds)(table[slot])(obj, *values)


def _get(obj, slot, kind, *args):
    out = kind()
    _call(obj, slot, *args, (PTR, ctypes.addressof(out)))
    return out


def _release(obj):
    if obj:
        table = ctypes.cast(ctypes.cast(obj, ctypes.POINTER(PTR))[0], ctypes.POINTER(PTR))
        ctypes.WINFUNCTYPE(wt.ULONG, PTR)(table[2])(obj)


class Taskbar:
    """Create and use on one thread: calls can be slow, so not the one that animates."""

    def __init__(self):
        try:
            ole32.CoInitializeEx(None, 0)
        except OSError:
            pass  # already initialised some other way, which is fine
        self.api = PTR()
        ole32.CoCreateInstance(_guid("{ff48dba4-60ef-4201-aa87-54103eef594e}"), None, 1,
                               _guid("{30cbe57d-d9d0-452a-ab13-7ac5ac4825ee}"), ctypes.byref(self.api))
        self.everything = _get(self.api, 21, PTR)  # CreateTrueCondition

    def icons(self, hwnd):
        """[(left, top, right, bottom)] of each app button, left to right."""
        found, bar, items = [], PTR(), PTR()
        try:
            bar = _get(self.api, 6, PTR, (wt.HWND, hwnd))  # ElementFromHandle
            items = _get(bar, 6, PTR, (ctypes.c_int, 4), (PTR, self.everything))  # FindAll, descendants
            for i in range(_get(items, 3, ctypes.c_int).value):
                item = _get(items, 4, PTR, (ctypes.c_int, i))
                try:
                    name = _get(item, 30, PTR)  # CurrentClassName
                    text = ctypes.wstring_at(name.value) if name else ""
                    oleaut32.SysFreeString(name)
                    if text == BUTTON:
                        r = _get(item, 43, wt.RECT)  # CurrentBoundingRectangle
                        if r.right > r.left:
                            found.append((r.left, r.top, r.right, r.bottom))
                finally:
                    _release(item)
        except OSError:
            return []  # Explorer restarting, or a taskbar unlike the one this knows
        finally:
            _release(items)
            _release(bar)
        return sorted(found)
