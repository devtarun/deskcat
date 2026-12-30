"""Cat trees, made of poles and flat platforms, and the ways to change one. No Tk in here.

Everything is in whole cells: x from the middle of the tree, heights upwards from the taskbar.
Poles always stand on something, the taskbar or a platform, as `settle` sees to. Platforms can
be left hanging in the air while a tree is being built, which `faults` points out.
"""

import math
from functools import lru_cache
from typing import NamedTuple

POST = 4  # half the width of a pole
THICK = 5  # of a platform
TREE = 56  # height of the tree the cat comes with
KNOB = 3  # radius of the ball hanging from the tree
LINE = 19  # length of its rope, to the middle of the ball
BATTED = 51  # height of a hook whose ball the cat can bat from the taskbar
HALF, HIGH = 60, 136  # how far a tree may reach to either side, and up
NARROW, LOW = 36, 28  # a smaller or lower platform the cat couldn't climb onto
SHORT = 8  # the shortest pole
ROOM = 16  # at least, between platforms above each other
CAT = 38  # what a cat takes up, sitting
SNAP = 3  # cells from which parts jump together
MOST = 8  # poles, and platforms


class Pole(NamedTuple):
    x: int
    bottom: int
    top: int


class Flat(NamedTuple):
    left: int
    right: int
    top: int

    @property
    def under(self):
        return self.top - THICK

    def over(self, x):
        return self.left <= x <= self.right


class Tree(NamedTuple):
    poles: tuple[Pole, ...]
    flats: tuple[Flat, ...]

    @property
    def half(self):
        """How far it reaches from its middle."""
        return max([abs(p.x) + POST for p in self.poles] + [max(-f.left, f.right) for f in self.flats], default=0)

    @property
    def height(self):
        return max([p.top for p in self.poles] + [f.top for f in self.flats], default=0)


class Hook(NamedTuple):
    """Where the ball hangs, and how far left and right its middle can swing before a pole."""
    x: float
    y: int
    flat: int
    low: float
    high: float


ORIGINAL = Tree((Pole(0, 0, TREE - THICK),), (Flat(-22, 22, TREE),))


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


@lru_cache(maxsize=16)
def outlines(tree):
    """What the ball bounces off: convex shapes, clockwise with y upwards, as drawn."""
    return (*(((p.x - POST - 1, p.bottom), (p.x - POST - 1, p.top + 1), (p.x + POST + 1, p.top + 1), (p.x + POST + 1, p.bottom))
              for p in tree.poles),
            *(((f.left - 1, f.under), (f.left - 1, f.top), (f.right + 1, f.top), (f.right + 1, f.under)) for f in tree.flats))


@lru_cache(maxsize=16)
def hook(tree):
    """The best place for the hanging ball, clear of a ball on the taskbar. None if it has no room anywhere."""
    best, found = (), None
    xs = sorted(p.x for p in tree.poles)
    for i, flat in enumerate(tree.flats):
        y, foot = flat.under, flat.under - LINE - KNOB - 1
        near = [p.x for p in tree.poles if p.bottom < y and p.top > foot]
        for x in (flat.right - 6.5, flat.left + 6.5, (flat.left + flat.right) / 2, *((a + b) / 2 for a, b in zip(xs, xs[1:]))):
            if (foot < 9 or not flat.left + KNOB < x < flat.right - KNOB or any(abs(p - x) < POST + KNOB + 2 for p in near)
                    or any(f.left - KNOB - 1 < x < f.right + KNOB + 1 and f.top > foot and f.under < y for f in tree.flats)):
                continue
            low = max((p + POST + KNOB for p in near if p < x), default=-math.inf)
            high = min((p - POST - KNOB for p in near if p > x), default=math.inf)
            score = abs(y - BATTED) <= SNAP, min(x - low, high - x, KNOB + POST)
            if score > best:
                best, found = score, Hook(x, y, i, low, high)
    return found


def posts(tree):
    """The x of each pole a cat on the taskbar can scratch: the tall ones, if there are any."""
    standing = [p for p in tree.poles if p.bottom == 0]
    tallest = max((p.top for p in standing), default=0)
    return [p.x for p in standing if p.top >= min(34, tallest)]


def faults(tree):
    """{part: what is wrong with it}, where a part is ("pole" or "flat", number)."""
    held = set()
    while True:
        more = {("pole", i) for i, p in enumerate(tree.poles) if p.bottom == 0 or any(
                    ("flat", j) in held and f.top == p.bottom and f.over(p.x) for j, f in enumerate(tree.flats))}
        more |= {("flat", j) for j, f in enumerate(tree.flats) if any(
                    ("pole", i) in more and f.over(p.x) and p.bottom < f.under <= p.top for i, p in enumerate(tree.poles))}
        if more == held:
            break
        held = more
    wrong = {}
    for j, f in enumerate(tree.flats):
        if ("flat", j) not in held:
            wrong["flat", j] = "Nothing holds this platform up. Put a pole under it"
        elif any(abs(f.top - g.top) < ROOM and f.left < g.right and g.left < f.right for g in tree.flats[:j]):
            wrong["flat", j] = "These platforms are too close for a cat to fit"
    wrong.update({("pole", i): "The platform under this pole isn't held up" for i in range(len(tree.poles)) if ("pole", i) not in held})
    return wrong


def read(saved):
    """The tree in the settings, or None if it isn't a sound one."""
    try:
        tree = Tree(tuple(Pole(*p) for p in saved[0]), tuple(Flat(*f) for f in saved[1]))
        sound = (len(saved) == 2 and 0 < len(tree.poles) <= MOST and len(tree.flats) <= MOST
                 and all(type(n) is int for part in (*tree.poles, *tree.flats) for n in part)
                 and all(abs(p.x) <= HALF - POST and 0 <= p.bottom <= p.top - SHORT and p.top <= HIGH for p in tree.poles)
                 and all(-HALF <= f.left <= f.right - NARROW and f.right <= HALF and LOW <= f.top <= HIGH for f in tree.flats)
                 and not faults(tree))
    except (TypeError, IndexError, KeyError):
        return None
    return tree if sound else None


# --- changing one: each of these returns a new tree -----------------------------------------


def _seat(tree, x, height):
    """The highest thing at x, no higher than this, that a pole can stand on."""
    return max((f.top for f in tree.flats if f.over(x) and f.top <= min(height, HIGH - SHORT)), default=0)


def _snapped(tree, x, top):
    """A pole's top, against the underside of a platform if there is one close by."""
    return min((f.under for f in tree.flats if f.over(x) and abs(f.under - top) <= SNAP), key=lambda y: abs(y - top), default=top)


def settle(tree):
    """Poles with nothing under them reach down to whatever comes next."""
    return tree._replace(poles=tuple(p._replace(bottom=_seat(tree, p.x, p.bottom)) for p in tree.poles))


def _with(tree, kind, i, part):
    parts = list(getattr(tree, kind + "s"))
    parts[i:i + 1] = [part] if part else []
    return tree._replace(**{kind + "s": tuple(parts)})


def move_pole(tree, i, dx, dy):
    pole = tree.poles[i]
    x = clamp(pole.x + dx, POST - HALF, HALF - POST)
    bottom = _seat(tree, x, max(0, pole.bottom + dy) + SNAP)
    top = _snapped(tree, x, min(HIGH, bottom + pole.top - pole.bottom))
    return _with(tree, "pole", i, Pole(x, bottom, max(top, bottom + SHORT)))


def stretch_pole(tree, i, dy):
    pole = tree.poles[i]
    top = _snapped(tree, pole.x, clamp(pole.top + dy, pole.bottom + SHORT, HIGH))
    return _with(tree, "pole", i, pole._replace(top=max(top, pole.bottom + SHORT)))


def move_flat(tree, i, dx, dy):
    """The poles that hold it up, or stand on it, get longer and shorter with it."""
    flat = tree.flats[i]
    dx = clamp(dx, -HALF - flat.left, HALF - flat.right)
    moved = flat._replace(left=flat.left + dx, right=flat.right + dx)
    below = [p for p in tree.poles if p.top == flat.under and flat.over(p.x) and moved.over(p.x)]
    above = [p for p in tree.poles if p.bottom == flat.top and flat.over(p.x) and moved.over(p.x)]
    lowest = max([LOW] + [p.bottom + SHORT + THICK for p in below])
    highest = min([HIGH] + [p.top - SHORT for p in above])
    top = clamp(flat.top + dy, lowest, highest)
    if not below:
        tops = [p.top + THICK for p in tree.poles if moved.over(p.x) and abs(p.top + THICK - top) <= SNAP and lowest <= p.top + THICK <= highest]
        top = min(tops, key=lambda y: abs(y - top), default=top)
    poles = tuple(p._replace(top=top - THICK) if p in below else p._replace(bottom=top) if p in above else p for p in tree.poles)
    return settle(_with(tree._replace(poles=poles), "flat", i, moved._replace(top=top)))


def stretch_flat(tree, i, side, dx):
    """Move its left (-1) or right (1) end."""
    flat = tree.flats[i]
    if side < 0:
        flat = flat._replace(left=clamp(flat.left + dx, -HALF, flat.right - NARROW))
    else:
        flat = flat._replace(right=clamp(flat.right + dx, flat.left + NARROW, HALF))
    return settle(_with(tree, "flat", i, flat))


def remove(tree, kind, i):
    return settle(_with(tree, kind, i, None))


def add_pole(tree):
    """One more pole on the taskbar, up to the first platform above it. None if there is no room."""
    if len(tree.poles) >= MOST:
        return None
    spots = sorted(range(POST - HALF, HALF - POST + 1, 2), key=abs)
    for apart, x in ((apart, x) for apart in (6 * POST, 3 * POST) for x in spots):
        if all(abs(p.x - x) >= apart for p in tree.poles):
            top = min((f.under for f in tree.flats if f.over(x)), default=40)
            return tree._replace(poles=(*tree.poles, Pole(x, 0, top)))
    return None


def add_flat(tree):
    """One more platform, on a pole of its own: on top of the others, or else beside them. None if there is no room."""
    if len(tree.flats) >= MOST or len(tree.poles) >= MOST:
        return None
    high = sorted(tree.flats, key=lambda f: -f.top)
    spots = [(x, f.top) for f in high for x in (f.left + 10, f.right - 10, (f.left + f.right) // 2)]
    spots += [(x, 0) for x in sorted(range(-HALF + NARROW // 2, HALF - NARROW // 2 + 1, 6), key=abs)]
    for rise, room in ((40, CAT), (40, ROOM), (LOW, ROOM)):
        for x, bottom in spots:
            left = clamp(x - 20, -HALF, HALF - 40)
            new = Tree((*tree.poles, Pole(x, bottom, bottom + rise - THICK)), (*tree.flats, Flat(left, left + 40, bottom + rise)))
            if bottom + rise <= HIGH and len(faults(new)) <= len(faults(tree)) and not any(
                    abs(f.top - bottom - rise) < room and f.left < left + 40 and left < f.right for f in tree.flats) and all(
                    abs(p.x - x) >= 3 * POST or p.top <= bottom or p.bottom >= bottom + rise for p in tree.poles):
                return new
    return None


def middle(tree):
    """The same tree, with its middle in the middle."""
    ends = [f.left for f in tree.flats] + [f.right for f in tree.flats] + [p.x - POST for p in tree.poles] + [p.x + POST for p in tree.poles]
    by = (min(ends) + max(ends)) // 2
    return Tree(tuple(p._replace(x=p.x - by) for p in tree.poles),
                tuple(f._replace(left=f.left - by, right=f.right - by) for f in tree.flats))
