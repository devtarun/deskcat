"""The list of what the cat is keeping. Things are dragged out of it to wherever they are wanted."""

import os
import tkinter as tk

from .bubble import BG, EDGE

HOVER, FAINT, TEXT = "#ffe9c9", "#9a857c", "#2a1d1a"


def name_of(path):
    return os.path.basename(path.rstrip("\\/")) or path


def title(bundle):
    name = name_of(bundle[0])
    name = name if len(name) < 38 else name[:35] + "..."
    return name + (f"  + {len(bundle) - 1} more" if len(bundle) > 1 else "")


class Shelf:
    """Calls take(paths) to start a drag, options(bundle, x, y) for a menu and forget(bundle)."""

    def __init__(self, root, take, options, forget):
        self.take, self.options, self.forget = take, options, forget
        self.window = tk.Toplevel(root, bg=EDGE)
        self.window.overrideredirect(True)
        self.window.geometry("+-9000+-9000")
        self.window.attributes("-topmost", True)
        self.body = None
        self.open = False

    def show(self, stash, x, bottom, left, right, top, name=""):
        if self.body:
            self.body.destroy()
        self.body = body = tk.Frame(self.window, bg=BG, padx=8, pady=6)
        body.pack(padx=3, pady=3)
        hint = "Drag things out to where you want them" if stash else f"Drop files or folders on {name or 'the cat'}, the tree or the house"
        tk.Label(body, text=hint, bg=BG, fg=FAINT, font=("Segoe UI", 9)).pack(anchor="w", pady=(0, 3))
        for bundle in stash:
            self._row(bundle, title(bundle), bundle)
        if len(stash) > 1:
            self._row(None, "Everything", [p for b in stash for p in b])
        self.window.update_idletasks()
        w, h = self.window.winfo_reqwidth(), self.window.winfo_reqheight()
        self.box = round(max(left, min(right - w, x - w / 2))), round(max(top, bottom - h)), w, h
        self.window.geometry(f"+{self.box[0]}+{self.box[1]}")
        self.window.update_idletasks()
        self.open = True

    def _row(self, bundle, text, paths):
        row = tk.Frame(self.body, bg=BG, cursor="hand2")
        row.pack(fill="x")
        there = [p for p in paths if os.path.exists(p)]
        sign = "\u2261" if bundle is None else "\U0001f4c1" if os.path.isdir(paths[0]) else "\U0001f4c4"
        parts = [tk.Label(row, text=sign, font=("Segoe UI Emoji", 10), width=3),
                 tk.Label(row, text=text + ("" if there else "  (missing)"), font=("Segoe UI", 10), anchor="w")]
        parts[0].pack(side="left")
        parts[1].pack(side="left", fill="x", expand=True, ipady=3)
        for part in parts:
            part.configure(bg=BG, fg=TEXT if there else FAINT)
        if bundle is not None:
            cross = tk.Label(row, text="\u2715", bg=BG, fg=FAINT, font=("Segoe UI", 9), padx=6)
            cross.pack(side="right")
            cross.bind("<Button-1>", lambda _: self.forget(bundle))
        start = [None]

        def press(e):
            start[0] = e.x_root, e.y_root

        def drag(e):
            if start[0] and abs(e.x_root - start[0][0]) + abs(e.y_root - start[0][1]) > 6:
                start[0] = None
                if there:
                    self.take(there)

        for part in parts:
            part.bind("<Button-1>", press)
            part.bind("<B1-Motion>", drag)
            if bundle is not None:
                part.bind("<Button-3>", lambda e: self.options(bundle, e.x_root, e.y_root))
        row.bind("<Enter>", lambda _: [p.configure(bg=HOVER) for p in (row, *row.winfo_children())])
        row.bind("<Leave>", lambda _: [p.configure(bg=BG) for p in (row, *row.winfo_children())])

    def contains(self, x, y):
        l, t, w, h = self.box
        return l <= x < l + w and t <= y < t + h

    def hide(self):
        if self.open:
            self.open = False
            self.window.geometry("+-9000+-9000")
            self.window.update_idletasks()
