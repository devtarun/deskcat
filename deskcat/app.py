"""The window the cat lives in: draws frames, feeds the brain, handles the mouse."""

import json
import math
import os
import queue
import sys
import threading
import time
import tkinter as tk
import traceback
from tkinter import filedialog
from collections import deque
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from . import __version__, ask, claude_hook, desktop, helpers, inbox, pc, questions, trees, windows
from .brain import ASLEEP, BALL, Ball, Bowl, Cat, Dangle, World, on_tree, tree_ledges
from .answers import Answers
from .askbox import AskBox
from .bubble import Bubble
from .command import TRICKS
from .downloads import Downloads, short
from .furniture import Prop, Rope
from .inbox import HOME
from .sprites import COATS, GROUND, H, HEAD, W, frame_cells, icon
from .panel import Contents, Panel, Part, Row
from .shelf import Shelf
from .toy import Toy
from .watch import Watcher
from .workshop import Workshop

KEY = "#010203"  # drawn as fully transparent, and clicks fall through it
MOST = 12  # things in the stash; files dropped together count as one
LOW = 20  # percent of battery left
GLASS = 2 * 3600  # seconds at the computer between drinks
CORNER = 48  # cells at each end of the taskbar kept free of furniture, for the bowls
NEAR = 60  # cells; a cursor closer than this may be about to pet the cat
SIZES = {"Small": 2, "Medium": 3, "Large": 4}


def default_settings():
    return {"coat": "Ginger", "size": "Medium", "climb": True, "prank": True, "icons": True, "furniture": True,
            "messages": True, "downloads": True, "mood": True, "thirst": True, "breaks": True,
            "answer": False,  # Claude's questions, in the bubble
            "allow": False, "allow_codex": False,  # and what they ask permission to run
            "name": "",  # the cat's, if it has been given one
            "helper": None,  # the AI that answers questions, as in helpers.py
            "server": None,  # address of one more, like 127.0.0.1:8080
            "folder": None,  # to watch for downloads, unless it is the usual one
            "stash": [], "reminders": [], "focus": None,  # [start, end]
            "glass": [3, 0],  # how full, and when that was
            "tree": None,  # how the user has built it, as in trees.py
            "spots": {"house": .8, "tree": .92}}  # how far along the taskbar


def load_settings():
    settings = default_settings()
    try:
        saved = json.loads((HOME / "config.json").read_text("utf-8"))
        settings.update({k: saved[k] for k, valid in (("coat", COATS), ("size", SIZES), ("climb", (True, False)),
                                                          ("prank", (True, False)),
                                                          ("icons", (True, False)), ("furniture", (True, False)),
                                                          ("messages", (True, False)), ("downloads", (True, False)), ("mood", (True, False)),
                                                          ("thirst", (True, False)), ("breaks", (True, False)), ("answer", (True, False)),
                                                          ("allow", (True, False)), ("allow_codex", (True, False))) if saved.get(k) in valid})
        settings["tree"] = trees.read(saved.get("tree"))
        settings["stash"] = [b for b in saved.get("stash", []) if isinstance(b, list) and b
                             and all(isinstance(p, str) for p in b)][:MOST]
        for field in ("folder", "helper", "server"):
            if isinstance(saved.get(field), str):
                settings[field] = saved[field]
        if isinstance(saved.get("name"), str):
            settings["name"] = saved["name"].strip()[:ask.NAME]
        settings["reminders"] = [[float(at), what] for at, what in saved.get("reminders", []) if isinstance(what, str)]
        if saved.get("focus"):
            start, end = map(float, saved["focus"])
            settings["focus"] = [start, end] if start < end else None
        level, at = saved.get("glass", settings["glass"])
        settings["glass"] = [min(3, max(0, float(level))), float(at)]
        for name in settings["spots"]:
            settings["spots"][name] = min(1, max(0, float(saved["spots"][name])))
    except (OSError, ValueError, AttributeError, TypeError, KeyError):
        pass  # missing or mangled settings are not worth losing the cat over
    settings.update({name: False for name in settings.keys() & (desktop.EVERYTHING - desktop.CAN)})  # nor are ones this system can't do
    return settings


def given(ability, *rows):
    """These lines of the menu, if this system can do what they are for."""
    return rows if ability in desktop.CAN else ()


class App(Answers):
    helpers = ()  # AIs on this PC, once _find_helpers has looked

    def __init__(self):
        self.dpi = desktop.become_dpi_aware()
        self.zoom = max(0, round((self.dpi - 1) * 2))  # bigger pixels on dense screens
        self.settings = load_settings()
        before = desktop.focused()
        self.root = root = tk.Tk()
        root.withdraw()  # it only runs the others, as not every system lets it be see-through
        root.report_callback_exception = self._crashed
        self.body = windows.make(root, KEY, KEY)
        self.body.title("deskcat")
        self.canvas = tk.Canvas(self.body, bg=KEY, highlightthickness=0, cursor="hand2")
        self.canvas.pack()
        self.sprite = windows.Picture(self.canvas, "nw")
        self.icons = []
        self.drawn = self.placed = self.held = None  # what is on screen already

        self.image = lru_cache(maxsize=400)(
            lambda frame, coat, scale, flip: windows.Art(root, *frame_cells(frame, coat, flip), scale))
        self.icon = lru_cache(maxsize=32)(
            lambda kind, scale: windows.Art(root, *icon(kind), scale))

        left, right, floor = self.ledge = desktop.perch()
        self.cat = Cat(left + (right - left) * .6, floor, self.scale)
        self._resize()

        # Lying down leaves the cursor over nothing, so an all but invisible window takes the
        # clicks still coming, or they would land in whatever is behind the cat.
        self.window = windows.make(root, KEY, KEY, unseen=True)
        self.catching = False
        self.toy = Toy(root, KEY)
        self.bubble = Bubble(root, KEY, self._open_message, self._dismiss, self._press_button, self._pick)
        self.askbox = AskBox(root, self._asked, self._ask_closed, lambda: self.settings["helper"] and helpers.name(self.settings["helper"]),
                             lambda: self.settings["name"])
        self.panel = Panel(root, KEY, self.dpi, self._contents, self._where, lambda: self.settings["helper"] and helpers.name(self.settings["helper"]),
                           self._asked, self._rename, self._panel_closed)
        self.workshop = Workshop(root, lambda tree: self._set("tree", None if tree == trees.ORIGINAL else tree), self._workshop_closed)
        self.stage = None, 0  # of the break after focusing, and since when
        self.mail, self.arriving = [], queue.SimpleQueue()
        self.letter = windows.Picture(self.canvas)
        self.ball = Ball(left + (right - left) * .7, floor)
        self.props = {name: Prop(root, KEY, name, lambda n=name: self._grab_prop(n), lambda n=name: self._drag_prop(n),
                                 lambda n=name: self._drop_prop(n)) for name in ("house", "tree", "food", "water", "ball")}
        self.dangle = Dangle()
        self.rope = Rope(root, KEY, self._grab_dangle, self._drop_dangle)
        self.bowls = {"food": Bowl(0), "water": Bowl(0, self.settings["glass"][0])}
        self.dropped = queue.SimpleQueue()
        self.shelf = Shelf(root, self._take, self._options, self._forget)
        for widget in (self.canvas, self.props["house"].canvas, self.props["tree"].canvas, self.shelf.window):
            desktop.accept_files(widget, self.dropped.put)
        self.hot = self.low = None  # complaints, from _watch_pc
        self.button_at = None  # where the mouse button went down, whoever's window that was on
        self.buttons = []  # taskbar app buttons, kept up to date by _watch_icons
        root.update()  # the windows appear here, and Windows hands a new window the focus
        self.hwnd = desktop.handle(self.body)
        desktop.make_overlay(self.hwnd)
        for hwnd in (self.hwnd, *self.toy.attach()):
            desktop.return_focus(hwnd, before)
        self.prop_hwnds = [desktop.handle(p.window) for p in (self.rope, *self.props.values(), self.bubble, self.shelf, self, self.askbox, self.panel)]
        for hwnd in self.prop_hwnds:
            desktop.make_overlay(hwnd)
            desktop.return_focus(hwnd, before)
        threading.Thread(target=self._watch_icons, daemon=True).start()
        threading.Thread(target=self._watch_commands, daemon=True).start()
        threading.Thread(target=self._watch_pc, daemon=True).start()
        threading.Thread(target=self._find_helpers, daemon=True).start()
        self.hidden = self.menu_open = False
        self.ledges = []
        self.idle = 0.0
        self.polled = 0.0
        self.last = time.perf_counter()

        self.pressed = None  # where the button went down
        self.dragging = False
        self.moving = None  # the prop being dragged
        self.trail = deque(maxlen=5)  # recent cursor positions, for throwing
        self.over = None
        for widget in (self.canvas, self.window):
            widget.bind("<Motion>", self._hover)
            widget.bind("<Button-1>", self._press)
            widget.bind("<B1-Motion>", self._drag)
            widget.bind("<ButtonRelease-1>", self._release)
            widget.bind("<Button-3>", self._menu)

    @property
    def scale(self):
        return SIZES[self.settings["size"]] + self.zoom

    def _resize(self):
        self.cat.scale = self.scale
        self.canvas.configure(width=W * self.scale, height=H * self.scale)

    def _crashed(self, *error):
        """There is no console under pythonw, so leave a note and go, not a frozen cat."""
        HOME.mkdir(parents=True, exist_ok=True)
        with open(HOME / "error.log", "a", encoding="utf-8") as log:
            log.write(f"\n{datetime.now():%Y-%m-%d %H:%M:%S}\n{''.join(traceback.format_exception(*error))}")
        traceback.print_exception(*error)
        self.root.destroy()

    # --- the loop -------------------------------------------------------------------

    def run(self):
        self._tick()
        self.root.mainloop()

    def _tick(self):
        now = time.perf_counter()
        dt, self.last = min(now - self.last, .1), now
        if now - self.polled > .25:
            self.polled = now
            self._poll()
        if (self.shelf.open and desktop.mouse_down() and not self.menu_open and self.moving != "house"
                and now - self.opened > .5 and not self.shelf.contains(*desktop.cursor())):
            self.shelf.hide()
        if self.panel.open and desktop.mouse_down() and not self.panel.contains(*desktop.cursor()):
            self.panel.hide()  # the cat's own windows don't take the focus, so a click on one doesn't close it
        if self.hidden:
            self.root.after(500, self._tick)
            return
        if self.dragging:
            self.trail.append((now, desktop.cursor()))
        ledges = self._live_ledges()
        world = World(*self.ledge, desktop.cursor(), self.idle, datetime.now().hour, ledges, tuple(self._icons()),
                      *self._arrange(dt, ledges),
                      self.hot, self.low, self._offered(), self._mail(),
                      focus=self.settings["focus"] is not None, dangle=self._dangling(),
                      asking=self.askbox.open or self.panel.open, pondering=self.note, design=self._tree(), stiff=self._stiff(time.time()))
        self._draw(self.cat.update(dt, world))
        if self.settings["furniture"]:  # after the cat has moved, as it may be carrying the ball
            self.props["ball"].place(self.ball.x, self.ball.y, self.scale, round(self.ball.turn / math.tau * 8) % 8)
            if self._dangling():
                self.rope.place(self.dangle, self.scale)
            else:
                self.rope.put_away()
        self._draw_toy()
        self._draw_message()
        if self.cat.wants is not None:
            self._prank(self.cat.wants)
        self.root.after(self._pause(world.cursor), self._tick)

    def _pause(self, cursor):
        """Milliseconds until the next tick: longer when nobody would see the difference."""
        cat, s = self.cat, self.scale
        if not self.dangle.still and self._dangling():
            return 33
        if cat.doing in ASLEEP and cat._pose in ("den", "sleep"):
            return 100
        near = abs(cursor[0] - cat.x) < NEAR * s and abs(cursor[1] - cat.y) < NEAR * s
        ball = self.ball.vx or self.ball.vy or self.ball.held
        # With a button down the user may be dragging the cat, a toy or the window it is on.
        if cat._pose not in ("sit", "loaf") or cat.particles or near or ball or desktop.mouse_down():
            return 33
        return 80

    def _poll(self):
        self.ledge = desktop.perch()
        self.idle = desktop.idle_seconds()
        while not self.arriving.empty():
            self._arrived(self.arriving.get())
        self._hear_questions()
        while not self.dropped.empty():
            self._receive(self.dropped.get())
        self._sip()
        self._keep_time(time.time())
        self._hear()
        if self.settings["climb"]:
            left, right, floor = self.ledge
            s = self.scale  # leave headroom for the cat above, and a worthwhile climb below
            self.ledges = desktop.ledges(desktop.open_windows({self.hwnd, self.toy.patch, self.toy.copy, *self.prop_hwnds}), (left, 38 * s, right, floor - 30 * s), 52 * s,
                                        floor - 8 * s)
            if self.settings["prank"]:
                self.ledges = [l._replace(button=desktop.minimize_button(l.window, self.dpi)) if l.window > 0 else l for l in self.ledges]
        else:
            self.ledges = []
        hide = desktop.fullscreen_app() and not self.dragging
        if hide != self.hidden:
            self.hidden = hide
            self.askbox.hide()
            self.panel.hide()
            desktop.set_visible(self.hwnd, not hide)
            self.toy.put_back()
            for hwnd in self.prop_hwnds:
                desktop.set_visible(hwnd, not hide)
        if not hide and not self.menu_open:  # or the cat would sit on its own menu
            self._raise()

    def _raise(self):
        rope, house, tree, *front = self.prop_hwnds
        order = house, tree, rope, self.toy.patch, self.hwnd, *front, self.toy.copy  # back to front
        if desktop.covered(order):  # looking is far cheaper than raising them all
            for hwnd in order:
                desktop.raise_above_taskbar(hwnd)

    def _spot(self, name):
        """Where a piece of furniture stands, in pixels."""
        start, length = self._room(name)
        return start + length * self.settings["spots"][name]

    def _room(self, name):
        """The first place its middle can be, and how far it can go from there."""
        left, right, _ = self.ledge
        pad = max(CORNER, self._tree().half + 26 if name == "tree" else 0) * self.scale
        return left + pad, max(1, right - left - 2 * pad)

    def _tree(self):
        return self.settings["tree"] or trees.ORIGINAL

    def _dangling(self):
        """The ball on the tree, if there is one."""
        return self.dangle if self.settings["furniture"] and trees.hook(self._tree()) else None

    def _build_tree(self):
        self.before = desktop.focused()
        self.workshop.show(self._tree(), self.settings["coat"], *self.ledge)

    def _workshop_closed(self):
        desktop.return_focus(self.hwnd, self.before)

    def _arrange(self, dt, ledges):
        """Put the props in place. Returns what the cat should know: house, tree, ball and bowls."""
        if not self.settings["furniture"]:
            for prop in self.props.values():
                prop.put_away()
            self.rope.put_away()
            return (None,) * 5
        left, right, floor = self.ledge
        house, tree = self._spot("house"), self._spot("tree")
        bowls = ("food", left + 11 * self.scale), ("water", right - 11 * self.scale)
        self.ball.tree = design = self._tree()
        self.ball.update(dt, left, right, floor, self.scale, ledges, (("house", house), ("tree", tree), *bowls))
        self.props["house"].place(house, floor, self.scale, 2 * self._bar() + bool(self.settings["stash"]))
        self.props["tree"].place(tree, floor, self.scale, design)
        if self.dangle.held:
            self.dangle.held = desktop.cursor()
            self.trail.append((time.perf_counter(), self.dangle.held))
        if self._dangling():
            self.dangle.update(dt, tree, floor, self.scale, design)
            self.dangle.meet(self.ball, dt)
        if self.bowls["water"].yours and self.idle < 300:
            self.bowls["water"].level = max(0, self.bowls["water"].level - 3 * dt / GLASS)
        for name, x in bowls:
            bowl = self.bowls[name]
            bowl.x = x
            self.props[name].place(x, floor, self.scale, math.ceil(bowl.level))
        return house, tree, self.ball, *self.bowls.values()

    def _grab_prop(self, name):
        self.moving, self.grabbed_at = name, desktop.cursor()
        if name in self.bowls:
            self.bowls[name].level = 3
            if name == "water":
                self.settings["glass"] = [3, time.time()]
                self._save()
            if self.cat.thought:
                self.cat.hush()
            self.cat.served(name)
            return
        self.trail.clear()
        x, y = desktop.cursor()
        self.offset = x - (self.ball.x if name == "ball" else self._spot(name))
        if name == "ball":
            self.ball.held, self.ball.carried, self.ball.thrown = True, False, False

    def _drag_prop(self, name):
        if name in self.bowls:
            return
        x, y = desktop.cursor()
        self.trail.append((time.perf_counter(), (x, y)))
        if name == "ball":
            self.ball.x, self.ball.y = x, min(y + BALL * self.scale, self.ledge[2])
        else:
            start, length = self._room(name)
            self.settings["spots"][name] = min(1, max(0, (x - self.offset - start) / length))

    def _drop_prop(self, name):
        self.moving = None
        if name == "ball":
            self.ball.held = False
            limit = 300 * self.scale
            self.ball.vx, self.ball.vy = (min(limit, max(-limit, v)) for v in self._throw())
            self.ball.thrown = math.hypot(self.ball.vx, self.ball.vy) > 50 * self.scale
        elif name not in self.bowls:
            self._save()
            x, y = desktop.cursor()
            if name == "house" and "files" in desktop.CAN and math.dist((x, y), self.grabbed_at) < 6:
                self._toggle_shelf()

    def _grab_dangle(self):
        self.moving = "dangle"
        self.trail.clear()
        self.dangle.held = desktop.cursor()

    def _drop_dangle(self):
        self.moving = None
        if self.dangle.held:
            self.dangle.held = None
            self.dangle.hit(*(min(260, max(-260, v / self.scale)) for v in self._throw()))
            self.cat.tease()

    def _feed(self, name):
        """From the menu. There is no use sending the cat to an empty bowl, unless it stands for the user's own glass."""
        bowl = self.bowls[name]
        if bowl.level < 1 and not bowl.yours:
            bowl.level = 3
        self.cat.dine(name)

    def _throw(self):
        """The cursor's velocity over the last few moments of a drag."""
        if len(self.trail) < 2 or time.perf_counter() - self.trail[-1][0] > .15:
            return 0.0, 0.0
        (t0, a), (t1, b) = self.trail[0], self.trail[-1]
        return tuple((b[i] - a[i]) / max(t1 - t0, 1e-3) for i in (0, 1))

    def _sip(self):
        """The water bowl keeps pace with the user's own glass."""
        bowl, (_, at) = self.bowls["water"], self.settings["glass"]
        bowl.yours = self.settings["thirst"]
        now = time.time()
        if now - at > 4 * 3600:  # a new day, or at least a proper break
            bowl.level = 3
        elif now - at < 300:
            return
        self.settings["glass"] = [bowl.level, now]
        self._save()

    def _offered(self):
        """Whether something is being dragged towards the cat from elsewhere."""
        if not desktop.mouse_down() or self.pressed or self.moving:
            self.button_at = None
            return False
        x, y = desktop.cursor()
        self.button_at = self.button_at or (x, y)
        s, cat = self.scale, self.cat
        return (math.dist((x, y), self.button_at) > 60 and abs(x - cat.x) < 45 * s
                and -70 * s < y - cat.y < 10 * s)

    def _watch_pc(self):
        load, blamed = pc.Load(), 0.0
        while True:
            time.sleep(2)
            load.update(2)
            mood = self.settings["mood"]
            if not (mood and load.hot):
                self.hot, blamed = None, 0.0
            elif time.time() - blamed > 60:
                blamed = time.time()
                culprit = pc.busiest()
                self.hot = inbox.Message(f"PC working hard: {load.level:.0f}%", f"mostly {culprit}", False, "!")
            left = desktop.battery()
            self.low = inbox.Message(f"Battery at {left}%", "feed me (plug in)", False, "!") \
                if mood and left is not None and left <= LOW else None

    def _watch_commands(self):
        watcher, downloads = Watcher(), Downloads(self._folder())
        looked = 0.0
        while True:
            look = time.perf_counter() - looked > 1.4
            if look:
                looked = time.perf_counter()
            finished = watcher.poll(look)  # even when switched off, to forget what ends meanwhile
            for message in finished + inbox.collect():
                if self.settings["messages"] or message.called or message.trick or message.claims:
                    self.arriving.put(message)
            if downloads.where != self._folder():  # just changed
                downloads = Downloads(self._folder())
            for message in downloads.poll():
                if self.settings["downloads"]:
                    self.arriving.put(message)
            watcher.wait(.5)

    def _folder(self):
        return Path(self.settings["folder"] or desktop.downloads_folder())

    def _choose_folder(self):
        before = desktop.focused()
        self.menu_open = True  # so that the cat isn't raised over the dialog
        try:
            chosen = filedialog.askdirectory(parent=self.root, initialdir=self._folder(), mustexist=True,
                                             title="Which folder do your downloads go to?")
        finally:
            self.menu_open = False
        desktop.return_focus(self.hwnd, before)
        if chosen:
            self._set("folder", None if Path(chosen) == desktop.downloads_folder() else str(Path(chosen)))

    def _arrived(self, message):
        if message.trick:
            row = next((r for r in self._contents().rows() if r.label == TRICKS.get(message.trick)), None)
            if row and row.enabled and not self.settings["focus"]:
                row.do()
            return
        if message.claims:
            theirs = next((m for m in reversed(self.mail) if m.called and not m.origin and m.title == message.claims), None)
            if theirs:
                theirs.origin = message.origin
                self._only_latest(message.origin)
            return
        if message.called:  # a script that keeps saying the same thing only has its latest word shown
            self.mail = [m for m in self.mail if not (m.called and m.title == message.title)]
        self.mail.append(message)
        self._only_latest(message.origin)

    def _hear_questions(self):
        """Have the questions agents wait with in front of the other mail, but only while the user is away from where they were asked."""
        if open := questions.waiting(HOME):
            front, wanted = desktop.focused(), [m for m in open if self.settings["messages"] and self.settings.get(m.switch)]
            for m in open:
                if m.code and m not in wanted:
                    questions.answer(m.question)  # switched off meanwhile, and Codex only asks elsewhere once this is given up
            open = [m for m in wanted if m.elsewhere or not (m.window and m.window == front)]
        have = {m.question: m for m in self.mail if m.question}
        if not open and not have:
            return
        settled = {m.origin for m in open}  # their session's "needs your permission" was about the same thing
        self.mail = [*(have.get(m.question, m) for m in open), *(m for m in self.mail if not m.question and not (m.asks and m.origin in settled))]

    def _pick(self, message, label):
        questions.answer(message.question, label)
        self.mail = [m for m in self.mail if m is not message]

    def _dismiss(self):
        message = None if self.cat.thought else self._mail()
        super()._dismiss()
        if message and message.question:
            questions.answer(message.question)

    def _only_latest(self, origin):
        """What an agent's session or a shell said before is old news once it says something else.

        A failure stays until it is dismissed, or there is newer word under the same title.
        """
        if origin:
            *old, last = [m for m in self.mail if m.origin == origin and not m.question]
            newer = {last.title}
            for m in reversed(old):
                if not m.failed or m.title in newer:
                    self.mail.remove(m)
                newer.add(m.title)
            if last.asks:  # the agent is waiting, so this can't queue behind what failed earlier
                self.mail.remove(last)
                self.mail.insert(next((i for i, m in enumerate(self.mail) if m.origin == origin), len(self.mail)), last)

    def _draw_message(self):
        cat, s = self.cat, self.scale
        hx, hy = HEAD[cat._pose]
        held = cat.holding and (cat.holding, (hx + 6 if cat.facing > 0 else W - hx - 6) * s, (hy + 7) * s, s)
        if held != self.held:
            self.held = held
            if held:
                self.letter.move(*held[1:3])
            self.letter.show(self.icon(cat.holding, s) if held else None)
            self.letter.lift()
        message = cat.thought or (self._mail() if cat.speaking else None)
        if message and not self.panel.open:  # it would cover the bubble
            left, right, _ = self.ledge
            self.bubble.show(message, cat.x + (hx - W / 2) * cat.facing * s, cat.y + (hy - 13 - GROUND) * s,
                             left, right, s)
        else:
            self.bubble.hide()

    def _open_message(self):
        """The bubble was clicked: bring up what the message is about, if that is still there."""
        if self._sticky():
            return
        message = None if self.cat.thought else self._mail()
        self._dismiss()
        if message and message.window:
            desktop.bring_up(message.window)
        elif message and message.file and os.path.exists(message.file):
            desktop.reveal(message.file)

    # --- things the cat is asked to do: an `_ask_<name>` for each skill in ask.py -------------

    def _open_ask(self, begun=""):
        self.pending = None
        cat, (left, right, _) = self.cat, self.ledge
        self.before = desktop.focused()
        self.askbox.show(cat.x, cat.y - 36 * self.scale, left, right)
        desktop.focus(desktop.handle(self.askbox.window))
        self.askbox.focus(begun)

    def _ask_closed(self):
        desktop.return_focus(desktop.handle(self.askbox.window), self.before)

    def _watch_icons(self):
        try:
            taskbar = desktop.Taskbar()
        except OSError:
            return  # no accessibility service, no toys
        while True:
            if self.settings["icons"] and not self.hidden:
                self.buttons = taskbar.icons(desktop.taskbar())
            time.sleep(1 if self.cat.toy else 5)

    def _icons(self):
        """{centre: button} for the icons in reach, which is none if the taskbar is hidden or elsewhere."""
        if not self.settings["icons"]:
            return {}
        return {((l + r) / 2, (t + b) / 2): (l, t, r, b) for l, t, r, b in self.buttons
                if abs(t - self.ledge[2]) < 12}

    def _draw_toy(self):
        toy = self.cat.toy
        if toy is None:
            self.toy.put_back()
            return
        if self.toy.home != toy.home:
            self.toy.put_back()
            button = self._icons().get(toy.home)  # may have just moved
            if not button or not self.toy.take(toy.home, button):
                self.cat.refuse_toy()
                return
        shown = self.toy.shown
        self.toy.move(toy.x, toy.y)
        if self.toy.shown and not shown:
            self._raise()

    def _prank(self, window):
        """Minimise a window for the cat, but never one the user is busy in: typing would go elsewhere."""
        if window == desktop.focused() and desktop.idle_seconds() < 1.5:
            return
        desktop.minimize(window)
        self.cat.wants = None

    def _live_ledges(self):
        """Ledges are only listed on each poll, but those in use have to track a window drag."""
        tree = tree_ledges(self._spot("tree"), self.ledge[2], self.scale, self._tree()) if self.settings["furniture"] else ()
        now = {p: desktop.frame(abs(p)) for p in {self.cat.perch, self.ball.perch} - {None} if not on_tree(p)}
        return (*tree, *(self._moved(l, now[l.window]) if now.get(l.window) else l for l in self.ledges))

    @staticmethod
    def _moved(l, now):
        dx = now[0] - l.origin
        return l._replace(left=l.left + dx, right=l.right + dx, y=now[1] if l.window > 0 else now[3],
                          bottom=now[3], origin=now[0], button=l.button and l.button + dx)

    def _draw(self, frame):
        cat, s = self.cat, self.scale
        image = self.image(frame, self.settings["coat"], s, cat.facing < 0)
        effects = [(p.kind, p.x, p.y, p.age < p.life * .75) for p in cat.particles]
        if (image, s, effects) != self.drawn:  # Tk redraws whatever is set, even to what it was
            self.drawn = image, s, effects
            self._paint(image, s)
        at = round(cat.x - W * s / 2), round(cat.y - GROUND * s)
        if at != self.placed:
            self.placed = at
            self.body.geometry(f"+{at[0]}+{at[1]}")
        if cat.flopping() != self.catching:
            self.catching = not self.catching
            if self.catching:
                windows.put(self.window, round(cat.x - 16 * s), round(cat.y - 36 * s), f"{32 * s}x{36 * s}")
            else:
                windows.away(self.window)

    def _paint(self, image, s):
        cat = self.cat
        if image is not self.sprite.shown:
            self.sprite.show(image)
            desktop.solid(self.body, image.spans)
        while len(self.icons) < len(cat.particles):
            self.icons.append(windows.Picture(self.canvas))
        for i, effect in enumerate(self.icons):
            if i < len(cat.particles):
                p = cat.particles[i]
                # Colour-key windows have no alpha, so effects shrink away instead of fading.
                size = s if p.age < p.life * .75 else max(1, s - 1)
                effect.move(p.x * s, p.y * s)
                effect.show(self.icon(p.kind, size))
            else:
                effect.show(None)

    pending = None  # a double click, unless there turn out to be more
    clicks = 0, 0.0  # in quick succession, and when the last one was

    # --- the mouse --------------------------------------------------------------------

    def _hover(self, _):
        now, at = time.perf_counter(), desktop.cursor()
        if self.over and now - self.over[0] < .3:
            moved = abs(at[0] - self.over[1][0]) + abs(at[1] - self.over[1][1])
            self.cat.rub(min(moved / self.scale, 12))
        self.over = now, at

    def _press(self, _):
        self.pressed, self.dragging = desktop.cursor(), False

    def _drag(self, _):
        x, y = desktop.cursor()
        if self.pressed and not self.dragging and abs(x - self.pressed[0]) + abs(y - self.pressed[1]) > 8:
            self.dragging = True
            self.trail.clear()
            self.cat.grab()

    def _release(self, _):
        if self.dragging:
            self.cat.drop(*self._throw())
        elif self.pressed:
            if (self.cat.speaking or self.cat.thought) and not self._sticky():
                self._dismiss()
            else:
                self.cat.click()
                self._count_clicks()
        self.pressed, self.dragging = None, False

    def _count_clicks(self):
        """Two clicks open the box, but five are for a belly rub, so wait to see if there are more."""
        now = time.perf_counter()
        count = self.clicks[0] + 1 if now - self.clicks[1] < .4 else 1
        self.clicks = count, now
        if self.pending:
            self.root.after_cancel(self.pending)
            self.pending = None
        if count == 2:
            self.pending = self.root.after(400, self._open_ask)

    # --- the menu ----------------------------------------------------------------------

    def _menu(self, _=None):
        if self.panel.open:
            self.panel.hide()
            return
        threading.Thread(target=self._find_helpers, daemon=True).start()  # for the next time
        self.askbox.hide()
        self.before = desktop.focused()
        self.panel.show()
        desktop.focus(desktop.handle(self.panel.window))
        self.panel.focus()

    def _where(self):
        left, right, _ = self.ledge
        return self.cat.x, round(self.cat.y - 36 * self.scale), round(self.cat.y), left, right

    def _panel_closed(self):
        desktop.return_focus(desktop.handle(self.panel.window), self.before)

    def _rename(self, name):
        self._set("name", name)

    def _contents(self):
        """What the menu has in it. The landing page pictures it from this too."""
        have = self.settings
        soon = lambda do: lambda: self.root.after(50, do)  # once the focus is back where it was
        pick = lambda field, choices: [Row(c, lambda c=c: self._set(field, c), ticked=have[field] == c) for c in choices]
        toggle = lambda label, field, enabled=True: Row(label, lambda: self._set(field, not have[field]), enabled, have[field])
        says = "Ready when you are"
        if have["focus"]:
            left = max(1, math.ceil((have["focus"][1] - time.time()) / 60))
            says = f"Shh. {left} min left"
            focus = Part(f"Focusing, {left} min left", "keys", [Row("End focus", self._ask_end_focus)])
        else:
            focus = Part("Focus for", "keys", [Row(f"{m} min", lambda m=m: self._ask_focus(m)) for m in (25, 50, 90)])
        kept = len(have["stash"])
        stash = f"Open {have['name'] + chr(39) + 's' if have['name'] else 'the'} stash" + (f" ({kept})" if kept else "")
        now = datetime.now()
        reminders = [Row(f"{ask.say(datetime.fromtimestamp(r[0]), now)}: {r[1]}", lambda r=r: self._forget_reminder(r),
                         button="Cancel it", stays=True) for r in have["reminders"]]
        starts, sight = desktop.autostart_enabled(), desktop.sight()
        sees = sight in (None, "on")
        agents = [(name, agent, claude_hook.installed(agent=agent)) for name, agent in (("Claude Code", claude_hook.CLAUDE), ("Codex", claude_hook.CODEX))]
        here = [Row(label, lambda switch=switch, agent=agent: self._answer_here(switch, agent), have["messages"], have[switch])
                for label, switch, (_, agent, is_on) in (("Claude's questions", "answer", agents[0]), ("Claude's permissions", "allow", agents[0]),
                                                         ("Codex's permissions", "allow_codex", agents[1])) if is_on]
        folder = short(self._folder().name or str(self._folder()), 24)
        tabs = {
            "Play": [
                focus,
                Part("Play together", "tricks", [
                    Row("Come here", self.cat.call),
                    Row("Nap time", self.cat.nap),
                    Row("Eat", lambda: self._feed("food"), have["furniture"]),
                    Row("Drink", lambda: self._feed("water"), have["furniture"]),
                    Row("Climb", self.cat.climb, have["climb"] and sees or have["furniture"]),
                    *given("icons", Row("Take an icon", self.cat.play, have["icons"])),
                    Row("Scratch", self.cat.scratch, have["furniture"]),
                    Row("Play ball", self.cat.fetch, have["furniture"])]),
                *given("files", Part("", "keys", [Row(stash, self._show_shelf)]))],
            "Looks": [
                Part(f"Coat: {have['coat']}", "coats", pick("coat", COATS)),
                Part("Size", "keys", pick("size", SIZES)),
                Part("Name", "naming", []),
                Part("Cat tree", "tree", [Row("Build a cat tree", soon(self._build_tree), have["furniture"])])],
            "Tells you": [
                Part("Tell me when", "switches", [
                    toggle("It is time to drink water", "thirst", have["furniture"]),
                    toggle("It is time to stretch", "breaks"),
                    *given("mood", toggle("The PC is struggling", "mood")),
                    toggle("A download is done", "downloads"),
                    *given("commands", toggle("A long command ends", "messages")),
                    *(Row(f"{name} is done", lambda agent=agent, on=not is_on: self._connect_agent(agent, on), have["messages"], is_on)
                      for name, agent, is_on in agents)]),
                *([Part("Let me answer in the bubble", "switches", here)] if here else []),
                Part("", "lines", [Row(f"Downloads folder: {folder}", soon(self._choose_folder), have["downloads"], button="Change")]),
                *([Part("Reminders", "lines", reminders, 3)] if reminders else [])],
            "Settings": [
                Part("On my desktop, the cat may", "switches", [
                    *([Row("See windows (sign out once)" if sight == "waiting" else "See windows", lambda: self._see(sight == "off"), ticked=sight != "off")] if sight not in (None, "no") else []),
                    *(given("climb", toggle("Climb on windows", "climb")) if sees else ()),
                    *(given("prank", toggle("Minimise windows", "prank", have["climb"])) if sees else ()),
                    *given("icons", toggle("Play with taskbar icons", "icons")),
                    toggle("Keep a house, toys and bowls", "furniture")]),
                Part("Answers come from", "choices", self._answer_rows(), 4),
                Part("", "about", [Row(f"deskcat {__version__}", lambda: None, False)])]}
        foot = [*given("autostart", Row(f"Start with {desktop.NAME}", lambda: desktop.set_autostart(not starts), ticked=starts)),
                Row("Goodbye", self.root.destroy)]
        return Contents(have["name"], says, have["coat"], self._tree(), tabs, foot)

    def _answer_rows(self):
        chosen = self.settings["helper"]
        found = [*self.helpers, *([chosen] if chosen and chosen not in self.helpers else [])]
        rows = []
        for h in found:
            label, _, note = helpers.label(h).partition(" (")
            rows.append(Row(label, lambda h=h: self._set("helper", h), ticked=h == chosen, note=note.rstrip(")")))
        return [Row("Off", lambda: self._set("helper", None), ticked=not chosen),
                *(rows or [Row("No AI found on this PC", lambda: None, False)])]

    def _find_helpers(self):
        self.helpers = helpers.find(self.settings["server"])

    def _copy(self, text):
        self.root.clipboard_clear()
        self.root.clipboard_append(text)

    def _popup(self, menu, x, y):
        # Windows only closes a popup on an outside click if its owner has focus, so
        # borrow the focus and hand it back unless the user has moved on by then.
        before = desktop.focused()
        desktop.focus(self.hwnd)
        self.menu_open = True
        try:
            menu.tk_popup(x, y)
        finally:
            self.menu_open = False
            desktop.return_focus(self.hwnd, before)

    # --- the stash: the cat remembers where files are, and never moves them itself ----------

    def _toggle_shelf(self):
        if self.shelf.open:
            self.shelf.hide()
        else:
            self._show_shelf()

    def _show_shelf(self):
        left, right, floor = self.ledge
        x = self._spot("house") if self.settings["furniture"] else self.cat.x
        self.shelf.show(self.settings["stash"], x, floor - 54 * self.scale, left, right, 8, self.settings["name"])
        self.opened = time.perf_counter()

    def _stash(self, bundles):
        self._set("stash", bundles)
        if self.shelf.open:
            self._show_shelf()

    def _receive(self, paths):
        stash = [b for b in self.settings["stash"] if b != paths]
        if len(stash) >= MOST:
            self.mail.append(inbox.Message("My house is full!", "Take something out first", False, ""))
        elif paths:
            self._stash([*stash, paths])
            self.cat.keep()

    def _take(self, paths):
        """Drag files off the shelf. The cat lets go of whatever finds a new place."""
        if desktop.drag_out(paths, self.hwnd):
            self._taken(paths)
        else:  # Explorer moves files in its own time, and reports that as nothing having happened
            for wait in (500, 3000, 15000):
                self.root.after(wait, lambda: self._taken([p for p in paths if not os.path.exists(p)]))
        self.last = time.perf_counter()

    def _taken(self, paths):
        left = [[p for p in b if p not in paths] for b in self.settings["stash"]]
        if (left := [b for b in left if b]) != self.settings["stash"]:
            self._stash(left)

    def _options(self, bundle, x, y):
        menu, there = tk.Menu(self.root, tearoff=False), [p for p in bundle if os.path.exists(p)]
        state = "normal" if there else "disabled"
        menu.add_command(label="Open", command=lambda: self._open(there[0]), state="normal" if len(there) == 1 else "disabled")
        menu.add_command(label="Show in folder", state=state,
                         command=lambda: desktop.reveal(there[0]))
        menu.add_command(label="Copy, to paste anywhere", command=lambda: desktop.copy_files(there, self.hwnd), state=state)
        menu.add_separator()
        menu.add_command(label="Let go", command=lambda: self._forget(bundle))
        self._popup(menu, x, y)

    def _forget(self, bundle):
        self._stash([b for b in self.settings["stash"] if b is not bundle])

    def _open(self, path):
        try:
            desktop.open_file(path)
        except OSError:
            self.mail.append(inbox.Message(os.path.basename(path), "couldn't be opened", False))

    def _connect_agent(self, agent, on):
        try:
            claude_hook.set_installed(on, agent=agent)
            if on and agent is claude_hook.CODEX:
                self.mail.append(inbox.Message("One more step in Codex", "Type /hooks there and trust deskcat", mark=""))
        except (OSError, ValueError, AttributeError, TypeError):
            self.mail.append(inbox.Message(agent.name, "couldn't update its settings", False))

    def _see(self, on):
        """Let the cat see other programs' windows, on systems that keep them from it."""
        try:
            desktop.set_sight(on)
        except OSError:
            self.mail.append(inbox.Message("Seeing windows", "couldn't change that", False))
            return
        if on:
            self.settings["prank"] = True  # which is what this is for
            self._set("climb", True)
            if desktop.sight() == "waiting":
                self.mail.append(inbox.Message("One more step", "Sign out and in again for it to work", mark=""))

    def _answer_here(self, switch, agent):
        self._set(switch, not self.settings[switch])
        if self.settings[switch]:
            self._connect_agent(agent, True)  # it may have been connected before there was a hook for this

    def _set(self, field, value):
        self.settings[field] = value
        self._save()
        self._resize()

    def _save(self):
        HOME.mkdir(parents=True, exist_ok=True)
        # What this system can't do is off, but nobody chose that: a later version may be able to.
        chosen = {name: value for name, value in self.settings.items() if name not in desktop.EVERYTHING - desktop.CAN}
        (HOME / "config.json").write_text(json.dumps(chosen, indent=2), "utf-8")


def main(kind=None):
    """`kind` is an App with more in it, for whoever builds on this one."""
    if not desktop.READY:
        sys.exit("deskcat only runs on Windows and Linux so far.")
    instance = desktop.claim_single_instance()
    if instance:
        (kind or App)().run()
