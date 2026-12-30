"""The box for typing something to the cat. The only window here that takes the keyboard."""

import tkinter as tk

from .ask import understand
from .bubble import BG, EDGE, GOOD

FAINT, TEXT = "#9a857c", "#2a1d1a"


class AskBox:
    """Calls submit(ask) for something understood, and closed() whenever it goes away. helper() names the AI in use, and name() the cat."""

    def __init__(self, root, submit, closed, helper=lambda: None, name=lambda: ""):
        self.submit, self.closed, self.helper, self.name = submit, closed, helper, name
        self.window = tk.Toplevel(root, bg=EDGE)
        self.window.overrideredirect(True)
        self.window.geometry("+-9000+-9000")
        self.window.attributes("-topmost", True)
        body = tk.Frame(self.window, bg=BG, padx=10, pady=8)
        body.pack(padx=3, pady=3)
        self.title = tk.Label(body, bg=BG, fg=TEXT, font=("Segoe UI Semibold", 11))
        self.title.pack(anchor="w")
        self.text = tk.StringVar(root)
        self.entry = tk.Entry(body, textvariable=self.text, width=40, font=("Segoe UI", 11), bg="white", fg=TEXT,
                              insertbackground=TEXT, relief="flat", highlightthickness=1, highlightcolor=EDGE,
                              highlightbackground=FAINT)
        self.entry.pack(pady=5, ipady=3)
        self.hint = tk.Label(body, bg=BG, font=("Segoe UI", 9), anchor="w", width=1)
        self.hint.pack(fill="x")
        self.text.trace_add("write", lambda *_: self._read())
        self.entry.bind("<Return>", lambda _: self._enter())
        self.entry.bind("<Escape>", lambda _: (self.text.set(""), self.hide()))
        self.entry.bind("<FocusOut>", lambda _: self.hide())  # what was typed is kept for next time
        self.open = False
        self._read()

    def _read(self):
        ask = understand(self.text.get(), helper=self.helper())
        self.hint.configure(text=ask.reply, fg=GOOD if ask.does else FAINT)
        return ask

    def _enter(self):
        ask = self._read()
        if ask.does:
            self.text.set("")
            self.hide()
            self.submit(ask)

    def show(self, x, bottom, left, right):
        self.title.configure(text=f"What can {self.name() or 'I'} do for you?")
        self._read()  # the time has moved on
        self.window.update_idletasks()
        w, h = self.window.winfo_reqwidth(), self.window.winfo_reqheight()
        self.window.geometry(f"+{round(max(left, min(right - w, x - w / 2)))}+{round(max(0, bottom - h))}")
        self.window.update_idletasks()
        self.open = True

    def focus(self, begun=""):
        """Ready to type, after anything already begun for the user."""
        self.entry.focus_force()
        if begun:
            self.text.set(begun)
            self.entry.icursor("end")
        else:
            self.entry.select_range(0, "end")

    def hide(self):
        if self.open:
            self.open = False
            self.window.geometry("+-9000+-9000")
            self.window.update_idletasks()
            self.closed()
