"""The window for building a cat tree. What can be done to one is in trees.py; this only turns the mouse into it."""

import tkinter as tk
from tkinter import ttk

from . import desktop, trees
from .bubble import BAD, BG, EDGE
from .props import PALETTES, tree as drawing
from .sprites import GROUND, H, Frame, encode_png, frame_png
from .trees import HALF, HIGH, ORIGINAL, POST, THICK

WIDE, TALL = 2 * HALF + 12, HIGH + 40  # cells shown, with room for a cat on top
WALL, BAR = "#dcebf2", "#2a3146"
HELP = "Drag a part to move it, or a white handle to change its size"


class Workshop:
    """Calls save(tree) when the user is happy with it, and closed() when the window goes away."""

    def __init__(self, root, save, closed):
        self.root, self.save, self.closed = root, save, closed
        self.window = self.draft = None

    def show(self, tree, coat, left, right, floor):
        """Carries on with a tree that was never saved, if there is one."""
        if self.window:
            self._appear()
            return
        self.saved = tree
        self.tree, resumed = self.draft or tree, bool(self.draft)
        self.undone, self.chosen, self.hold = [], None, None
        s = self.s = max(2, min(5, int(floor * .7 / TALL)))
        self.window = w = tk.Toplevel(self.root, bg=BG)
        w.withdraw()
        w.title("Build a cat tree")
        w.resizable(False, False)
        w.protocol("WM_DELETE_WINDOW", self.close)
        c = self.canvas = tk.Canvas(w, bg=WALL, highlightthickness=0)
        c.pack()
        self.cat = tk.PhotoImage(master=w, data=frame_png(Frame("sit"), coat, s, False), format="png")
        self.sitter = c.create_image(0, 0, image=self.cat, anchor="n")
        self.picture = c.create_image(0, 0, anchor="n")
        self.hint = tk.Label(w, bg=BG, fg=EDGE, font=desktop.font(10), anchor="w")
        self.hint.pack(fill="x", padx=12, pady=(8, 0))
        row = tk.Frame(w, bg=BG)
        row.pack(fill="x", padx=10, pady=10)
        self.buttons = {}
        for name, do, side in (("Add pole", self._add_pole, "left"), ("Add platform", self._add_flat, "left"), ("Remove", self._remove, "left"),
                               ("Undo", self._undo, "left"), ("Original tree", lambda: self._change(ORIGINAL), "left"),
                               ("Use this tree", self._save, "right")):
            self.buttons[name] = ttk.Button(row, text=name, command=do, takefocus=True)
            self.buttons[name].pack(side=side, padx=3)
        row.update_idletasks()
        self.wide = max(WIDE, -(-row.winfo_reqwidth() // s) + 5)
        c.configure(width=self.wide * s, height=(TALL + 4) * s)
        c.create_rectangle(0, TALL * s, self.wide * s, (TALL + 4) * s, fill=BAR, width=0)
        c.bind("<Button-1>", self._press)
        c.bind("<B1-Motion>", self._drag)
        c.bind("<ButtonRelease-1>", self._release)
        c.bind("<Motion>", self._hover)
        w.bind("<Delete>", lambda _: self._remove())
        w.bind("<Control-z>", lambda _: self._undo())
        w.bind("<Escape>", lambda _: self.close())
        for key, dx, dy in (("Left", -1, 0), ("Right", 1, 0), ("Up", 0, 1), ("Down", 0, -1)):
            w.bind(f"<{key}>", lambda _, dx=dx, dy=dy: self._nudge(dx, dy))
        self._draw("This is where you left off" if resumed else HELP)
        w.update_idletasks()
        x = (left + right - w.winfo_reqwidth()) // 2
        w.geometry(f"+{x}+{max(0, (floor - w.winfo_reqheight() - 40) // 2)}")
        self._appear()

    def _appear(self):
        self.window.deiconify()
        self.window.lift()
        self.window.focus_force()

    def close(self):
        if self.window:
            self.draft = self.tree if self.tree != self.saved else None
            self.window.destroy()
            self.window = None
            self.closed()

    def _save(self):
        if self._ready():
            self.saved = self.tree  # so that nothing is left to carry on with
            self.close()
            self.save(trees.middle(self.tree))

    # --- drawing it ---------------------------------------------------------------------

    def _ready(self):
        return bool(self.tree.poles) and not trees.faults(self.tree)

    def _at(self, x, height):
        """A place on the tree, in the canvas's pixels."""
        return (self.wide / 2 + x) * self.s, (TALL - height) * self.s

    def _box(self, part):
        """left, bottom, right and top of a part, in cells."""
        kind, i = part
        if kind == "pole":
            p = self.tree.poles[i]
            return p.x - POST, p.bottom, p.x + POST, p.top
        f = self.tree.flats[i]
        return f.left, f.under, f.right, f.top

    def _handles(self, part):
        """{which: (x, height)} for the places to pull a part by to change its size."""
        l, b, r, t = self._box(part)
        return {"top": ((l + r) / 2, t)} if part[0] == "pole" else {"left": (l, t - THICK / 2), "right": (r, t - THICK / 2)}

    def _draw(self, hint=None):
        c, s, wrong = self.canvas, self.s, trees.faults(self.tree)
        w, h, ground, px = drawing(self.tree)
        self.image = tk.PhotoImage(master=self.window, data=encode_png(w, h, {at: PALETTES["tree"][k] for at, k in px.items()}, s), format="png")
        c.itemconfigure(self.picture, image=self.image)
        c.coords(self.picture, self.wide * s / 2, (TALL - ground) * s)
        flats = self.tree.flats
        seat = flats[self.chosen[1]] if self.chosen and self.chosen[0] == "flat" else max(flats, key=lambda f: f.top, default=None)
        x, y = self._at((seat.left + seat.right) / 2 if seat else -HALF / 2, seat.top if seat else 0)
        c.coords(self.sitter, x, y - GROUND * s)  # to show how big a cat is
        c.delete("mark")
        for part in wrong:
            l, b, r, t = self._box(part)
            c.create_rectangle(*self._at(l - 1, t + 1), *self._at(r + 1, b), fill=BAD, stipple="gray50", outline=BAD, width=2, tags="mark")
        if self.chosen:
            l, b, r, t = self._box(self.chosen)
            c.create_rectangle(*self._at(l - 1, t + 1), *self._at(r + 1, b), outline=EDGE, dash=(4, 3), width=2, tags="mark")
            for x, y in map(lambda at: self._at(*at), self._handles(self.chosen).values()):
                c.create_rectangle(x - 6, y - 6, x + 6, y + 6, fill="white", outline=EDGE, width=2, tags="mark")
        problem = next(iter(wrong.values()), None) if self.tree.poles else "A tree needs at least one pole"
        self.hint.configure(text=problem or hint or HELP, fg=BAD if problem else EDGE)
        for name, on in (("Remove", self.chosen), ("Undo", self.undone), ("Original tree", self.tree != ORIGINAL), ("Use this tree", self._ready())):
            self.buttons[name].state(["!disabled" if on else "disabled"])

    # --- changing it --------------------------------------------------------------------

    def _change(self, tree, chosen=None, hint=None):
        if tree != self.tree:
            self.undone.append(self.tree)
        self.tree, self.chosen = tree, chosen
        self._draw(hint)

    def _add_pole(self):
        self._add(trees.add_pole(self.tree), "pole")

    def _add_flat(self):
        self._add(trees.add_flat(self.tree), "flat")

    def _add(self, tree, kind):
        if tree:
            self._change(tree, (kind, len(getattr(tree, kind + "s")) - 1))
        else:
            self._draw(f"There is no room for another {'pole' if kind == 'pole' else 'platform'}")

    def _remove(self):
        if self.chosen:
            self._change(trees.remove(self.tree, *self.chosen))

    def _undo(self):
        if self.undone and not self.hold:
            self.tree, self.chosen = self.undone.pop(), None
            self._draw()

    def _nudge(self, dx, dy):
        if self.chosen and not self.hold:
            self._change(self._pulled(self.tree, *self.chosen, "all", dx, dy), self.chosen)

    @staticmethod
    def _pulled(tree, kind, i, by, dx, dy):
        """The tree with one part dragged this far by its handle, or as a whole."""
        if by == "top":
            return trees.stretch_pole(tree, i, dy)
        if by in ("left", "right"):
            return trees.stretch_flat(tree, i, -1 if by == "left" else 1, dx)
        return (trees.move_pole if kind == "pole" else trees.move_flat)(tree, i, dx, dy)

    def _under(self, event):
        """(part, handle) under the mouse, or None. The chosen part's handles come first, then platforms."""
        x, height = event.x / self.s - self.wide / 2, TALL - event.y / self.s
        near = 9 / self.s
        if self.chosen:
            for by, (a, b) in self._handles(self.chosen).items():
                if abs(x - a) <= near and abs(height - b) <= near:
                    return self.chosen, by
        for kind, parts in (("flat", self.tree.flats), ("pole", self.tree.poles)):
            for i in reversed(range(len(parts))):
                l, b, r, t = self._box((kind, i))
                if l - 1 <= x <= r + 1 and b - 1 <= height <= t + 1:
                    return (kind, i), "all"
        return None

    def _hover(self, event):
        found = self._under(event)
        self.canvas.configure(cursor={"top": "sb_v_double_arrow", "left": "sb_h_double_arrow", "right": "sb_h_double_arrow",
                                      "all": "fleur"}[found[1]] if found else "")

    def _press(self, event):
        found = self._under(event)
        self.chosen = found and found[0]
        self.hold = found and (*found, event.x, event.y, self.tree)
        self._draw()

    def _drag(self, event):
        if self.hold:
            part, by, x, y, was = self.hold  # always from where it was, so that going back undoes it
            tree = self._pulled(was, *part, by, round((event.x - x) / self.s), round((y - event.y) / self.s))
            if tree != self.tree:
                self.tree = tree
                self._draw()

    def _release(self, _):
        if self.hold and self.hold[-1] != self.tree:
            self.undone.append(self.hold[-1])
        self.hold = None
        self._draw()
