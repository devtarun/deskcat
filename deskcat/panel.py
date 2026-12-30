"""The menu: a panel with a tail that points at the cat. What is in it comes from App._contents; this only shows it."""

import tkinter as tk
from functools import lru_cache
from tkinter import font as tkfont
from typing import Callable, NamedTuple

from . import ask, desktop
from .bubble import BG, EDGE, GOOD
from .props import art
from .sprites import GROUND, Frame, colour, encode_png, render

TEXT, SOFT, OFF, LINE = "#2a1d1a", "#75594d", "#a08c80", "#f0dfc6"
PICKED, LIGHT, HOVER, SKY, RED = "#f4a14c", "#ffe2b8", "#ffd08f", "#8fd3ff", "#c8402f"
FOCUS = "#2f6fb0"  # around whatever the keyboard would use
TAIL = 3  # steps below the panel
WIDE = 376  # of the contents, before zooming
HINT = "Ask me something, or: call mum at 5"


class Row(NamedTuple):
    """One thing in the menu that can be chosen."""
    label: str
    do: Callable
    enabled: bool = True
    ticked: bool | None = None  # None if it isn't something to switch or pick
    note: str = ""  # said more quietly, beside it
    button: str = ""  # what its button says, if the label is only what it is about
    stays: bool = False  # whether the menu does, although this is nothing to switch or pick


class Part(NamedTuple):
    """A group of rows under a title. `kind` is the method of Panel that draws them."""
    title: str
    kind: str
    rows: list
    most: int = 99  # to show at once


class Contents(NamedTuple):
    name: str
    says: str
    coat: str
    tree: tuple
    tabs: dict  # {name: parts}
    foot: list  # a switch or none, and the way out

    def rows(self):
        return [r for parts in self.tabs.values() for p in parts for r in p.rows] + self.foot


# --- the pictures, in cells ----------------------------------------------------------------

def _cat(coat, *frame):
    return {at: colour(coat, key) for at, key in render(Frame(*frame)).items()}


def _with(cells, kind, step, x, floor):
    _, _, ground, prop = art(kind, step)
    return {**cells, **{(a + x, b + floor - ground): c for (a, b), c in prop.items()}}


def _icon(cells, x, y):
    """A taskbar icon of no app in particular."""
    for a in range(11):
        for b in range(11):
            rim = (a in (0, 10)) + (b in (0, 10))
            cross = (a == 5 and 3 <= b <= 7) or (b == 5 and 3 <= a <= 7)
            if rim < 2:
                cells[x + a, y + b] = "#2a4668" if rim else "#ffffff" if cross else "#6fa8dc"
    return cells


def _crop(cells, high=99, left=-99, right=199):
    """(width, height, cells) of what is within reach of the top."""
    top = min(y for _, y in cells)
    kept = {(x, y): c for (x, y), c in cells.items() if y < top + high and left <= x <= right}
    first = min(x for x, _ in kept)
    return max(x for x, _ in kept) - first + 1, max(y for _, y in kept) - top + 1, {(x - first, y - top): c for (x, y), c in kept.items()}


PICTURES = {  # by the label of what they stand for
    "Come here": lambda coat: _crop(_cat(coat, "walk", 0, "happy")),
    "Nap time": lambda coat: _crop(_cat(coat, "sleep", 0, "closed")),
    "Eat": lambda coat: _crop(art("food", 3)[3]),
    "Drink": lambda coat: _crop(art("water", 3)[3]),
    "Climb": lambda coat: _crop(_cat(coat, "climb"), 31),
    "Take an icon": lambda coat: _crop(_icon(_cat(coat, "hold", 0, "wide"), 45, 21), 31),
    "Scratch": lambda coat: _crop(_cat(coat, "scratch"), 31, left=22),
    "Play ball": lambda coat: _crop(_with(_cat(coat, "beg", 0, "wide"), "ball", 0, 40, GROUND - 12), 31),
}


def face(coat):
    return _crop(_cat(coat, "sit"), 24, 14, 49)


def _tree(design):
    w, _, _, cells = art("tree", design)
    return _crop(cells, 36, w // 2 - 30, w // 2 + 30)


# --- the window ----------------------------------------------------------------------------

class Panel:
    """Calls read() for its Contents, where() for the cat's place, submit(ask), rename(name), and closed() whenever it goes away.

    where() is (x, top of the head, feet, left, right), the last two being how far the panel may reach."""

    def __init__(self, root, key, zoom, read, where, helper, submit, rename, closed):
        self.read, self.where, self.helper, self.submit, self.rename, self.closed = read, where, helper, submit, rename, closed
        self.zoom, self.s = zoom, max(1, int(2 * zoom))  # and the size of a cell
        self.window = w = tk.Toplevel(root, bg=key)
        w.overrideredirect(True)
        w.geometry("+-9000+-9000")
        w.attributes("-topmost", True)
        desktop.see_through(w, key)
        self.canvas = tk.Canvas(w, bg=key, highlightthickness=0)
        self.canvas.pack()
        w.bind("<Escape>", lambda _: self.hide())
        w.bind("<FocusOut>", lambda _: w.after_idle(self._left))
        self.image = lru_cache(maxsize=200)(lambda draw, *a: self._photo(draw(*a)))
        self.text, self.name = tk.StringVar(root), tk.StringVar(root)
        self.text.trace_add("write", lambda *_: self._listen())
        self.open, self.body, self.tab = False, None, "Play"
        self.keys = {}  # label: the widget that the mouse and the keyboard act on
        self.pages = {}  # title: which rows are shown, of a part with too many

    def _px(self, n):
        return round(n * self.zoom)

    def _font(self, size=14, bold=False):
        return "Segoe UI Semibold" if bold else "Segoe UI", -self._px(size)

    def _photo(self, picture):
        w, h, cells = picture
        return tk.PhotoImage(master=self.window, data=encode_png(w, h, cells, self.s), format="png")

    # --- coming and going

    def show(self):
        """Above the cat, or beside it if there is no room."""
        self.pages.clear()
        if self.body:
            self.refresh()
        else:
            self.has = self.read()
            self._build()
        self.name.set(self.has.name)
        self.open = True
        self._place()

    def _place(self):
        x, head, feet, left, right = self.where()
        b = 2 * self.s
        w, h = self.body.winfo_reqwidth() + 2 * b, self.body.winfo_reqheight() + 2 * b
        l, t = round(max(left, min(right - w, x - w / 2))), head - h - TAIL * b
        above = t >= 0
        if not above:
            beside = 32 * self.s
            l, t = round(x + beside if x + beside + w <= right else max(left, x - beside - w)), max(0, feet - h)
        self.box = l, t, w, h
        self._frame(w, h, b, max(8 * b, min(w - 8 * b, x - l)) if above else None)
        self.window.geometry(f"{w}x{h + TAIL * b}+{l}+{t}")
        self.window.update_idletasks()

    def _frame(self, w, h, b, tail):
        """Square-cornered steps, to match the cat's pixels, as around its speech bubble."""
        c = self.canvas
        c.delete("back")
        c.configure(width=w, height=h + TAIL * b)
        block = lambda l, t, r, b, fill: c.create_rectangle(l, t, r, b, fill=fill, width=0, tags="back")
        block(b, 0, w - b, h, EDGE)
        block(0, b, w, h - b, EDGE)
        block(b, b, w - b, h - b, BG)
        if tail is not None:
            for i in range(TAIL + 1):
                half, y = (TAIL + 1 - i) * b, h + (i - 1) * b
                block(tail - half, y, tail + half, y + b, EDGE)
                block(tail - half + b, y, tail + half - b, y + b, BG)

    def contains(self, x, y):
        l, t, w, h = self.box
        return l <= x < l + w and t <= y < t + h

    def focus(self):
        self.entry.focus_force()

    def _left(self):
        if self.open and self.window.focus_get() is None:  # another app is in use now
            self.hide()

    def hide(self):
        if self.open:
            self.open = False
            self.window.geometry("+-9000+-9000")
            self.window.update_idletasks()
            self.closed()

    # --- putting it together

    def _build(self):
        """Once: later only the tab in use is drawn again, as laying out all of them takes a while."""
        p, b = self._px, 2 * self.s
        self.keys, self.cards, self.high = {}, None, 0
        self.body = body = tk.Frame(self.canvas, bg=BG)
        self.canvas.create_window(b, b, anchor="nw", window=body)
        self._head(body).pack(fill="x", padx=(p(12), p(8)), pady=(p(8), 0))
        self._ask(body).pack(fill="x", padx=p(12), pady=p(8))
        self.strip = tk.Frame(body, bg=BG, width=p(WIDE))
        self.strip.pack(fill="x", padx=p(12))
        tk.Frame(body, bg=EDGE, height=b).pack(fill="x")
        self.stack = tk.Frame(body, bg=BG)
        self.stack.pack(fill="x", padx=p(12), pady=(p(8), 0))
        self.stack.columnconfigure(0, minsize=p(WIDE))
        self.foot = tk.Frame(body, bg=BG)
        self.foot.pack(fill="x", padx=p(12), pady=p(8))
        if self.tab not in self.has.tabs:
            self.tab = next(iter(self.has.tabs))
        for name in (*(n for n in self.has.tabs if n != self.tab), self.tab):  # all of them once, for the tallest
            self._open(name)

    def _open(self, name):
        """Draw a tab, and only then take away the one before, so that nothing flashes."""
        self.tab, old, had = name, self.cards, self._holding()
        self.keys = {}
        for child in (*self.strip.winfo_children(), *self.foot.winfo_children()):
            child.destroy()
        for i, tab in enumerate(self.has.tabs):
            on = tab == name
            key = tk.Label(self.strip, text=tab, font=self._font(bold=True), pady=self._px(4), bg=EDGE if on else BG, fg=BG if on else TEXT)
            key.grid(row=0, column=i, sticky="nsew")
            self.strip.columnconfigure(i, weight=1, uniform="tab")
            self._acts([key], tab, lambda tab=tab: self._open(tab), EDGE if on else BG)
        self.cards = cards = tk.Frame(self.stack, bg=BG)
        for i, part in enumerate(self.has.tabs[name]):
            if part.title:
                self._label(cards, part.title, 13, True, SOFT).pack(anchor="w", pady=(self._px(8) if i else 0, self._px(4)))
            getattr(self, "_" + part.kind)(cards, part, self._shown(part))
        cards.grid(row=0, column=0, sticky="new")
        *starts, bye = self.has.foot
        for row in starts:
            self._switch(self.foot, row, before=True).pack(side="left")
        self._button(self.foot, bye, bye.label, small=True).pack(side="right")
        self.body.update_idletasks()
        if old:
            old.destroy()
        if cards.winfo_reqheight() > self.high:
            self.high = cards.winfo_reqheight()
            self.stack.rowconfigure(0, minsize=self.high)
            if self.open:  # it was asked to show more than when it was measured
                self.window.update_idletasks()
                self._place()
        if had in self.keys:
            self.keys[had].focus_set()

    def refresh(self):
        """After something was changed: the same tab, as things are now."""
        self.has = self.read()
        self._listen()
        self.face.configure(image=self.image(face, self.has.coat))
        self._open(self.tab)
        if self.open:  # the cat may have another size now
            self._place()

    def _holding(self):
        """The label of what the keyboard is on."""
        at = str(self.window.focus_get() or "") if self.open else ""
        return next((label for label, w in self.keys.items() if str(w) == at), None)

    def _shown(self, part):
        """The rows of a part that fit, starting with the page that holds the one in use."""
        rows, most = part.rows, part.most
        if len(rows) <= most:
            return rows
        used = next((i for i, r in enumerate(rows) if r.ticked), 0) // most
        page = self.pages.setdefault(part.title, used) % -(-len(rows) // most)
        return rows[page * most:(page + 1) * most]

    def _more(self, parent, part):
        """The way to the rows that don't fit."""
        if len(part.rows) > part.most:
            def turn():
                self.pages[part.title] += 1
                self._open(self.tab)
            label = f"Show others ({len(part.rows) - len(self._shown(part))})"
            key = tk.Label(parent, text=label, font=self._font(13, True), bg=BG, fg=SOFT, pady=self._px(2))
            key.pack(anchor="w")
            self._acts([key], label, turn, BG)

    # --- the top of it

    def _head(self, parent):
        head, p = tk.Frame(parent, bg=BG), self._px
        self.face = tk.Label(head, image=self.image(face, self.has.coat), bg=BG, bd=0)
        self.face.pack(side="left")
        cross = tk.Canvas(head, width=p(28), height=p(28), bg=BG, highlightthickness=p(2), highlightbackground=BG, highlightcolor=FOCUS,
                          cursor="hand2", takefocus=True)
        d = max(2, p(3))
        for i in range(5):
            for x in {i, 4 - i}:
                at = p(9) + x * d, p(9) + i * d
                cross.create_rectangle(*at, at[0] + d, at[1] + d, fill=SOFT, width=0, tags="x")
        cross.bind("<Enter>", lambda _: cross.itemconfigure("x", fill=RED))
        cross.bind("<Leave>", lambda _: cross.itemconfigure("x", fill=SOFT))
        for event in ("<ButtonRelease-1>", "<space>", "<Return>"):
            cross.bind(event, lambda _: self.hide())
        cross.pack(side="right", anchor="n")
        words = tk.Frame(head, bg=BG)
        words.pack(side="left", fill="both", expand=True, padx=p(10))
        self.title = tk.Label(words, bg=BG, fg=TEXT, font=self._font(17, True), bd=0, pady=0, anchor="w")
        self.says = tk.Label(words, bg=BG, font=self._font(13), bd=0, pady=0, anchor="w", justify="left", wraplength=p(280))
        self.says.pack(side="bottom", fill="both", expand=True)
        return head

    def _ask(self, parent):
        self.entry = self._entry(parent, self.text, self._enter)
        self.blank = tk.Label(self.entry, text=HINT, font=self._font(), bg="white", fg=SOFT, bd=0, padx=0, cursor="xterm")
        self.blank.bind("<Button-1>", lambda _: self.entry.focus_set())
        self._listen()
        return self.entry

    def _entry(self, parent, text, enter):
        entry = tk.Entry(parent, textvariable=text, font=self._font(), bg="white", fg=TEXT, insertbackground=TEXT, relief="flat",
                         bd=self._px(5), width=1, highlightthickness=self._px(2), highlightbackground=EDGE, highlightcolor=FOCUS)
        entry.bind("<Return>", lambda _: enter())
        return entry

    def _listen(self):
        """What the cat says to what has been typed, or how it is doing if that is nothing."""
        typed, request = self.text.get().strip(), ask.understand(self.text.get(), helper=self.helper())
        if self.body:
            if typed:  # a reply can be long, and matters more than the name
                self.blank.place_forget()
                self.title.pack_forget()
            else:
                self.blank.place(x=0, rely=.5, anchor="w")
                self.title.configure(text=self.has.name or "Your cat")
                self.title.pack(side="top", fill="x", before=self.says)
            self.says.configure(text=request.reply if typed else self.has.says, fg=GOOD if typed and request.does else SOFT)
        return request

    def _enter(self):
        request = self._listen()
        if request.does:
            self.text.set("")
            self.hide()
            self.submit(request)

    # --- what can be chosen

    def _act(self, row):
        if row.ticked is None and not row.stays:
            self.hide()
        row.do()
        if self.open:
            self.refresh()

    def _acts(self, widgets, label, do, colour=None, enabled=True):
        """Make the first widget do something, by mouse or keyboard. The rest are parts of it that the mouse may land on."""
        self.keys[label] = key = widgets[0]
        key.configure(takefocus=enabled)
        if not enabled:
            return

        def release(e):
            if 0 <= e.x_root - key.winfo_rootx() < key.winfo_width() and 0 <= e.y_root - key.winfo_rooty() < key.winfo_height():
                do()
        for w in widgets:
            w.configure(cursor="hand2")
            w.bind("<ButtonRelease-1>", release)
        for event in ("<space>", "<Return>"):
            key.bind(event, lambda _: do())
        if str(key["highlightthickness"]) == "0":
            key.configure(highlightthickness=self._px(2), highlightbackground=colour or key["bg"])
        key.configure(highlightcolor=FOCUS)

    def _label(self, parent, text, size=14, bold=False, fg=TEXT, width=WIDE):
        """Words on one line, cut short if there isn't room."""
        face = self._font(size, bold)
        wide = tkfont.Font(self.window, font=face).measure
        if wide(text) > self._px(width):
            while text and wide(text + "…") > self._px(width):
                text = text[:-1]
            text = text.rstrip() + "…"
        return tk.Label(parent, text=text, font=face, bg=parent["bg"], fg=fg, bd=0, padx=0, pady=0)

    def _button(self, parent, row, text, small=False):
        bg = PICKED if row.ticked else "white" if row.ticked is False else LIGHT
        key = tk.Label(parent, text=text, font=self._font(13 if small else 14, True), bg=bg, fg=TEXT if row.enabled else OFF, bd=0,
                       padx=self._px(10), pady=self._px(2 if small else 4), highlightthickness=self._px(2), highlightbackground=EDGE)
        self._acts([key], row.label, lambda: self._act(row), enabled=row.enabled)
        if row.enabled:
            key.bind("<Enter>", lambda _: key.configure(bg=HOVER))
            key.bind("<Leave>", lambda _: key.configure(bg=bg))
        return key

    def _switch(self, parent, row, before=False):
        """Its name, and a switch after or before it."""
        p, on = self._px, row.ticked and row.enabled
        line = tk.Frame(parent, bg=BG, highlightthickness=p(2), highlightbackground=BG)
        knob = tk.Canvas(line, width=p(40), height=p(20), bg=EDGE, highlightthickness=0)
        knob.create_rectangle(p(2), p(2), p(38), p(18), fill=PICKED if on else "white", width=0)
        x = p(24) if on else p(4)
        knob.create_rectangle(x, p(4), x + p(12), p(16), fill=EDGE if on else OFF, width=0)
        name = self._label(line, row.label, fg=TEXT if row.enabled else OFF, width=310)
        knob.pack(side="left" if before else "right", pady=p(2), padx=(0, p(8)) if before else 0)
        name.pack(side="left")
        self._acts([line, knob, name], row.label, lambda: self._act(row), BG, row.enabled)
        return line

    # --- the kinds of parts

    def _keys(self, parent, part, rows):
        """Buttons of one size, side by side."""
        line = tk.Frame(parent, bg=BG)
        line.pack(fill="x", pady=(0 if part.title else self._px(8), 0))
        for i, row in enumerate(rows):
            line.columnconfigure(i, weight=1, uniform="key")
            self._button(line, row, row.label).grid(row=0, column=i, sticky="ew", padx=(self._px(8) if i else 0, 0))

    def _tile(self, parent, row, i, across, high, picture, caption):
        p = self._px
        bg = PICKED if row.ticked else "white"
        tile = tk.Frame(parent, bg=bg, height=p(high), highlightthickness=p(2), highlightbackground=EDGE)
        tile.pack_propagate(False)
        tile.grid(row=i // across, column=i % across, sticky="ew", padx=(p(4) if i % across else 0, 0), pady=(p(4) if i >= across else 0, 0))
        parent.columnconfigure(i % across, weight=1, uniform="tile")
        parts = [tile]
        if caption:
            parts.append(tk.Label(tile, text=row.label, font=self._font(13), bg=LIGHT, fg=TEXT if row.enabled else OFF, bd=0, pady=p(1)))
            parts[-1].pack(side="bottom", fill="x")
        parts.append(tk.Label(tile, image=picture, bg=bg, bd=0, state="normal"))
        parts[-1].pack(side="bottom", pady=(0, p(8) if caption and picture.height() < 59 * self.s / 2 else 0))
        self._acts(parts, row.label, lambda: self._act(row), enabled=row.enabled)
        if caption and row.enabled:
            tile.bind("<Enter>", lambda _: parts[1].configure(bg=HOVER))
            tile.bind("<Leave>", lambda _: parts[1].configure(bg=LIGHT))

    def _tricks(self, parent, part, rows):
        grid = tk.Frame(parent, bg=BG)
        grid.pack(fill="x")
        for i, row in enumerate(rows):
            self._tile(grid, row, i, 4, 90, self.image(PICTURES[row.label], self.has.coat), True)

    def _coats(self, parent, part, rows):
        grid = tk.Frame(parent, bg=BG)
        grid.pack(fill="x")
        for i, row in enumerate(rows):
            self._tile(grid, row, i, 7, 54, self.image(face, row.label), False)

    def _switches(self, parent, part, rows):
        for i, row in enumerate(rows):
            if i:
                tk.Frame(parent, bg=LINE, height=self._px(2)).pack(fill="x")
            self._switch(parent, row).pack(fill="x")

    def _choices(self, parent, part, rows):
        """One of several, each with a box to tick."""
        p = self._px
        for row in rows:
            line = tk.Frame(parent, bg=BG, highlightthickness=p(2), highlightbackground=BG)
            box = tk.Canvas(line, width=p(18), height=p(18), bg=EDGE, highlightthickness=0)
            box.create_rectangle(p(2), p(2), p(16), p(16), fill="white", width=0)
            if row.ticked:
                box.create_rectangle(p(5), p(5), p(13), p(13), fill=RED, width=0)
            note = self._label(line, row.note, 13, fg=SOFT, width=150)
            name = self._label(line, row.label, fg=TEXT if row.enabled else OFF, width=190)
            if row.enabled:
                box.pack(side="left", pady=p(2), padx=(0, p(8)))
            name.pack(side="left")
            note.pack(side="right")
            line.pack(fill="x")
            self._acts([line, box, name, note], row.label, lambda row=row: self._act(row), BG, row.enabled)
        self._more(parent, part)

    def _lines(self, parent, part, rows):
        """Something to know, and a button beside it."""
        for i, row in enumerate(rows):
            line = tk.Frame(parent, bg=BG)
            line.pack(fill="x", pady=(self._px(4 if i or not part.title else 0), 0))
            self._button(line, row, row.button, small=True).pack(side="right")
            self._label(line, row.label, fg=TEXT if row.enabled else OFF, width=280).pack(side="left")
        self._more(parent, part)

    def _about(self, parent, part, rows):
        """Small print."""
        for row in rows:
            self._label(parent, row.label, 12, fg=SOFT).pack(anchor="w", pady=(self._px(10), 0))

    def _naming(self, parent, part, rows):
        line = tk.Frame(parent, bg=BG)
        line.pack(fill="x")
        save = Row("Save", lambda: self.rename(self.name.get().strip()[:ask.NAME].strip()), stays=True)
        self._button(line, save, save.label).pack(side="right", padx=(self._px(8), 0))
        self.naming = self._entry(line, self.name, lambda: self._act(save))
        self.naming.pack(side="left", fill="both", expand=True)

    def _tree(self, parent, part, rows):
        """How it looks now, and the way to the window for building one."""
        p, (row,) = self._px, rows
        box = tk.Frame(parent, bg=SKY, height=p(78), highlightthickness=p(2), highlightbackground=EDGE)
        box.pack_propagate(False)
        box.pack(fill="x")
        tk.Label(box, image=self.image(_tree, self.has.tree), bg=SKY, bd=0).pack(side="left", anchor="n", padx=p(12), pady=(p(6), 0))
        words = tk.Frame(box, bg=SKY)
        words.pack(side="left")
        self._label(words, "Put together your own way", fg="#14304a", width=200).pack(anchor="w", pady=(0, p(6)))
        self._button(words, row, row.label, small=True).pack(anchor="w")
