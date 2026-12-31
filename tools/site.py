"""Bring the landing page up to date with the app: its art, its facts and the cat's own code.

    python tools/site.py

Run it after changing anything in deskcat; tests/test_site.py says when that was forgotten.
docs/index.html is written by hand, except for elements with a data-fact, the menu, and the prompt, which
is copied from docs/install.txt. The art goes
into docs/art: one sheet of poses per coat, all laid out alike, and sheet.js says which cell holds
which pose. source.js is the Python that the page runs (see stage.py).
"""

import html
import json
import re
import struct
import sys
import zlib
from datetime import datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
sys.path.insert(0, str(ROOT))
from deskcat import app, ask, brain, diary, downloads, watch  # noqa: E402
from deskcat.props import art  # noqa: E402
from deskcat.sprites import COATS, H, ICONS, W, Frame, colour, encode_png, icon, render  # noqa: E402

F, COLS = Frame, 12
WIDE = dict(eyes="wide")
POSES = {  # that the page may show in data-f; only those it does are exported
    **{f"look{x}{y}": F("sit", look=(x, y)) for x in (-1, 0, 1) for y in (-1, 0, 1)},
    "blink": F("sit", eyes="closed"), "happy": F("sit", eyes="happy", look=(0, -1)), "alert": F("sit", eyes="wide"),
    "tail0": F("sit", tail=2), "tail1": F("sit", tail=-2), "drowsy": F("sit", eyes="half"),
    "yawn": F("sit", eyes="closed", look=(0, -1), mouth="yawn"),
    "pant0": F("sit", eyes="half", mouth="open"), "pant1": F("sit", eyes="half", mouth="tongue"),
    "groom0": F("groom", 0, "closed", (0, 1), "tongue"), "groom1": F("groom", 1, "closed", (0, 1)),
    **{f"walk{i}": F("walk", i) for i in range(8)}, **{f"run{i}": F("run", i, **WIDE) for i in range(8)},
    "loaf0": F("loaf", 0, "half"), "loaf1": F("loaf", 1, "half"),
    "sleep0": F("sleep", 0, "closed"), "sleep1": F("sleep", 1, "closed"),
    "den0": F("den", 0, "closed"), "den1": F("den", 1, "closed"),
    "stretch0": F("stretch", 0, "closed", mouth="open"), "stretch1": F("stretch", 1, "closed", mouth="open"),
    **{f"belly{i}": F("belly", i, "happy", mouth="open") for i in range(4)},
    **{f"crouch{i}": F("crouch", i, **WIDE) for i in range(4)},
    **{f"fish{i}": F("fish", i, look=(1, 1), **WIDE) for i in range(4)},
    **{f"bat{i}": F("bat", i, look=(1, 0), mouth="open", **WIDE) for i in range(4)},
    **{f"climb{i}": F("climb", i) for i in range(4)},
    **{f"beg{i}": F("beg", i, look=(0, -1), mouth="open", **WIDE) for i in range(4)},
    **{f"scratch{i}": F("scratch", i, look=(1, -1)) for i in range(8)},
    **{f"reach{i}": F("reach", i, look=(1, -1), mouth="open" if i else "cat", **WIDE) for i in range(4)},
    **{f"eat{i}": F("eat", i, "half", (0, 1)) for i in range(4)},
    "held0": F("held", -1, **WIDE), "held1": F("held", 0, **WIDE), "held2": F("held", 1, **WIDE),
    "fall0": F("fall", 0, mouth="open", **WIDE), "fall1": F("fall", 1, mouth="open", **WIDE),
    "land": F("land", eyes="squint"),
}
PROPS = {"house": ("house", 0), "stash": ("house", 1), "focus": ("house", 36), "knob": ("knob", 0), "tree": ("tree", 0), "ball": ("ball", 0), "food": ("food", 3),
         "water": ("water", 3), "empty": ("water", 0)}
SOURCE = ["deskcat/trees.py", "deskcat/brain.py", "deskcat/sprites.py", "deskcat/inbox.py", "deskcat/ask.py", "deskcat/props.py", "deskcat/diary.py", "tools/stage.py"]
NOW = datetime(2026, 1, 6, 15, 0)  # on the page it is always Tuesday afternoon
SAYS = ["call mum at 5", "focus for 50 min", "rent on friday at 10", "standup tomorrow 9:30am"]
NUMBERS = "no one two three four five six seven eight nine ten".split()


def spell(n):
    return NUMBERS[n] if n < len(NUMBERS) else str(n)


def facts():
    """What the page says about the app in numbers, by the data-fact of the element that says it."""
    return {
        "away": f"{spell(brain.AWAY // 60)} minutes".capitalize(), "flop": spell(brain.FLOP),
        "command": f"{watch.LONG} seconds", "download": f"{downloads.LONG} seconds",
        "low": f"{app.LOW}%", "glass": f"{spell(app.GLASS // 3600)} hours", "later": f"{diary.SNOOZE // 60} minutes later",
        "stiff": {3600: "an hour"}.get(diary.STIFF, f"{diary.STIFF // 60} minutes"), "typed": SAYS[0], "heard": ask.understand(SAYS[0], NOW).reply}


def menu():
    """The two tabs of the app's own menu that are about what the cat may do, with the settings it comes with and none of this computer's."""
    cat = app.App.__new__(app.App)
    cat.settings = {**app.default_settings(), "folder": "Downloads"}
    cat.cat, cat.root = mock.MagicMock(), mock.MagicMock()
    with mock.patch.object(app.claude_hook, "installed", lambda agent: False), mock.patch.object(app.desktop, "autostart_enabled", lambda: False), \
            mock.patch.object(app.desktop, "CAN", app.desktop.EVERYTHING), mock.patch.object(app.desktop, "sight", lambda: None):
        tabs = cat._contents().tabs

    def draw(tab):
        out = ['<div class="panel"><p class="tabs">', *(f"<{t}>{html.escape(name)}</{t}>" for name in tabs for t in ["b" if name == tab else "span"]), "</p>"]
        for part in tabs[tab]:
            if part.kind == "about":  # the version, or the page would have to follow every release
                continue
            out.append(f'<p>{html.escape(part.title)}</p><ul class="{part.kind}">' if part.title else f'<ul class="{part.kind}">')
            for row in part.rows:
                if row.enabled:
                    button = f"<i>{html.escape(row.button)}</i>" if row.button else ""
                    out.append(f"<li{' class="on"' if row.ticked else ''}>{html.escape(row.label)}{button}")
            out.append("</ul>")
        return "".join(out) + "</div>"
    return "\n      ".join(draw(tab) for tab in ("Tells you", "Settings"))


def fill(page):
    """The page with its facts and menu brought up to date. The rest of it is written by hand."""
    known, used = facts(), set()

    def fact(m):
        used.add(m[2])
        return m[1] + html.escape(known[m[2]], quote=False) + m[3]
    page = re.sub(r'(<(?:span|small)\b[^>]*\bdata-fact="(\w+)"[^>]*>)[^<]*(<)', fact, page)
    if missing := known.keys() - used:
        raise SystemExit(f"docs/index.html no longer says: {', '.join(sorted(missing))}")
    page = re.sub(r'(<code id="prompt">)[^<]*(</code\s*>)', lambda m: m[1] + html.escape(prompt(), quote=False) + m[2], page, flags=re.S)
    new = menu()
    return re.sub(r"<!-- menu -->(.*?)<!-- /menu -->", lambda m: m[0] if bare(m[1]) == bare(new)
                  else f"<!-- menu -->\n      {new}\n      <!-- /menu -->", page, flags=re.S)


def prompt():
    """What people paste into an AI agent to have it install the cat."""
    return (ROOT / "docs/install.txt").read_text("utf-8").strip()


def bare(markup):
    """Without the spacing and closing tags that a code formatter may add."""
    return re.sub(r"\s*(<[^>]+>)\s*", r"\1", re.sub(r"\s+", " ", markup)).replace("</li>", "").strip()


def build():
    """Everything this writes: {path under docs: text or bytes}."""
    page = fill((DOCS / "index.html").read_text("utf-8"))
    needed = {"sleep0", *(name for names in re.findall(r'data-f="([^"]*)"', page) for name in names.split())}
    poses = {name: frame for name, frame in POSES.items() if name in needed}
    if unknown := needed - poses.keys():
        raise SystemExit(f"docs/index.html shows poses that don't exist: {', '.join(sorted(unknown))}")
    out, rows, sizes = {"index.html": page}, -(-len(poses) // COLS), {}
    for coat in COATS:
        cells = {(i % COLS * W + x, i // COLS * H + y): colour(coat, k)
                 for i, frame in enumerate(poses.values()) for (x, y), k in render(frame).items()
                 if 0 <= x < W and 0 <= y < H}
        out[f"art/{coat.lower().replace(' ', '-')}.png"] = encode_png(COLS * W, rows * H, cells, 1)
    for name, (kind, step) in PROPS.items():
        w, h, ground, cells = art(kind, step)
        sizes[name] = w, h, ground
        out[f"art/{name}.png"] = encode_png(w, h, cells, 1)
    for name in ICONS:
        w, h, cells = icon(name)
        sizes[name] = w, h, h
        out[f"art/{name}.png"] = encode_png(w, h, cells, 1)
    sheet = dict(cols=COLS, poses=list(poses), coats=list(COATS), props=sizes, says=[[s, ask.understand(s, NOW).reply] for s in SAYS])
    source = {"deskcat/__init__.py": "", **{p.removeprefix("tools/"): (ROOT / p).read_text("utf-8") for p in SOURCE}}
    note = "// Written by tools/site.py\n"
    out["art/sheet.js"] = f"{note}const SHEET = {json.dumps(sheet)};\n"
    out["art/source.js"] = f"{note}const SOURCE = {json.dumps(source, indent=0)};\n"
    return out


def pixels(png):
    """A picture without its compression, which comes out differently from one system to the next."""
    size, start = struct.unpack(">I", png[33:37])[0], 41  # after the signature and the header, in a file of ours
    return png[:33], zlib.decompress(png[start:start + size])


def stale():
    """Files in docs that are not what this would write now."""
    def same(path, new):
        if not path.exists():
            return False
        return pixels(path.read_bytes()) == pixels(new) if isinstance(new, bytes) else path.read_text("utf-8") == new
    return [name for name, new in build().items() if not same(DOCS / name, new)]


def main():
    (DOCS / "art").mkdir(parents=True, exist_ok=True)
    for name, new in build().items():
        (DOCS / name).write_bytes(new if isinstance(new, bytes) else new.encode("utf-8"))


if __name__ == "__main__":
    main()
