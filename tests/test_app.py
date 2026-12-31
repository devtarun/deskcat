"""The whole app, with real Tk windows but a pretend desktop, far off the real screen.

Nothing here may touch the user's own settings, clipboard, windows or keyboard focus.
"""

import contextlib
import io
import json
import tempfile
import threading
import time
import tkinter as tk
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from deskcat import app, desktop, helpers, inbox, panel, shelf, trees, workshop
from deskcat.brain import SCRUFF, Toy

LEFT, RIGHT, FLOOR = -12000, -10000, 1000


class Stop(Exception):
    """Ends one of the app's endless loops."""


class Base(unittest.TestCase):
    abilities = desktop.EVERYTHING

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.desk = desk = SimpleNamespace(cursor=(LEFT + 100, 100), idle=0, windows={}, full=False, covered=False, mouse=False)
        self.patch(app, "HOME", self.home)
        for loop in ("_watch_icons", "_watch_commands", "_watch_pc"):
            self.patch(app.App, loop, lambda _: None)
        self.patch(helpers, "find", lambda _: ["ollama:tiny:1b"])
        self.patch(app.claude_hook, "installed", lambda agent: False)
        self.patch(desktop, "CAN", self.abilities)
        self.desktop = {name: self.patch(desktop, name, mock.Mock(side_effect=do)) for name, do in {
            "mouse_down": lambda: desk.mouse, "reveal": None, "open_file": None, "copy_files": None,
            "become_dpi_aware": lambda: 1, "perch": lambda: (LEFT, RIGHT, FLOOR), "cursor": lambda: desk.cursor,
            "idle_seconds": lambda: desk.idle, "fullscreen_app": lambda: desk.full, "covered": lambda _: desk.covered,
            "open_windows": lambda _: [(h, b, True) for h, b in desk.windows.items()], "frame": desk.windows.get,
            "minimize_button": lambda h, _: desk.windows[h][2] - 115, "minimize": None, "bring_up": None,
            "raise_above_taskbar": None, "set_visible": None, "typed": None, "appear": None, "vanish": None, "autostart_enabled": lambda: False, "set_autostart": None,
            "sight": lambda: None, "set_sight": None}.items()}
        self.patch(workshop.Workshop, "_appear", lambda _: None)  # it would take the focus
        self.a = a = app.App()
        self.addCleanup(self.close)
        self.focused = self.patch(desktop, "focused", mock.Mock(return_value=99))
        self.focus = self.patch(desktop, "focus", mock.Mock())
        self.return_focus = self.patch(desktop, "return_focus", mock.Mock())
        self.later = {}  # what was put off with root.after, which these tests run themselves
        a.root.after = lambda ms, do: self.later.setdefault(len(self.later), (ms, do)) and len(self.later) - 1
        a.root.after_cancel = self.later.pop
        a.panel.focus = mock.Mock()
        a.askbox.entry.focus_force = mock.Mock()  # either would take the keyboard from whoever runs the tests

    def patch(self, target, name, value):
        p = mock.patch.object(target, name, value)
        p.start()
        self.addCleanup(p.stop)
        return value

    def close(self):
        with contextlib.suppress(tk.TclError):
            self.a.root.destroy()

    def tick(self, seconds=0.0, poll=False, until=lambda: False):
        for _ in range(max(1, round(seconds * 30))):
            now = time.perf_counter()
            self.a.last, self.a.polled = now - 1 / 30, 0 if poll else now
            self.a._tick()
            if until():
                return True
        return False

    def mouse(self, event, at=None, widget=None, **kw):
        if at:
            self.desk.cursor = tuple(map(round, at))
        (widget or self.a.canvas).event_generate(event, **kw)

    def drag(self, *points, widget=None):
        """Press at the first point, move through the rest and let go."""
        self.mouse("<Button-1>", points[0], widget)
        for p in points[1:]:
            time.sleep(.01)
            self.mouse("<B1-Motion>", p, widget)
            self.a.trail.append((time.perf_counter(), self.desk.cursor))  # as each tick does
        self.mouse("<ButtonRelease-1>", None, widget)

    def saved(self):
        return json.loads((self.home / "config.json").read_text("utf-8"))

    def place(self, window):
        """Where a window has been put, as (x, y)."""
        self.a.root.update_idletasks()
        return window.winfo_x(), window.winfo_y()

    def choose(self, tab, label=None):
        """Click something in the menu, opening it if need be."""
        panel = self.a.panel
        if not panel.open:
            self.mouse("<Button-3>")
        if tab != panel.tab:
            self.click(panel.keys[tab])
        if label:
            self.click(panel.keys[label])

    def click(self, widget):
        widget.update_idletasks()
        at = dict(rootx=widget.winfo_rootx() + 5, rooty=widget.winfo_rooty() + 5)
        widget.event_generate("<ButtonRelease-1>", x=5, y=5, **at)

    def rows(self):
        return {r.label: r for r in self.a._contents().rows()}

    def line(self, menu, label):
        return next(i for i in range(menu.index("end") + 1) if menu.type(i) != "separator" and menu.entrycget(i, "label") == label)


class Building(Base):
    """The window for building a cat tree."""

    def setUp(self):
        super().setUp()
        self.tick()
        self.choose("Looks", "Build a cat tree")
        self.run_later()
        self.w = self.a.workshop

    def run_later(self):
        for key in [k for k, (ms, _) in self.later.items() if ms == 50]:
            self.later.pop(key)[1]()

    def pull(self, start, *to):
        """Drag from one place on the tree to others, in cells."""
        event = lambda at: SimpleNamespace(**dict(zip("xy", self.w._at(*at))))
        self.w._hover(event(start))
        self.w._press(event(start))
        for at in to:
            self.w._drag(event(at))
        self.w._release(event(to[-1] if to else start))

    def press(self, name):
        self.w.buttons[name].invoke()

    def can(self, name):
        return self.w.buttons[name].instate(["!disabled"])

    def test_building_one_and_living_with_it(self):
        a = self.a
        self.press("Add platform")
        self.press("Add platform")
        self.assertEqual(len(self.w.tree.flats), 3)
        self.assertIsNone(a.settings["tree"])  # not before it is saved
        built = trees.middle(self.w.tree)
        self.press("Use this tree")
        self.assertIsNone(self.w.window)
        self.assertEqual((a.settings["tree"], trees.read(self.saved()["tree"])), (built, built))
        self.assertEqual(app.load_settings()["tree"], built)
        self.tick(.2, poll=True)
        s, top = a.scale, max(built.flats, key=lambda f: f.top)
        self.assertEqual(self.place(a.props["tree"].window)[1], FLOOR - (built.height + 3) * s)
        self.assertEqual(len([l for l in a._live_ledges() if app.on_tree(l.window)]), 3)
        x = a._spot("tree") + (top.left + top.right) / 2 * s  # carry the cat up there
        self.mouse("<Button-1>", (a.cat.x, a.cat.y - 60))
        self.mouse("<B1-Motion>", (x, FLOOR - (top.top + SCRUFF) * s - 10))
        self.tick(.3)
        self.mouse("<ButtonRelease-1>")
        self.tick(1)
        self.assertTrue(app.on_tree(a.cat.perch))
        self.assertGreaterEqual(a._spot("tree") - built.half * s, LEFT)

    def test_pulling_parts_about(self):
        self.pull((10, 54), (10, 60), (10, 74))  # the platform, upwards, with its pole
        self.assertEqual(self.w.tree, trees.Tree((trees.Pole(0, 0, 71),), (trees.Flat(-22, 22, 76),)))
        self.pull((22, 73.5), (40, 73.5))  # its right handle
        self.pull((-22, 73.5), (-30, 73.5))
        self.assertEqual(self.w.tree.flats[0], trees.Flat(-30, 40, 76))
        self.pull((0, 30), (20, 30))  # the pole
        self.assertEqual(self.w.tree.poles[0].x, 20)
        self.w._nudge(-1, 0)
        self.assertEqual(self.w.tree.poles[0].x, 19)
        for _ in range(5):
            self.press("Undo")
        self.assertEqual(self.w.tree, trees.ORIGINAL)
        self.assertFalse(self.can("Undo") or self.can("Original tree"))
        self.pull((0, 30), (30, 30), (0, 30))  # there and back is no change
        self.assertFalse(self.can("Undo"))
        self.pull((50, 120))  # nothing there
        self.assertIsNone(self.w.chosen)

    def test_only_a_sound_tree_can_be_used(self):
        self.pull((0, 30), (50, 30))  # the pole, out from under the platform
        self.assertIn("holds", self.w.hint["text"])
        self.assertFalse(self.can("Use this tree"))
        self.w._save()
        self.assertIsNotNone(self.w.window)
        self.press("Undo")
        self.pull((10, 54))
        self.press("Remove")
        self.assertTrue(self.can("Use this tree"))  # just a pole
        self.pull((0, 30))
        self.press("Remove")
        self.assertIn("at least one", self.w.hint["text"])
        self.assertFalse(self.can("Use this tree"))
        for _ in range(9):
            self.press("Add platform")
        self.assertIn("no room", self.w.hint["text"])

    def test_a_bare_pole_has_no_ball(self):
        self.pull((10, 54))
        self.press("Remove")
        self.press("Use this tree")
        self.tick(.2, poll=True)
        self.assertIsNone(self.a._dangling())
        self.assertEqual(self.place(self.a.rope.window), (-9000, -9000))
        self.choose("Looks", "Build a cat tree")
        self.run_later()
        self.press("Original tree")
        self.press("Use this tree")
        self.tick()
        self.assertIsNone(self.saved()["tree"])
        self.assertGreater(self.place(self.a.rope.window)[0], LEFT)

    def test_closing_it_keeps_what_was_begun(self):
        self.press("Add platform")
        begun = self.w.tree
        self.w.close()
        self.assertIsNone(self.a.settings["tree"])
        self.choose("Looks", "Build a cat tree")
        self.run_later()
        self.assertEqual(self.w.tree, begun)
        self.assertIn("left off", self.w.hint["text"])
        self.a._build_tree()  # again, while it is open
        self.assertEqual(self.w.tree, begun)


class Drawing(Base):
    def test_everything_is_put_where_the_brain_says(self):
        a, s = self.a, self.a.scale
        self.tick(.5, poll=True)
        self.assertEqual(self.place(a.body), (round(a.cat.x - app.W * s / 2), round(a.cat.y - app.GROUND * s)))
        for name in ("house", "tree", "food", "water", "ball"):
            x, y = self.place(a.props[name].window)
            self.assertTrue(LEFT - 100 <= x <= RIGHT and 0 < y < FLOOR, (name, x, y))
        self.assertGreater(self.place(a.rope.window)[0], LEFT)
        self.assertEqual(self.place(a.bubble.window), (-9000, -9000))  # nothing to say
        self.assertTrue(self.later)  # the next tick

    def test_effects_come_and_go(self):
        a = self.a
        shown = lambda: [i for i in a.icons if i.shown]
        a.cat._emit("heart")
        self.tick()
        self.assertEqual(len(shown()), len(a.cat.particles))
        a.cat.particles = []
        self.tick()
        self.assertEqual(shown(), [])

    def test_changing_size_and_coat_redraws(self):
        self.tick()
        before = self.a.drawn[0]
        self.choose("Looks", "Large")
        self.choose("Looks", "Calico")
        self.tick()
        self.assertIsNot(self.a.drawn[0], before)
        self.assertEqual((self.a.cat.scale, int(self.a.canvas["width"])), (4, app.W * 4))
        self.assertEqual((self.saved()["size"], self.saved()["coat"]), ("Large", "Calico"))

    def test_without_furniture_there_is_none(self):
        self.tick()
        self.choose("Settings", "Keep a house, toys and bowls")
        self.tick()
        for prop in (*self.a.props.values(), self.a.rope):
            self.assertLess(self.place(prop.window)[1], -8000)

    def test_hides_from_fullscreen_apps_and_comes_back(self):
        self.tick(poll=True)
        self.desk.full = True
        self.tick(poll=True)
        self.assertTrue(self.a.hidden)
        self.assertIn(mock.call(self.a.hwnd, False), self.desktop["set_visible"].mock_calls)
        self.assertEqual(self.later[len(self.later) - 1][0], 500)
        self.desk.full = False
        self.tick(poll=True)
        self.assertIn(mock.call(self.a.hwnd, True), self.desktop["set_visible"].mock_calls)

    def test_gets_back_in_front_of_the_taskbar_but_not_of_her_menu(self):
        self.tick(poll=True)
        self.desktop["raise_above_taskbar"].assert_not_called()
        self.desk.covered = self.a.menu_open = True
        self.tick(poll=True)
        self.desktop["raise_above_taskbar"].assert_not_called()
        self.a.menu_open = False
        self.tick(poll=True)
        self.assertIn(mock.call(self.a.hwnd), self.desktop["raise_above_taskbar"].mock_calls)

    def test_a_crash_leaves_a_note(self):
        with contextlib.redirect_stderr(io.StringIO()):
            try:
                raise RuntimeError("oh no")
            except RuntimeError as e:
                self.a._crashed(type(e), e, e.__traceback__)
        self.assertIn("oh no", (self.home / "error.log").read_text("utf-8"))
        self.assertRaises(tk.TclError, self.a.root.winfo_exists)

    def test_settings_come_back_after_a_restart(self):
        self.a.settings.update(name="Miso", coat="Tuxedo", size="Small", climb=False, stash=[["a", "b"]], reminders=[[5.0, "x"]], focus=[1.0, 2.0],
                               helper="claude", server="127.0.0.1:1", folder="D:\\", spots={"house": .1, "tree": .5}, glass=[2.0, 7.0])
        self.a._save()
        self.assertEqual(app.load_settings(), self.a.settings)


class Mouse(Base):
    def test_carried_and_thrown(self):
        a = self.a
        self.tick()
        x, y = a.cat.x, a.cat.y - 60
        with mock.patch.object(a.cat, "drop", wraps=a.cat.drop) as drop:
            self.drag((x, y), (x + 40, y - 100), (x + 80, y - 200), (x + 120, y - 300))
        vx, vy = drop.call_args[0]
        self.assertTrue(vx > 0 > vy)
        self.assertFalse(a.cat.grounded)
        self.assertTrue(self.tick(10, until=lambda: a.cat.grounded))

    def test_a_shaky_click_is_still_a_click(self):
        self.tick()
        x, y = self.a.cat.x, self.a.cat.y - 60
        self.drag((x, y), (x + 3, y + 3))
        self.assertEqual((self.a.cat.doing, self.a.dragging), ("petted", False))

    def test_stroking(self):
        self.tick()
        for i in range(20):
            self.mouse("<Motion>", (self.a.cat.x + i * 12, self.a.cat.y - 60))
        self.tick()
        self.assertEqual(self.a.cat.doing, "petted")

    def click(self, times):
        for _ in range(times):
            self.mouse("<Button-1>")
            self.mouse("<ButtonRelease-1>")

    def test_two_clicks_open_the_box_but_five_are_for_her_belly(self):
        a = self.a
        self.tick()
        self.click(2)
        self.assertEqual([ms for ms, do in self.later.values() if do == a._open_ask], [400])
        self.click(3)
        self.assertNotIn(a._open_ask, [do for _, do in self.later.values()])
        self.tick()
        self.assertEqual(a.cat.doing, "belly")
        self.assertGreater(self.place(a.window)[0], LEFT)  # there to catch the clicks still coming
        self.tick(2)
        self.assertEqual(self.place(a.window)[0], -9000)

    def test_throwing_the_ball(self):
        a, label = self.a, self.a.props["ball"].canvas
        self.tick()
        x = a.ball.x
        self.mouse("<Button-1>", (x, 900), label)
        self.assertTrue(a.ball.held)
        self.mouse("<ButtonRelease-1>", None, label)
        self.assertEqual((a.ball.held, a.ball.thrown), (False, False))  # only put down
        self.drag((x, 900), (x - 50, 860), (x - 100, 820), widget=label)
        self.assertTrue(a.ball.thrown and a.ball.vx < 0)
        self.assertGreaterEqual(a.ball.vx, -300 * a.scale)

    def test_furniture_can_be_moved_but_stays_on_the_taskbar(self):
        a = self.a
        self.tick()
        for name in ("house", "tree"):
            x = a._spot(name)
            self.drag((x, 950), (x - 300, 950), widget=a.props[name].canvas)
            self.assertAlmostEqual(a._spot(name), x - 300, delta=1)
            self.assertAlmostEqual(self.saved()["spots"][name], a.settings["spots"][name])
            self.drag((x, 950), (x + 9000, 950), widget=a.props[name].canvas)
            self.assertEqual(a.settings["spots"][name], 1)
        self.assertFalse(a.shelf.open)

    def test_a_click_on_the_house_opens_and_closes_the_stash(self):
        a = self.a
        self.tick()
        for want in (True, False):
            self.drag((a._spot("house"), 950), widget=a.props["house"].canvas)
            self.assertEqual(a.shelf.open, want)

    def test_clicking_elsewhere_closes_the_stash(self):
        self.a._show_shelf()
        self.a.opened -= 1
        x, y, *_ = self.a.shelf.box
        for at, button, want in (((x + 5, y + 5), True, True), ((x - 50, y), False, True), ((x - 50, y), True, False)):
            self.desk.cursor, self.desk.mouse = at, button
            self.tick()
            self.assertEqual(self.a.shelf.open, want)

    def test_filling_the_bowls(self):
        a = self.a
        self.tick()
        for name, doing in (("food", "eat"), ("water", "drink")):
            a.bowls[name].level = 0
            a.cat._do("sit")
            self.drag((LEFT, 950), (LEFT + 50, 950), widget=a.props[name].canvas)  # they can't be dragged
            self.assertEqual((a.bowls[name].level, a.cat.doing), (3, doing))
        self.assertAlmostEqual(self.saved()["glass"][1], time.time(), delta=5)

    def test_swinging_the_ball_on_the_tree(self):
        a = self.a
        self.tick()
        a._grab_dangle()
        x, y = a._spot("tree"), 800
        for i in range(5):
            self.desk.cursor = round(x + 20 * i), y
            self.tick()
        self.assertEqual(a.dangle.held, self.desk.cursor)
        self.mouse("<ButtonRelease-1>", None, a.rope.canvas)
        self.assertEqual((a.dangle.held, a.moving, a.cat.doing), (None, None, "dangle"))
        self.assertFalse(a.dangle.still)

    def test_the_two_balls_knock_into_each_other(self):
        a, s = self.a, self.a.scale
        self.tick()
        rest = a.dangle.x
        a.ball.x, a.ball.y, a.ball.vx, a.ball.vy = rest + 12 * s, FLOOR - 28 * s, -150 * s, 0
        self.assertTrue(self.tick(.3, until=lambda: a.dangle.x < rest - 5 * s))
        self.assertGreater(a.ball.vx, -100 * s)

    def test_notices_something_being_dragged_its_way(self):
        a = self.a
        self.tick()
        near = round(a.cat.x), round(a.cat.y - 60)
        for at, button, want in (((near[0] - 400, 300), True, False), (near, True, True), (near, False, False), (near, True, False)):
            self.desk.cursor, self.desk.mouse = at, button
            self.assertEqual(a._offered(), want, (at, button))


class Desktop(Base):
    def test_knows_the_edges_of_windows_and_follows_a_drag(self):
        a, windows = self.a, self.desk.windows
        windows[5] = LEFT + 200, 500, LEFT + 900, 800
        self.tick(poll=True)
        top = next(l for l in a.ledges if l.window == 5)
        self.assertEqual((top.y, top.button), (500, LEFT + 900 - 115))
        a.cat.perch = 5
        windows[5] = LEFT + 230, 520, LEFT + 930, 820  # before the next poll
        moved = next(l for l in a._live_ledges() if l.window == 5)
        self.assertEqual((moved.left - top.left, moved.y, moved.button - top.button), (30, 520, 30))
        a.settings["climb"] = False
        self.tick(poll=True)
        self.assertEqual(a.ledges, [])

    def test_asks_a_window_to_minimise(self):
        self.tick()
        self.a.cat.wants = 5
        with mock.patch.object(self.a.cat, "update", return_value=self.a.cat._show("sit")):
            self.tick()
        self.desktop["minimize"].assert_called_once_with(5)
        self.assertIsNone(self.a.cat.wants)

    def test_an_icon_is_borrowed_and_given_back(self):
        a = self.a
        home = LEFT + 420, 1020
        a.buttons = [(LEFT + 400, 1000, LEFT + 440, 1040), (0, 0, 40, 40)]  # the other is on some other screen's taskbar
        self.assertEqual(list(a._icons()), [home])
        icon = lambda x, y, w, h: [[(250, 0, 0) if 5 < i < w - 5 and 5 < j < h - 5 else (0, 0, 0) for i in range(w)] for j in range(h)]
        with mock.patch.object(desktop, "screen_pixels", side_effect=icon):
            a.cat.toy = Toy(home, *home)
            a._draw_toy()
            self.assertFalse(a.toy.shown)  # not until it moves
            a.cat.toy.x += 30
            a._draw_toy()
            patch, copy = (self.place(w) for w in a.toy.windows)
            self.assertEqual((copy[0] - patch[0], patch[1]), (30, copy[1]))
            a.cat.toy = None
            a._draw_toy()
            self.assertEqual([self.place(w)[0] for w in a.toy.windows], [-9000] * 2)
        with mock.patch.object(desktop, "screen_pixels", side_effect=lambda x, y, w, h: [[(0, 0, 0)] * w] * h):  # nothing to see
            a.cat._do("icon")
            a.cat.toy = Toy(home, *home)
            a._draw_toy()
        self.assertEqual((a.cat.doing, a.cat.toy), ("sit", None))
        a.settings["icons"] = False
        self.assertEqual(a._icons(), {})

    def test_the_water_bowl_keeps_time_with_your_glass(self):
        a, bowl = self.a, self.a.bowls["water"]
        now = time.time()
        for ago, level, want in ((60, 2, None), (600, 2, 2), (5 * 3600, 0, 3)):  # too soon to save, saved, and a new day
            a.settings["glass"], bowl.level = [1, now - ago], level
            a._sip()
            self.assertEqual(a.settings["glass"][0], want or 1)
        bowl.level = 2
        for idle, falls in ((0, True), (900, False)):
            before, a.idle = bowl.level, idle
            self.tick(1)
            self.assertEqual(bowl.level < before, falls)


class Talking(Base):
    def say(self, **kw):
        message = inbox.Message("Build", "done in 2m", **kw)
        self.a.arriving.put(message)
        self.tick(poll=True)
        self.tick()
        self.assertIs(self.a.bubble.message, message)
        return message

    def hit(self, tag=None):
        """Click the corner of a part of the bubble, or its text."""
        c = self.a.bubble.canvas
        x, y = c.bbox(tag)[:2] if tag else (20, 20)
        c.event_generate("<Motion>", x=x + 3, y=y + 3)
        c.event_generate("<Button-1>", x=x + 3, y=y + 3)

    def test_the_bubble_opens_what_it_is_about(self):
        self.say(window=5)
        self.hit()
        self.desktop["bring_up"].assert_called_once_with(5)
        self.assertEqual(self.a.mail, [])

    def test_its_cross_only_dismisses(self):
        self.say(window=5)
        self.hit("close")
        self.desktop["bring_up"].assert_not_called()
        self.assertEqual(self.a.mail, [])
        self.tick()
        self.assertIsNone(self.a.bubble.message)

    def test_a_click_on_her_dismisses_it_too(self):
        self.say()
        self.mouse("<Button-1>")
        self.mouse("<ButtonRelease-1>")
        self.assertEqual(self.a.mail, [])

    def test_its_button(self):
        self.a._set("reminders", [[time.time() - 1, "Tea"]])
        self.tick(poll=True)
        self.tick()
        self.hit("button")
        (due, what), = self.saved()["reminders"]
        self.assertEqual(what, "Tea")
        self.assertAlmostEqual(due - time.time(), 600, delta=5)

    def test_a_downloaded_file_is_shown_in_its_folder(self):
        file = self.home / "film.mp4"
        file.write_text("x")
        self.say(file=str(file))
        self.a._open_message()
        self.desktop["reveal"].assert_called_once_with(str(file))

    def test_an_answer_is_copied_but_not_lost_to_a_stray_click(self):
        a = self.a
        self.say(copy="the answer", button="Copy", asked=True)
        a._open_message()
        self.mouse("<Button-1>")
        self.mouse("<ButtonRelease-1>")
        self.assertEqual(len(a.mail), 1)
        with mock.patch.object(a.root, "clipboard_clear") as clear, mock.patch.object(a.root, "clipboard_append") as append:
            a._press_button()
        clear.assert_called_once()
        append.assert_called_once_with("the answer")
        self.assertEqual(a.mail, [])

    def test_asking_for_something(self):
        a, box = self.a, self.a.askbox
        self.tick()
        a._open_ask()
        self.assertTrue(box.open)
        self.tick()
        self.assertEqual(a.cat.doing, "listen")
        box.text.set("tea in 10 min")
        self.assertIn("tea", box.hint["text"])
        box._enter()
        self.assertEqual((box.open, box.text.get(), self.saved()["reminders"][0][1]), (False, "", "Tea"))
        self.focus.assert_called()

    def test_the_box_keeps_what_it_did_not_understand(self):
        box = self.a.askbox
        self.a._open_ask()
        box.text.set("blah")
        box._enter()
        self.assertTrue(box.open and box.text.get() == "blah")
        box.hide()
        self.assertEqual((box.open, box.text.get(), self.place(box.window)[0]), (False, "blah", -9000))

    def test_the_box_names_the_ai_in_use(self):
        self.a.settings["helper"] = "claude"
        self.a.askbox.text.set("why is the sky blue")
        self.assertIn("Claude", self.a.askbox.hint["text"])


class Asked(Base):
    """What Claude Code asks, with a button for each option."""

    def setUp(self):
        super().setUp()
        self.a._set("answer", True)
        self.ask()

    def ask(self, name="ab", window=7):
        path = self.home / "questions" / f"{name}.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps({"id": name, "title": "Claude: app", "question": "Tea or coffee?", "options": [["Tea", "Hot"], ["Coffee", ""]], "window": window}))
        return path

    def show(self):
        self.tick(poll=True)
        self.tick(2, until=lambda: self.a.bubble.message is self.a._mail())  # the cat looks pleased for a moment between two
        return self.a.bubble.message

    def hit(self, tag, waited=1):
        b = self.a.bubble
        b.since = time.monotonic() - waited
        x, y = b.canvas.bbox(tag)[:2] if tag else (20, 20)
        b.canvas.event_generate("<Motion>", x=x + 3, y=y + 3)
        b.canvas.event_generate("<Button-1>", x=x + 3, y=y + 3)

    def told(self, name="ab"):
        return json.loads((self.home / "questions" / f"{name}.json").read_text()).get("answer")

    def test_a_click_picks_an_option_but_not_right_away(self):
        self.assertEqual(self.show().detail, "Tea or coffee?")
        self.hit("option1", waited=.2)
        self.assertEqual((self.told(), len(self.a.mail)), (None, 1))
        self.hit("option1")
        self.assertEqual((self.told(), self.a.mail), ("Coffee", []))
        self.assertIsNone(self.show())
        self.desktop["bring_up"].assert_not_called()

    def test_it_can_be_left_for_the_terminal(self):
        for tag, opened in (("close", 0), (None, 1)):
            path = self.ask()
            self.show()
            self.hit(tag)
            self.assertEqual((path.exists(), self.a.mail, self.desktop["bring_up"].call_count), (False, [], opened))

    def test_only_shown_away_from_where_it_was_asked(self):
        self.assertIsNotNone(self.show())
        self.focused.return_value = 7
        self.assertIsNone(self.show())
        self.focused.return_value = 99
        self.assertIsNotNone(self.show())
        self.focused.return_value = 7
        tab = self.ask().with_suffix(".tab")
        tab.touch()  # it is that window, but another tab of it
        self.assertIsNotNone(self.show())
        tab.unlink()
        self.assertIsNone(self.show())
        self.focused.return_value = 99
        self.ask().unlink()  # answered over there
        self.assertIsNone(self.show())

    def test_stays_the_same_message_while_it_waits(self):
        message, since = self.show(), self.a.bubble.since
        self.assertIs(self.show(), message)
        self.assertEqual(self.a.bubble.since, since)

    def test_goes_first_and_the_rest_comes_after(self):
        a, M = self.a, inbox.Message
        a.mail = [M("film", "done"), M("Claude: app", "needs your permission", False, origin="Claude ab"), M("Claude: app", "needs your permission", False, origin="Claude b")]
        self.show()
        self.assertEqual([m.detail for m in a.mail], ["Tea or coffee?", "done", "needs your permission"])
        a._arrived(M("Tests", "passed", origin="Claude ab"))  # said by an agent that works for the one that asks
        self.assertEqual(a.mail[0].detail, "Tea or coffee?")
        a._set("focus", [0, 9e9])
        self.assertEqual(a._mail().detail, "Tea or coffee?")  # the agent can't go on without
        a._set("focus", None)
        a._pick(a.mail[0], "Tea")
        self.assertEqual(self.show().detail, "done")

    def test_not_when_switched_off(self):
        for field in ("answer", "messages"):
            self.assertIsNotNone(self.show())
            self.a._set(field, False)
            self.assertIsNone(self.show())
            self.a._set(field, True)

    def test_a_command_to_allow_or_deny(self):
        path = self.home / "questions" / "ab.json"
        def ask(switch="allow"):
            self.a._set(switch, True)
            path.write_text(json.dumps({"id": str(time.time()), "title": "Codex: app", "question": "wants to run this:", "code": "git push --force\necho done", "switch": switch,
                                        "origin": "Codex ab", "options": [["Allow once", ""], ["Deny", ""]], "window": 7}))
            return self.show()
        self.assertEqual(ask().origin, "Codex ab")
        texts = [self.a.bubble.canvas.itemcget(i, "text") for i in self.a.bubble.canvas.find_all() if self.a.bubble.canvas.type(i) == "text"]
        self.assertEqual(texts, ["Codex: app", "wants to run this:", "git push --force\necho done", "Allow once", "Deny"])
        self.hit("option0", waited=.2)
        self.assertIsNone(self.told())
        self.hit("option0")
        self.assertEqual(self.told(), "Allow once")
        ask()
        self.hit("option1")
        self.assertEqual(self.told(), "Deny")
        for switch, field in (("allow", "allow"), ("allow_codex", "allow_codex"), ("allow", "messages")):
            self.assertIsNotNone(ask(switch))
            self.a._set(field, False)
            self.assertIsNone(self.show())
            self.assertFalse(path.exists())  # Codex would wait with its own question for as long as this is there
            self.a._set("messages", True)

    def test_the_switches_for_permissions(self):
        for agent, label, field in ((app.claude_hook.CLAUDE, "Claude's permissions", "allow"), (app.claude_hook.CODEX, "Codex's permissions", "allow_codex")):
            self.patch(app.claude_hook, "installed", lambda agent, one=agent: agent is one)
            self.assertFalse(self.a.settings[field])
            with mock.patch.object(app.claude_hook, "set_installed", side_effect=lambda *_, **__: self.assertTrue(self.saved()[field])) as connect:
                self.choose("Tells you", label)
                self.choose("Tells you", label)
            connect.assert_called_once_with(True, agent=agent)
            self.assertFalse(self.saved()[field])
            self.a.panel.hide()

    def test_the_switch(self):
        self.choose("Tells you")
        self.assertNotIn("Claude's questions", self.a.panel.keys)  # nothing to answer until it is connected
        self.a.panel.hide()
        self.a._set("answer", False)
        self.patch(app.claude_hook, "installed", lambda agent: agent is app.claude_hook.CLAUDE)
        with mock.patch.object(app.claude_hook, "set_installed") as connect:
            self.choose("Tells you", "Claude's questions")
            connect.assert_called_once_with(True, agent=app.claude_hook.CLAUDE)  # what was connected earlier lacks the hook
            self.assertTrue(self.saved()["answer"])
            self.choose("Tells you", "Claude's questions")
        connect.assert_called_once()
        self.assertFalse(self.saved()["answer"])


class Called(Base):
    """What scripts ask for."""

    def test_a_script_has_only_its_latest_word_shown(self):
        for detail in ("10%", "20%"):
            self.a.arriving.put(inbox.Message("Backup", detail, called=True))
        self.a.arriving.put(inbox.Message("Other", "x", called=True))
        self.tick(poll=True)
        self.assertEqual([m.detail for m in self.a.mail], ["20%", "x"])

    def test_only_the_latest_from_the_same_session_waits(self):
        def arrive(*messages):
            for m in messages:
                self.a.arriving.put(m)
            self.tick(poll=True)
            return [m.detail for m in self.a.mail]
        M = inbox.Message
        self.assertEqual(arrive(M("Claude: app", "asks", origin="Claude a"), M("Claude: app", "b's", origin="Claude b"), M("npm test", "one", origin="shell 5"),
                                M("film", "done"), M("film 2", "done too")), ["asks", "b's", "one", "done", "done too"])
        self.assertEqual(arrive(M("Claude: app", "finished", origin="Claude a"), M("npm build", "two", origin="shell 5")),
                         ["b's", "done", "done too", "finished", "two"])
        # What an agent says over MCP comes without its session, which its hook tells a moment later.
        self.assertEqual(arrive(M("Tests", "passed", called=True))[-2:], ["two", "passed"])
        self.assertEqual(arrive(M("", "", claims="Tests", origin="Claude a")), ["b's", "done", "done too", "two", "passed"])
        self.assertEqual(arrive(M("Deploy", "over", called=True), M("Claude: app", "end", origin="Claude a"), M("", "", claims="Deploy", origin="Claude a"))[-2:],
                         ["two", "end"])  # and if that takes longer, what came after it is still the latest
        self.assertEqual(arrive(M("", "", claims="Tests", origin="Claude b"))[0], "b's")  # dismissed already

    def test_a_failure_waits_to_be_dismissed(self):
        def arrive(*messages):
            for m in messages:
                self.a.arriving.put(m)
            self.tick(poll=True)
            return [m.detail for m in self.a.mail]
        M = inbox.Message
        shell, claude = dict(origin="shell 5"), dict(origin="Claude a")
        self.assertEqual(arrive(M("npm test", "failed", False, **shell), M("npm build", "done", **shell)), ["failed", "done"])
        self.assertEqual(arrive(M("npm build", "failed too", False, **shell)), ["failed", "failed too"])
        self.assertEqual(arrive(M("npm test", "done", **shell)), ["failed too", "done"])  # run again, so its failure is old news
        self.a._dismiss()
        self.assertEqual(arrive(), ["done"])
        self.a._dismiss()
        # An agent's failure, which its hook says the session of a moment later.
        self.assertEqual(arrive(M("Tests", "3 failed", False, called=True), M("", "", claims="Tests", **claude),
                                M("Claude: app", "finished in 5m", **claude)), ["3 failed", "finished in 5m"])
        # A question is shown first, as the agent waits for it, and goes once the session does.
        self.assertEqual(arrive(M("Claude: app", "needs your permission", False, **claude)), ["needs your permission", "3 failed"])
        self.assertEqual(arrive(M("Claude: app", "finished in 6m", **claude)), ["3 failed", "finished in 6m"])
        self.assertEqual(arrive(M("Tests", "passed", called=True), M("", "", claims="Tests", **claude)), ["passed"])
        # What an agent itself marks as failed is a failure, however it is worded.
        self.assertEqual(arrive(M("Deploy", "needs a token", False, called=True, **claude), M("Claude: app", "finished", **claude)),
                         ["needs a token", "finished"])

    def test_every_trick_is_one_from_the_menu(self):
        a = self.a
        for trick, doing in ((t, t) for t in app.TRICKS):
            a._arrived(inbox.Message("", "", trick=trick))
            self.assertEqual(a.cat.doing, doing)
        self.assertEqual(a.mail, [])

    def test_no_trick_that_is_off_or_unknown_or_unwelcome(self):
        a = self.a
        a.settings["furniture"] = False
        for trick in ("ball", "self-destruct"):
            a._arrived(inbox.Message("", "", trick=trick))
        a._set("focus", [0, 9e9])
        a._arrived(inbox.Message("", "", trick="come"))
        self.assertEqual(a.cat.doing, "sit")


class Menu(Base):
    def test_says_its_version(self):
        self.assertEqual(self.a._contents().tabs["Settings"][-1].rows[0].label, f"deskcat {app.__version__}")

    def test_every_switch_is_saved(self):
        a = self.a
        switches = {"Tells you": {"It is time to drink water": "thirst", "It is time to stretch": "breaks", "The PC is struggling": "mood",
                                  "A download is done": "downloads", "A long command ends": "messages"},
                    "Settings": {"Climb on windows": "climb", "Minimise windows": "prank", "Play with taskbar icons": "icons",
                                 "Keep a house, toys and bowls": "furniture"}}
        for tab, labels in switches.items():
            for label, field in labels.items():
                a.settings = app.default_settings()
                for want in (False, True):
                    self.choose(tab, label)
                    self.assertIs(self.saved()[field], want, label)
                    self.assertTrue(a.panel.open)
        self.assertEqual({r.label for parts in a._contents().tabs.values() for p in parts if p.kind == "switches" for r in p.rows},
                         {label for labels in switches.values() for label in labels} | {"Claude Code is done", "Codex is done"}, "a new switch: add it to this test")

    def test_may_have_to_ask_before_it_sees_windows(self):
        a, sight = self.a, ["off"]
        self.assertNotIn("See windows", self.rows())
        self.patch(desktop, "sight", lambda: sight[0])
        switch = self.patch(desktop, "set_sight", mock.Mock(side_effect=lambda on: sight.__setitem__(0, "waiting" if on else "off")))
        a.settings["climb"] = a.settings["prank"] = False  # as when it can't be done
        row = self.rows()["See windows"]
        self.assertIs(row.ticked, False)
        row.do()
        self.assertEqual((a.settings["climb"], a.settings["prank"], a.mail[-1].title), (True, True, "One more step"))
        row = self.rows()["See windows (sign out once)"]
        self.assertIs(row.ticked, True)
        row.do()
        self.assertEqual([c.args for c in switch.call_args_list], [(True,), (False,)])
        for state, shown in (("on", True), ("off", False), ("waiting", False), ("no", False), (None, True)):  # as it is now, not as it was at the start
            sight[0] = state
            self.assertEqual([label in self.rows() for label in ("Climb on windows", "Minimise windows")], [shown] * 2, state)
        self.assertNotIn("See windows", self.rows())
        sight[0] = "no"
        self.assertNotIn("See windows", self.rows())
        a.settings["furniture"] = False
        self.assertFalse(self.rows()["Climb"].enabled)
        sight[0], switch.side_effect = "off", OSError
        self.rows()["See windows"].do()
        self.assertFalse(a.mail[-1].ok)

    def test_everything_the_cat_can_be_told_to_do(self):
        a = self.a
        for label, doing in (("Come here", "come"), ("Nap time", "nap"), ("Eat", "eat"), ("Drink", "drink"), ("Climb", "climb"),
                             ("Take an icon", "icon"), ("Scratch", "scratch"), ("Play ball", "ball")):
            self.choose("Play", label)
            self.assertEqual((a.cat.doing, a.panel.open), (doing, False))
        self.choose("Play", "Open the stash")
        self.assertTrue(a.shelf.open)
        self.choose("Play", "Goodbye")
        self.assertRaises(tk.TclError, a.root.winfo_exists)

    def test_what_makes_no_sense_now_cannot_be_chosen(self):
        self.a.settings["furniture"] = False
        self.choose("Play", "Eat")
        self.assertEqual((self.a.cat.doing == "eat", self.a.panel.open), (False, True))

    def test_looks(self):
        a, panel = self.a, self.a.panel
        self.tick()
        self.choose("Looks", "Calico")
        self.choose("Looks", "Small")
        small = panel.box
        self.choose("Looks", "Large")
        self.assertEqual((self.saved()["coat"], self.saved()["size"]), ("Calico", "Large"))
        self.assertLess(panel.box[1], small[1])  # out of the way of a taller cat

    def test_a_name(self):
        a, panel = self.a, self.a.panel
        self.choose("Looks")
        panel.name.set(" Miso ")
        self.click(panel.keys["Save"])
        self.assertEqual((self.saved()["name"], panel.title["text"]), ("Miso", "Miso"))
        a._open_ask()
        self.assertEqual(a.askbox.title["text"], "What can Miso do for you?")
        self.choose("Play", "Open Miso's stash")
        self.assertIn("Miso, the tree", a.shelf.body.winfo_children()[0]["text"])
        self.choose("Looks")
        panel.name.set("")
        self.click(panel.keys["Save"])
        self.assertEqual((self.saved()["name"], panel.title["text"]), ("", "Your cat"))

    def test_focus(self):
        self.choose("Play", "50 min")
        start, end = self.saved()["focus"]
        self.assertEqual(end - start, 3000)
        self.choose("Play")
        self.assertIn("50 min left", self.a.panel.says["text"])
        self.choose("Play", "End focus")
        self.assertIsNone(self.saved()["focus"])

    def test_reminders_can_be_cancelled_however_many_there_are(self):
        a = self.a
        self.choose("Tells you")
        high = a.panel.high
        a.settings["reminders"] = [[time.time() + 9999 * i, f"Tea {i}"] for i in range(1, 6)]
        a.panel.refresh()
        self.assertGreaterEqual(a.panel.high, high)
        kept = lambda: [r for r in a.panel.keys if ": Tea" in r]
        self.assertEqual(len(kept()), 3)
        self.click(a.panel.keys["Show others (2)"])
        self.assertEqual([r[-1] for r in kept()], ["4", "5"])
        self.click(a.panel.keys[kept()[1]])
        self.assertEqual([what for _, what in self.saved()["reminders"]], ["Tea 1", "Tea 2", "Tea 3", "Tea 4"])
        self.assertTrue(a.panel.open)

    def test_choosing_who_answers(self):
        self.patch(threading.Thread, "start", threading.Thread.run)  # looked for each time the menu opens
        self.choose("Settings", "Ollama: tiny:1b")
        self.assertEqual(self.saved()["helper"], "ollama:tiny:1b")
        self.a.helpers = []  # it is still listed if it can't be found for now
        self.assertEqual(self.rows()["Ollama: tiny:1b"].note, "stays on this PC")
        self.choose("Settings", "Off")
        self.assertIsNone(self.saved()["helper"])
        self.a.helpers = []
        self.assertFalse(self.a._answer_rows()[-1].enabled)

    def test_starting_with_windows_and_claude(self):
        self.choose("Play", f"Start with {desktop.NAME}")
        self.desktop["set_autostart"].assert_called_once_with(True)
        with mock.patch.object(app.claude_hook, "set_installed", side_effect=(None, ValueError)) as connect:
            self.choose("Tells you", "Claude Code is done")
            self.assertEqual(self.a.mail, [])
            self.choose("Tells you", "Claude Code is done")
        connect.assert_called_with(True, agent=app.claude_hook.CLAUDE)
        self.assertIn("couldn't", self.a.mail[0].detail)

    def test_codex_wants_to_be_asked_as_well(self):
        with mock.patch.object(app.claude_hook, "set_installed") as connect:
            self.choose("Tells you", "Codex is done")
        connect.assert_called_once_with(True, agent=app.claude_hook.CODEX)
        self.assertIn("/hooks", self.a.mail[0].detail)

    def test_asking_from_the_menu(self):
        a, panel = self.a, self.a.panel
        self.choose("Play")
        for typed, reply, fine in (("blah", "", False), ("tea in 10 min", "tea", True)):
            panel.text.set(typed)
            self.assertIn(reply, panel.says["text"])
            panel._enter()
            self.assertEqual(panel.open, not fine)
        self.assertEqual((panel.text.get(), self.saved()["reminders"][0][1]), ("", "Tea"))

    def test_the_cat_waits_under_it_and_gets_its_say_later(self):
        a = self.a
        self.tick()
        self.choose("Play")
        self.tick()
        self.assertEqual(a.cat.doing, "listen")
        a.mail.append(inbox.Message("Hello", "there"))
        a.cat.speaking = True
        a._draw_message()
        self.assertEqual(self.place(a.bubble.window)[0], -9000)

    def test_gives_the_focus_back_however_it_is_closed(self):
        panel = self.a.panel
        self.tick()

        def outside():
            self.desk.mouse, self.desk.cursor = True, (LEFT + 5, 5)
            self.tick()
            self.desk.mouse = False

        def full():
            self.desk.full = True
            self.tick(poll=True)
        for close in (lambda: self.mouse("<Button-3>"), lambda: panel._left(), outside, full):
            self.focus.reset_mock(), self.return_focus.reset_mock()
            self.choose("Play")
            window = desktop.handle(panel.window)
            self.focus.assert_called_once_with(window)
            close()
            self.return_focus.assert_called_once_with(window, 99)
            self.assertEqual((panel.open, self.place(panel.window)[0]), (False, -9000))

    def test_a_click_inside_does_not_close_it(self):
        self.choose("Play")
        self.desk.mouse, self.desk.cursor = True, (self.a.panel.box[0] + 9, self.a.panel.box[1] + 9)
        self.tick()
        self.assertTrue(self.a.panel.open)

    def test_goes_beside_the_cat_if_there_is_no_room_above(self):
        a = self.a
        self.choose("Play")
        l, t, w, h = a.panel.box
        self.assertLessEqual(t + h, a._where()[1])
        for x in (LEFT + 200, RIGHT - 100):
            a.cat.x, a.cat.y = x, 200
            a.panel._place()
            l, t, _, _ = a.panel.box
            self.assertTrue(t == 0 and (l > x or l + w < x))

    def test_every_trick_has_a_picture(self):
        tricks = next(p for p in self.a._contents().tabs["Play"] if p.kind == "tricks").rows
        self.assertEqual([r.label for r in tricks], list(panel.PICTURES))


class Little(Base):
    """On a system that can do none of the optional things."""
    abilities = frozenset()

    def test_what_is_impossible_is_not_saved_as_switched_off(self):
        self.a._set("coat", "Black")
        self.assertEqual({"coat": "Black", "furniture": True}, {k: v for k, v in self.saved().items() if k in ("coat", "furniture", "climb", "prank", "icons")})
        with mock.patch.object(desktop, "CAN", desktop.EVERYTHING):  # a later version can
            self.assertTrue(app.load_settings()["climb"])

    def test_the_menu_leaves_out_what_is_impossible(self):
        self.choose("Settings")
        rows = self.rows()
        for label in ("Take an icon", "Open the stash", "Climb on windows", "Minimise windows", "Play with taskbar icons", "The PC is struggling",
                      "A long command ends", f"Start with {desktop.NAME}"):
            self.assertNotIn(label, rows)
        for label in ("Climb", "Play ball", "Keep a house, toys and bowls", "Claude Code is done", "A download is done"):
            self.assertIn(label, rows)

    def test_the_cat_lives_all_the_same(self):
        self.tick(3, poll=True)
        self.desktop["open_windows"].assert_not_called()
        house = self.a.props["house"].canvas
        self.drag((LEFT + 1500, FLOOR - 5), (LEFT + 1500, FLOOR - 5), widget=house)  # a click, which would open the stash
        self.assertFalse(self.a.shelf.open)


class Keeping(Base):
    def setUp(self):
        super().setUp()
        self.file = self.home / "a.txt"
        self.file.write_text("x")
        self.paths = [str(self.file)]

    def drop(self, *bundles):
        for b in bundles:
            self.a.dropped.put(b)
        self.tick(poll=True)

    def test_dropped_files_go_in_the_stash(self):
        self.a._show_shelf()
        self.drop(self.paths, ["/gone"])
        self.assertEqual(self.saved()["stash"], [self.paths, ["/gone"]])
        text = " ".join(self.labels(self.a.shelf.body))
        for word in ("a.txt", "gone  (missing)", "Everything"):
            self.assertIn(word, text)

    def labels(self, widget):
        return [w["text"] for w in self.every(widget) if isinstance(w, tk.Label)]

    def every(self, widget):
        return [w for c in widget.winfo_children() for w in (c, *self.every(c))]

    def row(self, text):
        return next(w for w in self.every(self.a.shelf.body) if isinstance(w, tk.Label) and w["text"] == text)

    def test_dragging_out(self):
        self.drop(self.paths, ["/gone"])
        self.a._show_shelf()
        with mock.patch.object(desktop, "drag_out", return_value=True) as out:
            for text in ("a.txt", "gone  (missing)"):
                part = self.row(text)
                part.event_generate("<Button-1>", rootx=0, rooty=0)
                part.event_generate("<B1-Motion>", rootx=3, rooty=0)  # not far enough
                out.assert_not_called() if text == "a.txt" else None
                part.event_generate("<B1-Motion>", rootx=30, rooty=0)
        out.assert_called_once_with(self.paths, self.a.hwnd)
        self.assertEqual(self.saved()["stash"], [["/gone"]])

    def test_explorer_takes_its_time_to_move_files(self):
        self.drop(self.paths)
        self.later.clear()
        with mock.patch.object(desktop, "drag_out", return_value=False):
            self.a._take(self.paths)
        checks = [do for _, do in self.later.values()]
        checks[0]()
        self.assertEqual(self.a.settings["stash"], [self.paths])  # still there, so it was not moved
        self.file.unlink()
        checks[1]()
        self.assertEqual(self.a.settings["stash"], [])

    def test_the_cross_lets_go_and_never_deletes(self):
        self.drop(self.paths)
        self.a._show_shelf()
        self.row("\u2715").event_generate("<Button-1>")
        self.assertEqual(self.a.settings["stash"], [])
        self.assertTrue(self.file.exists())

    def options(self, bundle):
        with mock.patch.object(tk.Menu, "tk_popup", autospec=True) as popup:
            self.a._options(bundle, 0, 0)
        return popup.call_args[0][0]

    def test_the_menu_of_a_file(self):
        self.drop(self.paths)
        bundle = self.a.settings["stash"][0]
        menu = self.options(bundle)
        start, copy, reveal = (self.desktop[name] for name in ("open_file", "copy_files", "reveal"))
        start.side_effect = None, OSError
        menu.invoke(self.line(menu, "Open"))
        self.assertEqual(self.a.mail, [])
        menu.invoke(self.line(menu, "Open"))
        menu.invoke(self.line(menu, "Copy, to paste anywhere"))
        menu.invoke(self.line(menu, "Show in folder"))
        start.assert_called_with(self.paths[0])
        self.assertIn("couldn't", self.a.mail[0].detail)
        copy.assert_called_once_with(self.paths, self.a.hwnd)
        reveal.assert_called_once_with(self.paths[0])
        menu.invoke(self.line(menu, "Let go"))
        self.assertEqual(self.a.settings["stash"], [])
        gone = self.options(["/gone"])
        self.assertEqual([gone.entrycget(i, "state") for i in range(3)], ["disabled"] * 3)

    def test_names(self):
        self.assertEqual(shelf.title(["/a/b.txt"]), "b.txt")
        self.assertEqual(shelf.title(["/a/", "x", "y"]), "a  + 2 more")
        self.assertEqual(shelf.name_of("/"), "/")
        self.assertLess(len(shelf.title(["n" * 99])), 40)


class Loops(Base):
    """The threads that look out for things, run here for a few rounds. Base has replaced them in the app."""

    def loop(self, name):
        for p in mock._patch._active_patches:
            if p.attribute == name:
                return p.temp_original.__get__(self.a)

    def test_messages_are_only_passed_on_if_wanted(self):
        a, done = self.a, inbox.Message("cmd", "")
        got, film = inbox.Message("claude", ""), inbox.Message("film", "")
        watcher, downloads = mock.Mock(), mock.Mock(where=None)
        watcher.poll.return_value, downloads.poll.return_value = [done], [film]
        got_called = inbox.Message("backup", "", called=True)
        with mock.patch.object(app, "Watcher", return_value=watcher), mock.patch.object(app, "Downloads", return_value=downloads), \
                mock.patch.object(inbox, "collect", return_value=[got_called]):
            a.settings.update(messages=False, downloads=False)
            watcher.wait.side_effect = Stop
            self.assertRaises(Stop, self.loop("_watch_commands"))
        self.assertIs(a.arriving.get(), got_called)  # the user's own scripts are always heard
        for messages, films, want in ((True, True, [done, got, film]), (False, True, [film]), (True, False, [done, got])):
            a.settings.update(messages=messages, downloads=films, folder="/elsewhere")
            watcher.wait.side_effect = Stop
            with mock.patch.object(app, "Watcher", return_value=watcher), mock.patch.object(app, "Downloads", return_value=downloads) as made, \
                    mock.patch.object(inbox, "collect", return_value=[got]):
                self.assertRaises(Stop, self.loop("_watch_commands"))
            made.assert_called_with(Path("/elsewhere"))
            self.assertEqual([a.arriving.get() for _ in range(a.arriving.qsize())], want)

    def test_complains_about_the_pc_if_wanted(self):
        a = self.a
        load = mock.Mock(hot=True, level=93)
        with mock.patch.object(app.pc, "Load", return_value=load), mock.patch.object(app.pc, "busiest", return_value="blender"), \
                mock.patch.object(desktop, "battery", side_effect=(12, 12, 80)), mock.patch.object(app.time, "sleep") as sleep:
            for mood, hot, low in ((True, True, True), (False, False, False), (True, True, False)):
                a.settings["mood"], sleep.side_effect = mood, (None, Stop)
                self.assertRaises(Stop, self.loop("_watch_pc"))
                self.assertEqual((bool(a.hot), bool(a.low)), (hot, low))
        self.assertEqual((a.hot.title, a.hot.detail), ("PC working hard: 93%", "mostly blender"))

    def test_looks_for_icons_unless_told_not_to(self):
        a = self.a
        with mock.patch.object(desktop, "Taskbar") as taskbar, mock.patch.object(app.time, "sleep", side_effect=Stop):
            taskbar.return_value.icons.return_value = [(1, 2, 3, 4)]
            for on, want in ((False, []), (True, [(1, 2, 3, 4)])):
                a.settings["icons"] = on
                self.assertRaises(Stop, self.loop("_watch_icons"))
                self.assertEqual(a.buttons, want)
            taskbar.side_effect = OSError
            self.loop("_watch_icons")()  # just gives up


class Main(unittest.TestCase):
    def test_only_one_cat_at_a_time(self):
        with mock.patch.object(app, "App") as made:
            for handle, runs in ((None, 0), (1, 1)):
                with mock.patch.object(desktop, "claim_single_instance", return_value=handle), mock.patch.object(desktop, "READY", True):
                    app.main()
                self.assertEqual(made.return_value.run.call_count, runs)

    def test_runs_another_kind_of_app(self):
        kind = mock.Mock()
        with mock.patch.object(app, "App") as made, mock.patch.object(desktop, "claim_single_instance", return_value=1), mock.patch.object(desktop, "READY", True):
            app.main(kind)
        kind.return_value.run.assert_called_once_with()
        made.assert_not_called()

    def test_says_so_on_a_system_it_can_not_live_on(self):
        with mock.patch.object(app, "App") as made, mock.patch.object(desktop, "READY", False):
            self.assertRaises(SystemExit, app.main)
        made.assert_not_called()


if __name__ == "__main__":
    unittest.main()
