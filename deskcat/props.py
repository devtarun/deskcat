"""How the cat's belongings look: a house, a tree, a ball and two bowls. No Tk in here.

Drawn like the cat, but each prop has its own grid. (x, y) is the middle of its base.
"""

import math
from functools import lru_cache

from .brain import BALL
from .sprites import Grid, ellipse, polygon
from .trees import KNOB, ORIGINAL, POST, THICK

BAR = 26  # cells of the bar on the house that shows the time left to focus
PALETTES = {
    "house": dict(O="#4a2f2a", B="#f3dcb8", D="#cfae84", R="#d9604f", S="#b94a40", I="#3b2a36", P="#f2a0a8", W="#fff6e6", Y="#ffd65c"),
    "tree": dict(O="#4a3528", B="#8fb8a8", D="#6d9688", S="#6d9688", C="#e2c391", T="#c29b63", P="#f58f8f", K="#6b5a50"),
    "knob": dict(O="#4a3528", P="#f58f8f", W="#ffd0cc"),
    "ball": dict(O="#7a2f3f", B="#f2647a", D="#c9485e", W="#fff1e0"),
    "food": dict(O="#6b2f2a", B="#e8705f", D="#c4554a", W="#fff1e0", F="#a8713f", G="#8a5a30"),
    "water": dict(O="#2a4668", B="#6fa8dc", D="#4f86ba", W="#ffffff", F="#bfe6fb", G="#e6f7ff"),
}


def rect(x0, y0, x1, y1):
    return {(x, y) for x in range(x0, x1) for y in range(y0, y1)}


def house(state):
    """Odd when there are papers to keep; the rest is how much of BAR is left, plus one, or 0 for no bar."""
    bar, stash = divmod(state, 2)
    g = Grid()
    g.part(rect(6, 24, 46, 51), "B", (rect(6, 31, 46, 32) | rect(6, 38, 46, 39) | rect(6, 45, 46, 46), "D"))
    door = ellipse(26, 40, 13, 13) & rect(0, 0, 52, 40) | rect(13, 40, 39, 51)
    g.part(door, "I", (rect(13, 47, 39, 51), "P"))  # a cushion on the floor
    roof = polygon((26, 1), (51, 27), (1, 27))
    tiles = {(x, y) for x, y in roof if y % 5 == 1 or (x + y // 5 * 3) % 7 == 0 and y % 5 > 2}
    g.part(roof - ellipse(26, 40, 13.6, 13.6), "R", (tiles, "S"))
    g.part(ellipse(24.4, 15, 2.6, 2.4) | ellipse(27.6, 15, 2.6, 2.4) | polygon((21.6, 15.6), (30.4, 15.6), (26, 21)), "W")
    if bar:
        g.part(rect(26 - BAR // 2, 23, 26 + BAR // 2, 26), "I", (rect(0, 0, 26 - BAR // 2 + bar - 1, 51), "Y"))
    if stash:  # papers leaning on the wall
        for x, y, tilt in ((41, 38, 1), (44, 40, 0)):
            sheet = {(x + i + tilt * (j > 5), y + j) for i in range(7) for j in range(51 - y)}
            g.part(sheet, "W", ({(a, b) for a, b in sheet if b % 3 == 0 and x + 1 < a < x + 6}, "D"))
    return 52, 52, 51, g.px


def tree(design=ORIGINAL):
    g, c, ground = Grid(), design.half + 4, design.height + 3
    for x, bottom, top in design.poles:
        cells = rect(c + x - POST, ground - top, c + x + POST, ground - bottom)
        g.part(cells, "C", ({(x, y) for x, y in cells if (y * 2 + x) % 6 < 2}, "T"))
    for left, right, top in design.flats:
        l, r, y = c + left, c + right, ground - top
        g.part(rect(l, y, r, y + THICK) - {(l, y + THICK - 1), (r - 1, y + THICK - 1)}, "B", (rect(l, y + 3, r, y + THICK), "S"))
    return 2 * c, ground + 1, ground, g.px


def knob():
    """The ball that hangs from the tree."""
    g, c = Grid(), KNOB + 1
    g.part(ellipse(c, c, KNOB, KNOB), "P", ({(c - 2, c - 2), (c - 1, c - 2), (c - 2, c - 1)}, "W"))
    return 2 * c, 2 * c, c, g.px


def ball(step):
    g, r = Grid(), BALL
    disc, c = ellipse(r + 1, r + 1, r, r), r + .5
    a = step / 8 * math.tau
    dx, dy = math.cos(a), math.sin(a)
    band = {(x, y) for x, y in disc if abs((x - c) * dy - (y - c) * dx) < 1}
    dot = {(x, y) for x, y in disc if math.dist((x, y), (c - dy * 2.6, c + dx * 2.6)) < .9}
    g.part(disc, "B", (band | dot, "W"))
    return 2 * r + 2, 2 * r + 2, 2 * r + 1, g.px


def bowl(kind, level):
    """level 0 is empty, 3 is full."""
    g = Grid()
    if level:
        if kind == "food":  # a heap of biscuits
            heap = ellipse(10, 6, 6.4, 1.6 + level * 1.2) & rect(0, 0, 20, 6)
            g.part(heap, "F", ({(x, y) for x, y in heap if (x * 2 + y * 3) % 5 == 0}, "G"))
        else:
            g.part(rect(4, 7 - level, 16, 6), "F", (rect(6, 7 - level, 10, 8 - level), "G"))
    g.part(polygon((1, 5), (19, 5), (17.4, 12), (2.6, 12)), "B", (rect(0, 5, 20, 6), "D"))
    if kind == "food":  # a fish
        g.dots("W", *ellipse(9.6, 8.5, 2.6, 1.6), (12, 8), (13, 7), (13, 9))
    else:  # a drop
        g.dots("W", (10, 6), (9, 7), (10, 7), *rect(8, 8, 12, 10), (9, 10), (10, 10))
    return 20, 13, 12, g.px


@lru_cache(maxsize=None)
def art(kind, step=0):
    """What step means depends on the kind; for the tree it is how it is built.

    (width, height, ground row, {(x, y): '#rrggbb'})"""
    w, h, ground, px = {
        "house": lambda: house(step), "tree": lambda: tree(step or ORIGINAL), "knob": knob, "ball": lambda: ball(step)}.get(kind, lambda: bowl(kind, step))()
    return w, h, ground, {(x, y): PALETTES[kind][k] for (x, y), k in px.items() if 0 <= x < w and 0 <= y < h}
