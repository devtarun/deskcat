"""The taskbar icon the cat plays with. The real icon is never touched.

A copy of its pixels goes in one small window, which follows the cat's paws. A patch of
taskbar background in another hides the original meanwhile. Clicks pass through both, so
the real button keeps working, and hiding the two windows puts everything back.
"""

import tkinter as tk

from . import desktop
from .sprites import encode_png

AWAY = "+-9000+-9000"


def split(rows):
    """Separate a picture of an icon into (background, icon), both {(x, y): '#rrggbb'}.

    The background of each row is blended from its two ends, which are clear of the icon.
    Returns None if there is no distinct icon in it.
    """
    w, background, icon = len(rows[0]), {}, {}
    for y, row in enumerate(rows):
        for x, pixel in enumerate(row):
            u = x / (w - 1)
            behind = [round(a + (b - a) * u) for a, b in zip(row[0], row[-1])]
            background[x, y] = "#%02x%02x%02x" % tuple(behind)
            if sum(abs(a - b) for a, b in zip(pixel, behind)) > 60:
                icon[x, y] = "#%02x%02x%02x" % tuple(pixel)
    return (background, icon) if .05 < len(icon) / len(background) < .92 else None


class Toy:
    def __init__(self, root, key):
        self.windows, self.labels = [], []
        for _ in range(2):  # patch, copy
            top = tk.Toplevel(root, bg=key)
            top.overrideredirect(True)
            top.geometry(AWAY)
            top.attributes("-topmost", True)
            desktop.see_through(top, key)
            label = tk.Label(top, bg=key, bd=0, highlightthickness=0)
            label.pack()
            self.windows.append(top)
            self.labels.append(label)
        self.home = None
        self.shown = False

    def attach(self):
        """Once the windows exist. Returns their handles."""
        self.patch, self.copy = handles = [desktop.handle(w) for w in self.windows]
        for hwnd in handles:
            desktop.make_overlay(hwnd, click_through=True)
        return handles

    def take(self, home, button):
        """Copy the icon in the middle of this taskbar button. False if that isn't possible."""
        l, t, r, b = button
        self.size = w, h = round((r - l) * .8), round((b - t) * .66)  # leaves out the "running" mark
        self.corner = l + (r - l - w) // 2, t + (b - t - h) // 2
        parts = split(desktop.screen_pixels(*self.corner, w, h))
        if not parts:
            return False
        self.images = [tk.PhotoImage(master=self.windows[0], data=encode_png(w, h, p, 1), format="png")
                       for p in parts]
        for label, image in zip(self.labels, self.images):
            label.configure(image=image)
        self.home = home
        return True

    def move(self, x, y):
        """Show the copy displaced from home as far as (x, y) is."""
        dx, dy = round(x - self.home[0]), round(y - self.home[1])
        if not (dx or dy) and not self.shown:
            return
        left, top = self.corner
        self.windows[1].geometry(f"+{left + dx}+{top + dy}")
        if not self.shown:
            self.windows[0].geometry(f"+{left}+{top}")
            self.windows[0].update_idletasks()  # raising a window makes Tk drop a move still pending
            self.shown = True

    def put_back(self):
        self.home = None
        if self.shown:
            self.shown = False
            for window in self.windows:
                window.geometry(AWAY)
