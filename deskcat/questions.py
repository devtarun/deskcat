"""Questions of an agent, and commands it wants to run, that the user can answer in the cat's bubble. No Tk in here.

The agent's hook leaves a file for each and waits. It keeps the file fresh meanwhile, so one that has gone stale belongs to a hook
that was stopped, and nobody would hear the answer. The agent asks in its own window as well, and whichever is answered first counts.
"""

import json
import os
import time

from .inbox import HOME, Message

STALE = 3  # seconds without a sign of the hook
LOOK = .2
TAB = ".tab"  # beside the question while the user is in the window it was asked in, but in another tab
LONGEST = 700  # characters in all; more than that is better read in the agent's own window
LINES, WIDEST = 12, 400  # and lines and characters of a command
HARMLESS = {"command", "description", "timeout", "run_in_background"}  # what may come with one without the user having to know


def fits(asked):
    """(question, [(label, description)]) if the bubble can show it whole, else None. `asked` is what the agent gave its tool."""
    try:
        one, = asked["questions"]
        question, options = one["question"], [(o["label"], o.get("description") or "") for o in one["options"]]
        if one.get("multiSelect") or any(o.get("preview") for o in one["options"]):
            return None
        words = [question, *(word for option in options for word in option)]
        if all(isinstance(w, str) for w in words) and question and options and all(label for label, _ in options) and sum(map(len, words)) <= LONGEST:
            return question, options
    except (KeyError, TypeError, ValueError, AttributeError):
        pass
    return None


def command(asked):
    """The command an agent wants to run, if the bubble can show all there is to know about it, else None."""
    if not isinstance(asked, dict) or not isinstance(asked.get("command"), str) or {k for k, v in asked.items() if v} - HARMLESS:
        return None
    text = asked["command"]  # just as it is: what is allowed has to be what was shown
    lines = text.split("\n")  # none of which may hide or turn around what is in it, and a tab looks like spaces
    return text if text.strip() and len(text) <= WIDEST and len(lines) <= LINES and all(map(str.isprintable, lines)) else None


# --- the hook's side --------------------------------------------------------------------------

def wait(session, title, question, options, window=None, seconds=3000, gone=lambda: False, home=None, other_tab=lambda: False, **more):
    """The label the user picked, or None if they didn't, and False if there was no answer of any kind in all that time.

    `other_tab` says whether the user is in that window, but not where it was asked.
    `more` can have the `code` it is about, the `switch` it is shown for, and its `origin`.
    """
    path, me = _path(session, home), f"{time.time_ns()}-{os.getpid()}"
    path.parent.mkdir(parents=True, exist_ok=True)
    _write(path, {"id": me, "title": title, "question": question, "options": options, "window": window, **more})
    until, mark = time.monotonic() + seconds, path.with_suffix(TAB)
    try:
        return _wait(path, me, until, gone, other_tab, mark)
    finally:
        _patiently(mark.unlink)


def _wait(path, me, until, gone, other_tab, mark):
    while True:
        try:
            if other_tab() != mark.exists():  # a file of its own, as the cat may be writing the answer to the other
                _patiently(mark.unlink if mark.exists() else mark.touch)
            now = json.loads(path.read_text("utf-8"))
            if now["id"] != me:
                return None  # the agent has asked something else since
            if "answer" in now:
                _patiently(path.unlink)
                return now["answer"]
            if gone() or time.monotonic() > until:
                _patiently(path.unlink)
                return None if gone() else False
            os.utime(path)
        except FileNotFoundError:
            return None  # dismissed, or answered in the agent's own window
        except PermissionError:
            pass  # the cat is busy with it
        time.sleep(LOOK)


def drop(session, home=None):
    """The session has gone on, so what it asked is settled."""
    _patiently(_path(session, home).unlink)


def pending(session, home=None):
    return _fresh(_path(session, home))


def in_other_tab(session, home=None):
    return _path(session, home).with_suffix(TAB).exists()


# --- the cat's side ---------------------------------------------------------------------------

def waiting(home=None):
    """A message for each question that somebody is waiting to have answered."""
    out = []
    for path in sorted(((home or HOME) / "questions").glob("*.json")):
        try:
            if not _fresh(path):
                if time.time() - path.stat().st_mtime > 60:
                    path.unlink()
                    path.with_suffix(TAB).unlink(missing_ok=True)
                continue
            data = json.loads(_patiently(lambda: path.read_text("utf-8")))
            if "answer" in data:
                continue
            window = data["window"]
            out.append(Message(str(data["title"])[:60], str(data["question"]), mark="", window=window if isinstance(window, int) else None,
                               origin=str(data.get("origin") or f"Claude {path.stem}"), code=data.get("code"),
                               switch=str(data.get("switch") or "answer"), elsewhere=path.with_suffix(TAB).exists(), question=(path, data["id"]), options=[(str(l), str(d)) for l, d in data["options"]]))
        except (OSError, ValueError, KeyError, TypeError):
            pass
    return out


def answer(question, label=None):
    """Tell the hook what the user picked, or without a label that they won't pick here."""
    path, asked = question
    try:
        data = json.loads(path.read_text("utf-8"))
        if data["id"] != asked or "answer" in data:
            return
    except (OSError, ValueError, KeyError):
        return
    _patiently(path.unlink if label is None else lambda: _write(path, {**data, "answer": label}))


# --- the files --------------------------------------------------------------------------------

def _path(session, home):
    return (home or HOME) / "questions" / ("".join(c for c in str(session) if c.isalnum() or c == "-") + ".json")


def _fresh(path):
    try:
        return time.time() - path.stat().st_mtime < STALE
    except OSError:
        return False


def _write(path, data):
    draft = path.with_suffix(f".{os.getpid()}.tmp")
    draft.write_text(json.dumps(data), "utf-8")
    _patiently(lambda: draft.replace(path))


def _patiently(do):
    """Windows won't replace or delete a file that the other side is just reading."""
    for _ in range(20):
        try:
            return do()
        except FileNotFoundError:
            return None
        except PermissionError:
            time.sleep(.01)
