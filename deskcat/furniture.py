"""The windows that show the cat's belongings, one each."""

import math
import tkinter as tk
from functools import lru_cache

from . import desktop, windows
from .brain import KNOB, LINE
from .props import art


class Prop:
    """One belonging's window. `grab`, `drag` and `drop` are called as the user moves it."""

    def __init__(self, root, key, kind, grab, drag, drop):
        self.kind = kind
        self.window = windows.make(root, key, key)
        self.canvas = tk.Canvas(self.window, bg=key, bd=0, highlightthickness=0, cursor="hand2")
        self.canvas.pack()
        self.canvas.bind("<Button-1>", lambda _: grab())
        self.canvas.bind("<B1-Motion>", lambda _: drag())
        self.canvas.bind("<ButtonRelease-1>", lambda _: drop())
        self.picture = windows.Picture(self.canvas, "nw")
        self.image = lru_cache(maxsize=32)(lambda step, scale: windows.Art(root, *[art(kind, step)[i] for i in (0, 1, 3)], scale))
        self.shown = None

    def place(self, x, y, scale, step=0):
        w, _, ground, _ = art(self.kind, step)
        state = round(x - w * scale / 2), round(y - ground * scale), scale, step
        if state != self.shown:
            if not self.shown or state[2:] != self.shown[2:]:
                image = self.image(step, scale)
                self.canvas.configure(width=image.size[0], height=image.size[1])
                self.picture.show(image)
                desktop.solid(self.window, image.spans)
            windows.put(self.window, *state[:2])
            self.shown = state

    def put_away(self):
        if self.shown:
            self.shown = None
            windows.away(self.window)


class Rope:
    """The window for the ball hanging from the tree. The rope is redrawn, pixel by pixel, as it swings."""

    ROPE = "#6b5a50"

    def __init__(self, root, key, grab, drop):
        self.window = windows.make(root, key, key)
        self.canvas = tk.Canvas(self.window, bg=key, highlightthickness=0)
        self.canvas.pack()
        self.knob = windows.Picture(self.canvas)
        self.canvas.tag_bind(self.knob.tag, "<Button-1>", lambda _: grab())
        self.canvas.bind("<ButtonRelease-1>", lambda _: drop())
        self.cells = []
        self.scale = self.shown = self.at = None

    def place(self, dangle, s):
        half = LINE + KNOB + 2  # the furthest the ball can be, in cells
        if s != self.scale:
            self.scale, self.shown = s, None
            w, h, _, px = art("knob")
            self.knob.show(windows.Art(self.window, w, h, px, s))
            self.canvas.configure(width=2 * half * s, height=half * s)
        x0, y0 = dangle.points[0][:2]
        points = [(p[0] - x0 + half, p[1] - y0) for p in dangle.points]
        state = [(round(x * 4), round(y * 4)) for x, y in points]
        if state != self.shown:
            self.shown = state
            cells = sorted({(math.floor(a[0] + (b[0] - a[0]) * i / 8), math.floor(a[1] + (b[1] - a[1]) * i / 8))
                            for a, b in zip(points, points[1:]) for i in range(9)})
            while len(self.cells) < len(cells):
                self.cells.append(self.canvas.create_rectangle(0, 0, 0, 0, fill=self.ROPE, width=0))
                self.knob.lift()
            for item, (x, y) in zip(self.cells, cells):
                self.canvas.coords(item, x * s, y * s, (x + 1) * s, (y + 1) * s)
            for item in self.cells[len(cells):]:
                self.canvas.coords(item, -9, -9, -9, -9)
            x, y = points[-1]
            self.knob.move(round(x) * s, round(y) * s)
            w, h = self.knob.shown.size
            desktop.solid(self.window, self.knob.shown.spans, round(x) * s - w // 2, round(y) * s - h // 2)
        at = round((x0 - half) * s), round(y0 * s)
        if at != self.at:
            self.at = at
            windows.put(self.window, *at)

    def put_away(self):
        if self.at:
            self.at = None
            windows.away(self.window)
