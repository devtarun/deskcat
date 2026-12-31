"""Asking other programs on Linux through D-Bus, with the library every desktop has."""

import ctypes
from functools import lru_cache

P, INT, TEXT = ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p


def load(name, **functions):
    """A library, given {function: (what it returns, *what it takes)}."""
    library = ctypes.CDLL(name)
    for function, (returns, *takes) in functions.items():
        getattr(library, function).restype, getattr(library, function).argtypes = returns, takes
    return library


@lru_cache(maxsize=None)
def _session():
    """(gio, glib, the session's bus)"""
    glib = load("libglib-2.0.so.0", g_variant_print=(P, P, INT), g_variant_parse=(P, P, TEXT, P, P, P), g_free=(None, P), g_variant_unref=(None, P))
    gio = load("libgio-2.0.so.0", g_bus_get_sync=(P, INT, P, P), g_dbus_connection_call_sync=(P, P, *[TEXT] * 4, P, P, INT, INT, P, P))
    bus = gio.g_bus_get_sync(2, None, None)
    if not bus:
        raise OSError("no session bus")
    return gio, glib, bus


def call(name, path, method, arguments="()", wait=300, start=False):
    """What a method answers. That and the arguments are as GLib writes them down. Raises OSError if there is no answer. Any thread may call it."""
    gio, glib, bus = _session()
    interface, _, method = method.rpartition(".")
    given = glib.g_variant_parse(None, arguments.encode(), None, None, None)  # which the call takes care of
    answer = gio.g_dbus_connection_call_sync(bus, name.encode(), path.encode(), interface.encode(), method.encode(), given, None,
                                             0 if start else 1, wait, None, None)
    if not answer:
        raise OSError(f"{name} didn't answer")
    words = glib.g_variant_print(answer, 0)
    try:
        return ctypes.string_at(words).decode()
    finally:
        glib.g_free(words)
        glib.g_variant_unref(answer)
