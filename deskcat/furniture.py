"""The windows that show the cat's belongings, one each."""

import math
import tkinter as tk
from functools import lru_cache

from . import desktop
from .brain import KNOB, LINE
from .props import art
from .sprites import encode_png


class Prop:
    """One belonging's window. `grab`, `drag` and `drop` are called as the user moves it."""

    def __init__(self, root, key, kind, grab, drag, drop):
        self.kind = kind
        self.window = tk.Toplevel(root, bg=key)
        self.window.overrideredirect(True)
        self.window.geometry("+-9000+-9000")
        self.window.attributes("-topmost", True)
        desktop.see_through(self.window, key)
        self.label = tk.Label(self.window, bg=key, bd=0, highlightthickness=0, cursor="hand2")
        self.label.pack()
        self.label.bind("<Button-1>", lambda _: grab())
        self.label.bind("<B1-Motion>", lambda _: drag())
        self.label.bind("<ButtonRelease-1>", lambda _: drop())
        self.image = lru_cache(maxsize=32)(lambda step, scale: tk.PhotoImage(
            master=root, data=encode_png(*[art(kind, step)[i] for i in (0, 1, 3)], scale), format="png"))
        self.shown = None

    def place(self, x, y, scale, step=0):
        w, _, ground, _ = art(self.kind, step)
        state = round(x - w * scale / 2), round(y - ground * scale), scale, step
        if state != self.shown:
            if not self.shown or state[2:] != self.shown[2:]:
                self.label.configure(image=self.image(step, scale))
            self.window.geometry(f"+{state[0]}+{state[1]}")
            self.window.update_idletasks()  # raising a window makes Tk drop a move still pending
            self.shown = state

    def put_away(self):
        if self.shown:
            self.shown = None
            self.window.geometry("+-9000+-9000")
            self.window.update_idletasks()


class Rope:
    """The window for the ball hanging from the tree. The rope is redrawn, pixel by pixel, as it swings."""

    ROPE = "#6b5a50"

    def __init__(self, root, key, grab, drop):
        self.window = tk.Toplevel(root, bg=key)
        self.window.overrideredirect(True)
        self.window.geometry("+-9000+-9000")
        self.window.attributes("-topmost", True)
        desktop.see_through(self.window, key)
        self.canvas = tk.Canvas(self.window, bg=key, highlightthickness=0)
        self.canvas.pack()
        self.knob = self.canvas.create_image(0, 0)
        self.canvas.tag_bind(self.knob, "<Button-1>", lambda _: grab())
        self.canvas.bind("<ButtonRelease-1>", lambda _: drop())
        self.cells = []
        self.scale = self.shown = self.at = None

    def place(self, dangle, s):
        half = LINE + KNOB + 2  # the furthest the ball can be, in cells
        if s != self.scale:
            self.scale, self.shown = s, None
            w, h, _, px = art("knob")
            self.image = tk.PhotoImage(master=self.window, data=encode_png(w, h, px, s), format="png")
            self.canvas.itemconfigure(self.knob, image=self.image)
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
                self.canvas.tag_raise(self.knob)
            for item, (x, y) in zip(self.cells, cells):
                self.canvas.coords(item, x * s, y * s, (x + 1) * s, (y + 1) * s)
            for item in self.cells[len(cells):]:
                self.canvas.coords(item, -9, -9, -9, -9)
            x, y = points[-1]
            self.canvas.coords(self.knob, round(x) * s, round(y) * s)
        at = round((x0 - half) * s), round(y0 * s)
        if at != self.at:
            self.at = at
            self.window.geometry(f"+{at[0]}+{at[1]}")
            self.window.update_idletasks()

    def put_away(self):
        if self.at:
            self.at = None
            self.window.geometry("+-9000+-9000")
            self.window.update_idletasks()
