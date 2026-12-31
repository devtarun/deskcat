"""Messages for the cat to deliver, and the folder other programs leave them in."""

import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path

HOME = Path(os.environ.get("APPDATA") or os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "deskcat"
STALE = 12 * 3600


@dataclass(eq=False)
class Message:
    title: str
    detail: str
    ok: bool = True
    mark: str | None = None  # instead of a tick or cross
    button: str | None = None  # something to click besides dismissing it
    reminder: list | None = None  # [when, what], as it is in the settings
    letter: bool = True  # carried over, rather than just said
    window: int | None = None  # what clicking it brings to the front
    file: str | None = None  # or shows in its folder
    asked: bool = False  # the user is waiting for it
    copy: str | None = None  # an answer, in full, for the button to copy
    called: bool = False  # sent by a script of the user's own
    trick: str | None = None  # not a message at all, but something for the cat to do
    origin: str | None = None  # the session of an agent, or the shell, that it is from; what it said before gives way to its latest message, except failures
    question: tuple | None = None  # where an agent waits for the answer, as in questions.py
    options: list = field(default_factory=list)  # what can be picked for one: (label, description)
    code: str | None = None  # the command it is about, if that is what an agent asks
    switch: str = "answer"  # the setting it is shown for
    elsewhere: bool = False  # the user may be in that window, but not in the tab it was asked in
    claims: str | None = None  # not a message either, but word that the one with this title is from that origin

    @property
    def asks(self):
        """An agent waiting for permission. It is marked as bad news, but is over once the session goes on."""
        return not self.called and self.detail.startswith("needs")

    @property
    def failed(self):
        return not self.ok and not self.asks


def spoken(seconds):
    m, s = divmod(round(seconds), 60)
    h, m = divmod(m, 60)
    return f"{h}h {m}m" if h else f"{m}m {s}s" if m else f"{s}s"


def post(title, detail, ok=True, home=None, window=None, called=False, origin=None):
    _leave({"title": title, "detail": detail, "ok": ok, "window": window, "called": called, "origin": origin}, home)


def claim(title, origin, home=None):
    """Say whose message that was, for when whoever left it couldn't tell."""
    _leave({"claims": title, "origin": origin}, home)


def request(trick, home=None):
    _leave({"trick": trick}, home)


def _leave(data, home):
    home = home or HOME
    folder = home / "inbox"
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{time.time_ns()}-{os.getpid()}"
    draft = folder / f"{name}.tmp"
    draft.write_text(json.dumps(data), "utf-8")
    draft.rename(folder / f"{name}.json")  # so the cat never reads half a message


def collect(home=HOME):
    out = []
    for path in sorted((home / "inbox").glob("*.json")):
        try:
            age = time.time() - path.stat().st_mtime
            data = json.loads(path.read_text("utf-8"))
            if "trick" in data:
                if age < 60:
                    out.append(Message("", "", trick=str(data["trick"])))
            elif "claims" in data:
                out.append(Message("", "", claims=str(data["claims"]).strip()[:60], origin=str(data["origin"])))
            elif age < STALE:
                window = data.get("window")
                called, origin = data.get("called") is True, data.get("origin")
                out.append(Message(str(data["title"])[:60], str(data["detail"])[:200 if called else 60], bool(data["ok"]),
                                   window=window if isinstance(window, int) else None, called=called,
                                   origin=origin if isinstance(origin, str) else None))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass
        try:
            path.unlink()
        except OSError:
            pass
    return out
