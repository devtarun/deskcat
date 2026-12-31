"""What all of the cat's windows have in common, and the pictures in them.

They have no frame, stay in front, and wait far off the screen until needed. Systems differ in how a window
is made see-through, and in what can be drawn in one, so nothing else should create such windows itself.
"""

import tkinter as tk

from . import desktop
from .sprites import encode_png

AWAY = "+-9000+-9000"


def make(root, bg, key=None, typed=False, unseen=False):
    """A window that shows nothing where it has the colour `key`, takes the keyboard if `typed`, and only takes clicks if `unseen`."""
    window = tk.Toplevel(root, bg=bg, **(desktop.clear(root, key) if key else {}))
    window.overrideredirect(True)
    window.attributes("-topmost", True)
    window.geometry(AWAY)
    if unseen:
        desktop.unseen(window, key)
    elif key:
        desktop.see_through(window, key)
    if typed:
        desktop.typed(window)
    return window


def put(window, x, y, size=""):
    window.geometry(f"{size}+{x}+{y}")
    desktop.appear(window)
    window.update_idletasks()  # raising a window makes Tk drop a move still pending


def away(window):
    window.geometry(AWAY)
    desktop.vanish(window)
    window.update_idletasks()


# --- pictures ------------------------------------------------------------------------------

class Art:
    """A picture made of cells, {(x, y): '#rrggbb'}, ready for Tk: one photo, or a bitmap for each colour where photos can't be see-through."""

    def __init__(self, master, w, h, cells, scale):
        self.size = w * scale, h * scale
        if desktop.PHOTOS:
            self.images, self.spans = [tk.PhotoImage(master=master, data=encode_png(w, h, cells, scale), format="png")], ()
            return
        colours = {}
        for at, colour in cells.items():
            colours.setdefault(colour, set()).add(at)
        self.images = [tk.BitmapImage(master=master, data=(bits := bitmap(w, h, at, scale)), maskdata=bits, foreground=colour)
                       for colour, at in colours.items()]
        self.spans = spans(cells, scale)


def bitmap(w, h, cells, scale):
    """The cells in the X bitmap format, which Tk reads."""
    rows = [0] * h
    for x, y in cells:
        if 0 <= x < w and 0 <= y < h:
            rows[y] |= ((1 << scale) - 1) << (x * scale)
    data = b"".join(row.to_bytes((w * scale + 7) // 8, "little") * scale for row in rows)
    return (f"#define cat_width {w * scale}\n#define cat_height {h * scale}\n"
            f"static char cat_bits[] = {{ {','.join(map(str, data))} }};")


def spans(cells, scale):
    """The cells as rectangles, (left, top, width, height) in pixels, one for each stretch of a row."""
    out, open_ = [], None
    for y, x in sorted((y, x) for x, y in cells):
        if open_ and open_[:2] == [y, x - 1]:
            open_[1] = x
            open_[3] += 1
        else:
            out.append(open_ := [y, x, x, 1])
    return [(left * scale, y * scale, n * scale, scale) for y, _, left, n in out]


class Picture:
    """A place on a canvas for an Art. What is bound to its tag is bound to all of it."""

    def __init__(self, canvas, anchor="center"):
        self.canvas, self.anchor = canvas, anchor
        self.items, self.shown, self.at = [], None, (0, 0)
        self.tag = f"picture{id(self)}"

    def show(self, art):
        if art is self.shown:
            return
        images, before = art.images if art else [], self.shown.images if self.shown else []
        while len(self.items) < len(images):
            self.items.append(self.canvas.create_image(*self.at, anchor=self.anchor, state="hidden", tags=self.tag))
        for i, image in enumerate(images):
            self.canvas.itemconfigure(self.items[i], image=image, state="normal")
        for item in self.items[len(images):len(before)]:
            self.canvas.itemconfigure(item, state="hidden")
        self.shown = art

    def move(self, x, y):
        if (x, y) != self.at:
            self.at = x, y
            for item in self.items:
                self.canvas.coords(item, x, y)

    def lift(self):
        if self.items:
            self.canvas.tag_raise(self.tag)
