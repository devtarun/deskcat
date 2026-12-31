"""The speech bubble a message is shown in. Clicking it opens what it is about, unless on its cross or a button."""

import time
import tkinter as tk

from . import desktop, windows

BG, EDGE, GOOD, BAD, FAINT = "#fffaf0", "#4a2f2a", "#2f8f4e", "#c8402f", "#a08c80"
CALM = .5  # seconds before an option can be picked, in case the click was meant for something else


class Bubble:
    def __init__(self, root, key, open, dismiss, press, pick):
        self.key = key
        self.window = windows.make(root, key, key)
        self.back = tk.Canvas(self.window, bg=key, highlightthickness=0, cursor="hand2")  # the edge, and the tail
        self.back.pack()
        paper = tk.Frame(self.back, bg=BG, **desktop.plain(self.window))
        self.canvas = tk.Canvas(paper, bg=BG, highlightthickness=0, cursor="hand2")
        self.canvas.pack()
        self.paper = self.back.create_window(0, 0, anchor="nw", window=paper)
        self.does = {"button": press, "close": dismiss}
        self.open, self.pick = open, pick
        self.canvas.bind("<Button-1>", self._clicked)
        self.back.bind("<Button-1>", lambda _: self.open())
        for event, colour in (("<Enter>", BAD), ("<Leave>", FAINT)):
            self.canvas.tag_bind("close", event, lambda _, c=colour: self.canvas.itemconfigure("cross", fill=c))
        self.message = self.at = None
        self.since = 0.0  # when this message was first shown

    def _clicked(self, _):
        part = self._under() or ""
        if not part.startswith("option"):
            self.does.get(part, self.open)()
        elif time.monotonic() - self.since >= CALM:
            self.pick(self.message, self.message.options[int(part[6:])][0])

    def _under(self):
        """The part under the mouse, if it is one with a job of its own."""
        return next((t for t in self.canvas.gettags("current") if t in ("button", "close") or t.startswith("option")), None)

    def _write(self, message, s):
        c = self.canvas
        c.delete("all")
        mark, colour = ("✓", GOOD) if message.ok else ("✗", BAD)
        if message.detail.startswith("needs"):  # a question, not a failure
            mark = "!"
        if message.mark is not None:
            mark = message.mark
        pad, wide = 3 * s, max(150 * s, 400) if message.copy else 150 * s if message.options else 120 * s
        title = c.create_text(pad, pad, anchor="nw", text=message.title, font=desktop.font(11, True), fill="#2a1d1a",
                              width=wide if message.options else 120 * s)
        below = c.bbox(title)[3]
        detail = c.create_text(pad, below, anchor="nw", text=f"{mark} {message.detail}".strip(), font=desktop.font(10),
                              fill="#2a1d1a" if message.copy or message.options else colour, width=wide)
        top = c.bbox(detail)[3] + 2 * s
        if message.code:
            code = c.create_text(pad + 3 * s, top + s, anchor="nw", text=message.code, font=desktop.font(10, code=True), fill="#2a1d1a", width=wide - 6 * s)
            end = c.bbox(code)[3] + s
            c.tag_lower(c.create_rectangle(pad, top, pad + wide, end, fill="#f1e7d6", width=0), code)
            top = end + 3 * s
        for i, (name, more) in enumerate(message.options):
            tag, inner = f"option{i}", dict(anchor="nw", width=wide - 6 * s)
            texts = [c.create_text(pad + 3 * s, top + s, text=name, font=desktop.font(9, True), fill="#2a1d1a", tags=tag, **inner)]
            if more:
                texts.append(c.create_text(pad + 3 * s, c.bbox(texts[0])[3], text=more, font=desktop.font(9), fill="#6b564c", tags=tag, **inner))
            end = c.bbox(texts[-1])[3] + s
            c.tag_lower(c.create_rectangle(pad, top, pad + wide, end, fill="#ffe2b8", outline=EDGE, tags=tag), texts[0])
            top = end + 2 * s
        if message.button:
            top = c.bbox(detail)[3] + 2 * s
            label = c.create_text(pad + 3 * s, top + s, anchor="nw", text=message.button, font=desktop.font(9, True),
                                  fill="#2a1d1a", tags="button")
            l, t, r, b = c.bbox(label)
            c.tag_lower(c.create_rectangle(l - 3 * s, t - s, r + 3 * s, b + s, fill="#ffe2b8", outline=EDGE, tags="button"), label)
        box = c.bbox("all")
        dot = max(2, s // 2)
        w, h = max(box[2] + pad, c.bbox(title)[2] + 5 * dot + 5 * s), box[3] + pad - s
        l, t = w - 2 * s - 5 * dot, 2 * s
        c.create_rectangle(l - 3 * s, 0, w, t + 5 * dot + 2 * s, fill="", width=0, tags="close")  # easier to hit
        for i in range(5):
            for x in {i, 4 - i}:
                c.create_rectangle(l + x * dot, t + i * dot, l + (x + 1) * dot, t + (i + 1) * dot, fill=FAINT, width=0,
                                   tags=("close", "cross"))
        c.configure(width=w, height=h)
        inset = 2 * s  # as far as the steps go
        self.w, h = w + 2 * inset, h + 2 * inset
        self.h = h + 4 * s
        self.back.delete("back")
        self.back.coords(self.paper, inset, inset)
        for grow, fill in ((0, EDGE), (s, BG)):  # square-cornered steps, to match the cat's pixels
            for a, b in ((0, 2), (1, 1), (2, 0)):
                self.back.create_rectangle(a * s + grow, b * s + grow, self.w - a * s - grow, h - b * s - grow,
                                           fill=fill, width=0, tags="back")
        self.tail_top = h
        self.back.configure(width=self.w, height=self.h)

    def show(self, message, x, bottom, left, right, s):
        """Point at x, with the tip of the tail at bottom."""
        if message is not self.message:
            self.message, self.at, self.since = message, None, time.monotonic()
            self._write(message, s)
        l = round(max(left, min(right - self.w, x - self.w / 2)))
        at = l, max(0, round(bottom - self.h))  # the cat may be sitting near the top of the screen
        if at != self.at:
            self.at = at
            tip = round(max(6 * s, min(self.w - 6 * s, x - l)))
            self.back.delete("tail")
            for i, (fill, inset) in enumerate(((EDGE, 0), (BG, s))):
                for row in range(4 - i):
                    half = (4 - row) * s - inset
                    if half > 0:
                        y = self.tail_top + (row - i) * s
                        self.back.create_rectangle(tip - half, y, tip + half, y + s, fill=fill, width=0, tags="tail")
            desktop.solid(self.window, [(0, 0, self.w, self.tail_top), (tip - 4 * s, self.tail_top, 8 * s, 4 * s)])
            windows.put(self.window, *at)

    def hide(self):
        if self.message:
            self.message = self.at = None
            windows.away(self.window)
