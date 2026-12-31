"""That every system offers the same functions, so that the rest of deskcat needn't know which it is on."""

import ast
import inspect
import unittest
from pathlib import Path
from unittest import mock

from deskcat import desktop
from deskcat.desktop import other

ROOT = Path(desktop.__file__).parent.parent
OFFERED = {name: thing for name, thing in vars(other).items()
           if not name.startswith("_") and getattr(thing, "__module__", None) == other.__name__}


def sources():
    return {path: ast.parse(path.read_text("utf-8")) for path in ROOT.glob("*.py")}


class Same(unittest.TestCase):
    def test_this_system_has_all_of_them_and_takes_the_same_arguments(self):
        for name, thing in OFFERED.items():
            here = getattr(desktop, name)
            if inspect.isfunction(thing):
                self.assertEqual(len(inspect.signature(here).parameters) - self.extra(here), len(inspect.signature(thing).parameters), name)

    def extra(self, function):
        """Arguments of its own that nobody has to give, such as a name to test under."""
        return sum(p.default is not p.empty and p.name == "name" for p in inspect.signature(function).parameters.values())

    def test_nothing_else_is_used(self):
        used = {node.attr for tree in sources().values() for node in ast.walk(tree)
                if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "desktop"}
        self.assertEqual(used - OFFERED.keys() - {"CALL", "CAN", "EVERYTHING", "HINT", "NAME", "OPTIONS", "PARTIAL", "PHOTOS", "PROGRAM", "READY", "SPOT", "ledges"}, set(), "add it to other.py")

    def test_the_rest_never_asks_a_system_directly(self):
        for path, tree in sources().items():
            names = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names} \
                | {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
            self.assertEqual(names & {"ctypes", "ctypes.wintypes", "winreg", "fcntl", "desktop.win32", "desktop.files"}, set(), path.name)


class Other(unittest.TestCase):
    """A system that is not known yet has to answer everything without complaint."""

    def test_answers_everything(self):
        self.assertEqual((other.processes(), other.open_windows(()), other.windows_by_process()), ({}, [], {}))
        self.assertEqual((other.battery(), other.frame(1), other.focused(), other.taskbar()), (None,) * 4)
        self.assertEqual((other.fullscreen_app(), other.mouse_down(), other.covered(()), other.autostart_enabled()), (False,) * 4)
        left, right, floor = other.perch()
        self.assertTrue(left < right and floor > 0 and other.claim_single_instance())
        self.assertEqual((len(rows := other.screen_pixels(0, 0, 3, 2)), len(rows[0])), (2, 3))
        self.assertTrue(other.downloads_folder().is_absolute())
        self.assertRaises(OSError, other.Taskbar)
        self.assertRaises(OSError, other.open_file, "x")

    def test_what_the_cat_starts_ends_with_it(self):
        process = mock.Mock()
        with mock.patch.object(other.atexit, "register") as register:
            other.tie(process)
        register.assert_called_once_with(process.kill)


if __name__ == "__main__":
    unittest.main()
