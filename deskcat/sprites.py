"""Pixel art, drawn in code. No Tk and no Windows calls in here.

A `Frame` describes what the cat looks like at one instant. `render` turns it into
a dict of (x, y) -> palette key, and `png` turns that into image bytes. Coats are
nothing but palettes: patterns come from which keys a coat gives its own colour.

Everything is drawn facing right and mirrored for left. Rows below GROUND hang over
the taskbar, which is how a tail or a paw can dangle in front of it.
"""

import math
import struct
import zlib
from functools import lru_cache
from typing import NamedTuple

W, H, GROUND = 56, 54, 48


class Frame(NamedTuple):
    pose: str
    step: int = 0
    eyes: str = "open"  # open closed happy wide half squint
    look: tuple[int, int] = (0, 0)  # -1..1 each way; +x is the way the cat faces
    mouth: str = "cat"  # cat open yawn tongue
    tail: int = 0  # -2..2
    ear: int = 0  # 1 while an ear twitches


# O outline, B base, D shade, S stripe, L belly, M muzzle, A ear, F foot, T tail tip,
# P pink, E eye, W eye glint, K mouth. In patches, 1 (dark) or 2 (orange) follows B, S, A or D;
# E1 is the pupil.
COATS = {
    "Ginger": dict(O="#5a2d1a", B="#f4a14c", D="#d67f33", S="#d9772b", L="#ffe6c4", M="#ffe6c4",
                   A="#f4a14c", F="#ffe6c4", T="#ffe6c4", P="#f58f8f", E="#3a2018", W="#ffffff", K="#7a2f2f"),
    "Grey tabby": dict(O="#2f3440", B="#a3abb8", D="#838c9b", S="#717a8a", L="#eceff4", M="#eceff4",
                       A="#a3abb8", F="#eceff4", T="#717a8a", P="#f2a0a8", E="#23303a", W="#ffffff", K="#7a3540"),
    "Tuxedo": dict(O="#15161c", B="#3d404d", D="#2a2c37", S="#3d404d", L="#f7f7fa", M="#f7f7fa",
                   A="#3d404d", F="#f7f7fa", T="#f7f7fa", P="#f2a0a8", E="#ffd75e", W="#fff9dc", K="#7a3540"),
    "Black": dict(O="#121218", B="#373745", D="#262631", S="#373745", L="#434353", M="#434353",
                  A="#373745", F="#373745", T="#373745", P="#d98a98", E="#b9e86b", W="#f6ffe0", K="#8a3d4a"),
    "Siamese": dict(O="#4a352c", B="#f3e3cb", D="#d8c0a0", S="#f3e3cb", L="#fbf2e2", M="#a8836b",
                    A="#7d5b4a", F="#7d5b4a", T="#7d5b4a", P="#e8a0a0", E="#2f6fb5", W="#ffffff", K="#5a2a2a"),
    "White": dict(O="#6b6470", B="#fbf8f6", D="#ddd5d6", S="#fbf8f6", L="#ffffff", M="#ffffff",
                  A="#fbf8f6", F="#ffffff", T="#fbf8f6", P="#f7a8b4", E="#3d4a5c", W="#ffffff", K="#8a4550"),
    "Calico": dict(O="#261915", B="#fdf6ec", D="#d8c8b8", S="#fdf6ec", L="#fffaf3", M="#fffaf3",
                   A="#6b5546", F="#fffaf3", T="#33271f", P="#ee9f9a", E="#a9c95a", E1="#221814", W="#fbffe6", K="#7a2f35",
                   B1="#745c4c", S1="#4a382e", A1="#836a59", D1="#3d2e26",
                   B2="#dd8b43", S2="#b9682a", A2="#dd8b43", D2="#b9682a"),
}


def colour(coat, key):
    """Keys inside a patch have its number added. Most coats have no patches, and ignore it."""
    return COATS[coat].get(key) or COATS[coat][key[0]]


# Where the head is in each pose, so effects can start there.
HEAD = {
    "sit": (31, 28), "groom": (31, 29), "hold": (31, 28), "walk": (38, 31), "run": (39, 32), "loaf": (36, 34), "belly": (41, 36),
    "sleep": (38, 41), "stretch": (40, 38), "crouch": (38, 38), "pounce": (39, 30),
    "fish": (38, 37), "bat": (38, 38), "scratch": (32, 22), "reach": (31, 23), "den": (28, 38), "eat": (40, 28), "beg": (28, 25), "held": (28, 24), "climb": (28, 25), "fall": (28, 28), "land": (35, 39),
}
POSES = tuple(HEAD)
BELLY_TILT = 77  # degrees clockwise the head is turned when the cat lies on its back; chosen by the user


# --- shapes: each returns a set of cells ---------------------------------------

def ellipse(cx, cy, rx, ry):
    return {(x, y)
            for x in range(math.floor(cx - rx), math.ceil(cx + rx) + 1)
            for y in range(math.floor(cy - ry), math.ceil(cy + ry) + 1)
            if ((x + .5 - cx) / rx) ** 2 + ((y + .5 - cy) / ry) ** 2 <= 1}


def polygon(*pts):
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    out = set()
    for x in range(math.floor(min(xs)), math.ceil(max(xs)) + 1):
        for y in range(math.floor(min(ys)), math.ceil(max(ys)) + 1):
            px, py, inside = x + .5, y + .5, False
            for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
                if (y1 > py) != (y2 > py) and px < (x2 - x1) * (py - y1) / (y2 - y1) + x1:
                    inside = not inside
            if inside:
                out.add((x, y))
    return out


def curve(points, r0, r1=None, n=28):
    """A Bezier through any number of control points, tapering from r0 to r1."""
    r1 = r0 if r1 is None else r1
    out = set()
    for i in range(n + 1):
        t, pts = i / n, list(points)
        while len(pts) > 1:
            pts = [(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for a, b in zip(pts, pts[1:])]
        r = r0 + (r1 - r0) * t
        out |= ellipse(*pts[0], r, r)
    return out


def above_ground(cells):
    return {c for c in cells if c[1] < GROUND}


class Grid:
    def __init__(self):
        self.px = {}

    def part(self, cells, key="B", *marks):
        """Fill cells and outline them. Marks are (cells, key) painted inside the part.

        The outline is dark against the background but only a shade darker where it
        crosses another part, which keeps a small sprite from looking like a cage.
        """
        for x, y in cells:
            for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if n not in cells:
                    under = self.px.get(n, "O")
                    self.px[n] = "O" if under == "O" else "D" + under[1:]
        for c in cells:
            self.px[c] = key
        for mark, k in marks:
            for c in mark & cells:
                if k not in "12":
                    self.px[c] = k
                elif self.px[c][0] in "BSA":  # a patch colours the fur, and leaves white parts white
                    self.px[c] = self.px[c][0] + k

    def dots(self, key, *cells):
        for c in cells:
            self.px[c] = key


class Turned(Grid):
    """A grid that turns what is drawn on it clockwise about a point.

    Shapes are turned before they are outlined, which keeps the outline a clean pixel wide.
    """

    def __init__(self, cx, cy, degrees):
        super().__init__()
        self.cx, self.cy = cx, cy
        self.cos, self.sin = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))

    def _turn(self, x, y, way=1):
        dx, dy = x + .5 - self.cx, y + .5 - self.cy
        return (math.floor(self.cx + dx * self.cos - way * dy * self.sin + 1e-6),
                math.floor(self.cy + way * dx * self.sin + dy * self.cos + 1e-6))

    def _all(self, cells):
        near = {(x + i, y + j) for x, y in (self._turn(*c) for c in cells) for i in (-1, 0, 1) for j in (-1, 0, 1)}
        return {c for c in near if self._turn(*c, -1) in cells}

    def part(self, cells, key="B", *marks):
        cells = self._all(cells)

        def beside(x, y):
            return sum(n in cells for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)))

        cells = {c for c in cells if beside(*c) > 1}  # no burrs, and no nicks
        cells |= {(x + 1, y) for x, y in cells if beside(x + 1, y) > 2} | {(x - 1, y) for x, y in cells if beside(x - 1, y) > 2}
        super().part(cells, key, *((self._all(m), k) for m, k in marks))

    def dots(self, key, *cells):
        if len(cells) > 5:
            super().dots(key, *self._all(set(cells)))
            return
        # A line of a few pixels breaks up at odd angles, so only its place is turned
        # exactly, and its shape to the nearest quarter.
        mx, my = cells[len(cells) // 2]
        x0, y0 = self._turn(mx, my)
        c, s = (round(self.cos), 0) if abs(self.cos) > abs(self.sin) else (0, round(self.sin))
        super().dots(key, *((x0 + (x - mx) * c - (y - my) * s, y0 + (x - mx) * s + (y - my) * c) for x, y in cells))


# --- body parts ----------------------------------------------------------------

def head(g, cx, cy, f):
    lx, ly = f.look
    twitch = 1 if f.ear else 0
    skull = ellipse(cx, cy, 9.6, 7)
    left = polygon((cx - 8.8, cy - 2), (cx - 7 - twitch * 2, cy - 11.4 + twitch), (cx - 1.6, cy - 5.6))
    right = polygon((cx + 8.8, cy - 2), (cx + 7, cy - 11.4), (cx + 1.6, cy - 5.6))
    inner = (polygon((cx - 7.4, cy - 4), (cx - 6.4 - twitch * 2, cy - 9 + twitch), (cx - 3.2, cy - 5.4))
             | polygon((cx + 7.4, cy - 4), (cx + 6.4, cy - 9), (cx + 3.2, cy - 5.4)))
    fx, fy = cx + lx, cy + ly  # shifting the face over a fixed skull reads as turning
    muzzle = ellipse(fx, fy + 3.6, 4.4, 2.7)
    brow = {(cx - 1, y) for y in range(cy - 7, cy - 3)} | {(cx, y) for y in range(cy - 7, cy - 3)}
    brow |= {(x, y) for x in (cx - 4, cx + 3) for y in range(cy - 6, cy - 3)}
    blaze = polygon((fx - .6, cy - 5), (fx + .6, cy - 5), (fx + 3.4, fy + 4), (fx - 3.4, fy + 4))
    mask = {c for c in skull | left | right if c[1] < cy + 2} - blaze
    streak = polygon((cx - 3.4, cy - 7.5), (cx + .4, cy - 7.5), (fx - .4, cy - 1), (fx - 2.6, cy - 1))
    cheeks = {(x, y) for x in (cx - 9, cx - 8, cx + 7, cx + 8) for y in (cy, cy + 2)}
    g.part(skull | left | right, "B", ((left | right) - ellipse(cx, cy + 1, 9, 7), "A"),
           (inner - ellipse(cx, cy + .6, 8, 6.4), "P"), (brow, "S"), (cheeks, "S"),
           (mask, "1"), (streak | ellipse(cx + 7.4, cy + 2.6, 3, 2.8), "2"), (muzzle, "M"))

    for ex, inward in ((fx - 6, 1), (fx + 4, -1)):  # open eyes are 3 wide, growing toward the nose
        if f.eyes in ("open", "wide"):
            top = fy - 2 if f.eyes == "wide" else fy - 1
            left = ex if inward > 0 else ex - 1
            g.dots("E", *[(left + i, y) for i in range(3) for y in range(top, fy + 2)])
            g.dots("E1", *[(left + 1, y) for y in range(top, fy + 2)])
            g.dots("W", (left, top))
        elif f.eyes == "half":
            g.dots("O", (ex - (inward > 0), fy), (ex, fy), (ex + 1, fy), (ex + 1 + (inward < 0), fy))
            g.dots("E", (ex, fy + 1), (ex + 1, fy + 1))
        elif f.eyes == "closed":
            g.dots("O", (ex - 1, fy), (ex, fy + 1), (ex + 1, fy + 1), (ex + 2, fy))
        elif f.eyes == "happy":
            g.dots("O", (ex - 1, fy + 1), (ex, fy), (ex + 1, fy), (ex + 2, fy + 1))
        elif f.eyes == "squint":
            tip, back = (ex + 1, ex) if inward > 0 else (ex, ex + 1)
            g.dots("O", (back, fy - 1), (tip, fy), (back, fy + 1))

    if f.eyes in ("happy", "closed", "squint"):
        g.dots("P", (fx - 7, fy + 3), (fx - 6, fy + 3), (fx + 5, fy + 3), (fx + 6, fy + 3))
    g.dots("P", (fx - 1, fy + 2), (fx, fy + 2))
    if f.mouth == "yawn":
        g.part(ellipse(fx, fy + 4.6, 2.4, 2.4), "K", (ellipse(fx, fy + 6, 1.6, 1.4), "P"))
        g.dots("P", (fx - 1, fy + 1), (fx, fy + 1))
    elif f.mouth == "open":
        g.dots("K", (fx - 1, fy + 3), (fx, fy + 3), (fx - 1, fy + 4), (fx, fy + 4))
    else:
        g.dots("K", (fx - 2, fy + 3), (fx - 1, fy + 4), (fx, fy + 4), (fx + 1, fy + 3))
        if f.mouth == "tongue":
            g.dots("P", (fx - 1, fy + 5), (fx, fy + 5))


def tail(g, *pts, r=1.7):
    whole = curve(pts, r, r * .85)
    tip = {c for c in whole if math.dist((c[0] + .5, c[1] + .5), pts[-1]) < 3.6}
    rings = {c for c in whole if int(math.dist(c, pts[0])) % 5 == 3}
    g.part(whole, "B", (rings, "S"), (whole, "1"), (tip, "T"))


def leg(hip, foot, r=1.8):
    cells = above_ground(curve((hip, foot), r))
    return cells, {c for c in cells if c[1] >= foot[1] - 1}


def stripes(*xs, top, length=4):
    return {(x + d, y) for x in xs for d in (0, 1) for y in range(top, top + length)}


def markings(*xs, top, length=4):
    """Markings for a body seen from the side: stripes at xs, and a calico's patches around them."""
    a, z = xs[0], xs[-1]
    return ((stripes(*xs, top=top, length=length), "S"),
            (ellipse((a + z) / 2 + 1, top + 2, (z - a) / 2 + 4, 5.4), "2"),
            (ellipse(a - 1, top + 6, 5, 4.6) | ellipse(z + 3.5, top + 1, 3.4, 5), "1"),
            (ellipse(a - 1.5, top + 8, 1.8, 2.2), "2"))


# The patches that show past a white belly, on a cat seen from the front.
FRONT = (ellipse(22, 38, 4, 5), "1"), (ellipse(34, 41, 4, 4), "2"), (ellipse(34, 35, 3, 3), "1")


# --- poses ---------------------------------------------------------------------

def _seated(g, f):
    """Haunches, chest and paws, with the tail hanging over the edge of the taskbar."""
    s = f.tail
    tail(g, (22, 45), (15, 46), (15 + s * .4, 49), (13 + s, 52))
    haunch = above_ground(ellipse(27.5, 42.5, 8, 6.6))
    chest = above_ground(ellipse(30.5, 38, 6, 9.5))
    g.part(haunch | chest, "B", *markings(21, 24, top=38), (ellipse(33, 39, 3.6, 7), "L"))


def sit(g, f):
    _seated(g, f)
    for x in (29, 34):
        g.part(above_ground(ellipse(x, 47, 2.4, 2.2)), "F")
    head(g, *HEAD["sit"], f)


def groom(g, f):
    _seated(g, f)
    g.part(above_ground(ellipse(29, 47, 2.4, 2.2)), "F")
    hx, hy = HEAD["groom"]
    bob = f.step % 2
    head(g, hx, hy + bob, f)
    paw = curve(((36, 42), (40, 40), (37, 35 + bob * 2)), 1.9)
    g.part(paw, "B", (ellipse(37, 35 + bob * 2, 2.6, 2.6), "F"))


def hold(g, f):
    """Sitting up with something in the paws; step lifts them. The thing itself is not drawn."""
    y = 42 - f.step
    g.part(curve(((34, 38), (40, 40 - f.step), (44, y - 1)), 1.7), "D")
    _seated(g, f)
    g.part(above_ground(ellipse(29, 47, 2.4, 2.2)), "F")
    head(g, *HEAD["hold"], f)
    arm = curve(((32, 40), (35, 45 - f.step), (41, y)), 1.9)
    g.part(arm, "B", (ellipse(41, y, 2.6, 2.4), "F"))


def _step(phase, reach):
    """(forward, up) of a paw: planted while it slides back under the body, lifted to swing forward."""
    return reach * math.cos(phase), max(0, -math.sin(phase)) * 2.4


def _trot(g, f, reach, body, hips, shoulders, bob):
    phase = f.step / 8 * math.tau
    by = body[1] + bob
    for near in (False, True):
        cells, feet = set(), set()
        for x, offset in ((hips, 0), (shoulders, math.pi)):
            p = phase + offset + (0 if near else math.pi)
            forward, up = _step(p, reach)
            foot = (x + forward, GROUND - 1.2 - up)
            c, t = leg((x, by + 2), foot)
            cells, feet = cells | c, feet | t
        if near:
            trunk = ellipse(body[0], by, *body[2:])
            g.part(cells | trunk, "B", *markings(20, 24, 28, top=by - 5),
                   (ellipse(body[0] + 1, by + 5, 8, 2.6) - cells, "L"), (feet, "F"))
        else:
            g.part(cells, "D")


def walk(g, f):
    bob = 1 if f.step % 4 in (1, 2) else 0
    tail(g, (17, 37 + bob), (9, 36), (11 + f.tail * .5, 28), (7 + f.tail, 22))
    _trot(g, f, 3.2, (27, 38, 11, 5.6), 20, 33, bob)
    head(g, HEAD["walk"][0], HEAD["walk"][1] + bob, f)


# A gallop, by step: how high the cat is, where its hips and shoulders are, how far its back is arched, and (forward, up)
# of the hind and the front paws from there. A paw on the ground goes back by an eighth of STRIDE each step, so it doesn't skate.
STRIDE = 48  # cells covered by the eight steps
GALLOP = (
    (3, 16, 35, -1, (-10, 1), (11, 2)),  # all stretched out, in the air
    (1, 17, 35, 0, (-8, 5), (9, 0)),  # the front paws land
    (0, 19, 34, 1, (-3, 5), (4, 0)),
    (1, 20, 33, 3, (1, 4), (-1, 0)),  # and push off
    (3, 21, 32, 4, (5, 1), (2, 3)),  # gathered up, in the air
    (1, 20, 33, 3, (9, 0), (5, 6)),  # the hind paws land
    (0, 19, 34, 1, (4, 0), (6, 6)),
    (1, 17, 35, 0, (0, 0), (10, 5)),  # and push off
)


def run(g, f):
    lift, hip, shoulder, arch, hind, front = GALLOP[f.step % 8]
    fore, aft = (hind[1] == 0) - (front[1] == 0), 38 - lift  # it rocks: the end that lands is the lower
    hy, sy = aft + (fore > 0), aft + (fore < 0)
    mid = (hip + shoulder) / 2
    tail(g, (hip - 2, hy - 2), (hip - 9, hy - 1 - arch), (hip - 10, hy - 9 + arch * 2), (hip - 13 - arch / 2, hy - 8 + arch * 2))
    for near in (False, True):
        cells, feet = set(), set()
        for x, y, (forward, up), knee in ((hip, hy, hind, 2), (shoulder, sy, front, -1)):
            behind = 0 if near else -3 if up == 0 else 4 if arch > 2 else 2  # the pair doesn't move quite as one
            foot = (x + forward + behind, GROUND - 1.2 - up - (lift if up else 0))
            c = above_ground(curve(((x, y + 1), (x + forward * .4 + knee, y + 6), foot), 2.6, 1.7))
            cells, feet = cells | c, feet | {q for q in c if math.dist((q[0] + .5, q[1] + .5), foot) < 2.4}
        if near:
            trunk = curve(((hip, hy), (mid, (hy + sy) / 2 - arch * 1.6), (shoulder, sy)), 5.2 + arch * .15)
            top = round(hy - 5 - arch * .6)
            g.part(cells | trunk, "B", *markings(hip + 1, round(mid) - 1, shoulder - 5, top=top),
                   (ellipse(mid + 1, hy + 5 - arch, 7, 2) - cells, "L"), (feet, "F"))
        else:
            g.part(cells, "D")
    head(g, round(shoulder + 5), sy - 6, f)


def loaf(g, f):
    b = f.step % 2 * .5
    g.part(above_ground(ellipse(27, 42.5 - b, 12.5, 7 + b)), "B",
           *markings(18, 22, 26, top=35, length=5), (ellipse(37, 45, 4, 4), "L"))
    tail(g, (15, 45), (17, 47), (22, 46.2), (27 + f.tail * .5, 45.8), r=1.6)
    head(g, *HEAD["loaf"], f)


def belly(g, f):
    """On its back with its paws in the air: an offer to rub the belly. Odd steps kick."""
    k = (0, 1, 0, -1)[f.step % 4]
    tail(g, (13, 45), (8, 46), (4, 44 - f.tail * .5), (3, 40 - f.tail))
    for x, foot in ((17, 14 - k), (30, 29 + k)):  # the far legs
        far = curve(((x, 40), (foot, 32 + k)), 1.8)
        g.part(far, "S", ({c for c in far if c[1] <= 33 + k}, "F"))
    trunk = above_ground(ellipse(23, 42.5, 13, 6.4))
    g.part(trunk, "B", *markings(15, 20, 25, top=45, length=3), (ellipse(23, 39.4, 9.6, 4), "L"))
    for x, foot in ((14, 9 + k), (33, 35 - k)):
        near = curve(((x, 42), (foot, 33 - k)), 2)
        g.part(near, "B", ({c for c in near if c[1] <= 34 - k}, "F"))
    hx, hy = HEAD["belly"]
    turned = Turned(hx, hy, BELLY_TILT)
    head(turned, hx, hy, f._replace(look=(0, 0)))
    drop = GROUND - max(y for _, y in turned.px)  # rest it on the floor, whichever way it points
    g.px.update({(x, y + drop): k for (x, y), k in turned.px.items()})


def sleep(g, f):
    b = f.step % 2
    g.part(above_ground(ellipse(27, 43.5 - b * .5, 13.5, 6.4 + b * .5)), "B",
           *markings(18, 22, 26, top=37 - b, length=5))
    hx, hy = HEAD["sleep"]
    head(g, hx, hy, f)
    g.px = {c: k for c, k in g.px.items() if c[1] <= GROUND}
    tail(g, (15, 44), (17, 47.4), (26, 46.4), (31, 45.6), r=1.8)


def stretch(g, f):
    d = f.step % 2
    tail(g, (18, 37), (12, 33), (15 + f.tail * .4, 27), (11 + f.tail, 22))
    hind, feet = leg((20, 40), (19, GROUND - 1.2), 2.2)
    trunk = curve(((21, 38), (28, 39), (36, 44)), 5.6, 3.6)
    arm = above_ground(curve(((34, 45), (48 + d, 46.4)), 1.8))
    g.part(above_ground(hind | trunk | arm), "B", *markings(18, 22, 26, top=32, length=5),
           (feet | {c for c in arm if c[0] >= 46}, "F"))
    hx, hy = HEAD["stretch"]
    head(g, hx, hy + d, f)


def crouch(g, f):
    w = (0, 1, 0, -1)[f.step % 4]  # the bum wiggle
    tail(g, (16 + w, 42), (10, 45), (7, 44), (4, 41 + f.tail))
    hind = ellipse(20 + w, 41, 7, 6.4)
    trunk = ellipse(28, 43, 11, 5)
    g.part(above_ground(hind | trunk), "B", *markings(17 + w, 21 + w, 26, top=35, length=5))
    for x in (33, 39):
        g.part(above_ground(ellipse(x, 47, 2.6, 2)), "F")
    head(g, *HEAD["crouch"], f)


def bat(g, f):
    """Crouching, with a paw flicked out in front."""
    crouch(g, f._replace(step=0))
    lift = (0, 2, 3, 1)[f.step % 4]
    arm = curve(((42, 43), (47, 46 - lift), (51, 44 - lift)), 1.8)
    g.part(arm, "B", ({c for c in arm if c[0] >= 48}, "F"))


def eat(g, f):
    """Leaning over a bowl, which stands in front of the cat: only the chin may dip behind its rim."""
    tail(g, (16, 43), (10, 45), (7, 43), (4, 40 + f.tail))
    dip = (0, 1, 3, 1)[f.step % 4]
    cx, cy = HEAD["eat"]
    g.part(above_ground(curve(((33, 39), (33.5, 47)), 2.4, 2)), "D")
    body = above_ground(ellipse(19, 41, 7.4, 7) | curve(((20, 40), (28, 38), (35, 32 + dip * .5)), 6.6, 5.4))
    g.part(body, "B", *markings(16, 20, 25, top=33, length=5))
    g.part(above_ground(ellipse(22, 47, 3.4, 2)), "F")
    leg = above_ground(curve(((30, 40), (30, 47)), 2.6, 2.2))
    g.part(leg, "B", ({c for c in leg if c[1] >= 45}, "F"))
    head(g, cx, cy + dip, f)


def beg(g, f):
    """Up on the hind legs, paws waving at something overhead."""
    k = (0, 2, 0, -2)[f.step % 4]
    tail(g, (30, 44), (38, 47), (42, 42), (41 + f.tail, 36))
    trunk = above_ground(curve(((28, 33), (28, 42)), 5, 6.6))
    g.part(trunk, "B", *FRONT, (ellipse(28, 40, 3.6, 6), "L"))
    for x in (23.5, 32.5):
        g.part(above_ground(ellipse(x, 47, 3, 2.2)), "F")
    head(g, *HEAD["beg"], f)
    for d in (-1, 1):
        arm = curve(((28 + d * 5, 35), (28 + d * 12, 34), (28 + d * 13, 25 + d * k)), 1.9)
        g.part(arm, "B", ({c for c in arm if c[1] <= 26 + d * k}, "F"))


def _upright(g, f):
    """Standing on the hind legs, seen from the side, for arms to be added to."""
    tail(g, (18, 43), (11, 46), (7, 43), (6 + f.tail * .5, 37))
    g.part(above_ground(ellipse(27, 46.8, 3.6, 2)), "D")
    trunk = above_ground(curve(((21, 41.5), (26, 36), (31, 31)), 6.4, 4.6))
    g.part(trunk, "B", *markings(17, 21, top=36), (ellipse(31, 38, 3.4, 7), "L"))
    g.part(above_ground(ellipse(23, 46.8, 4, 2)), "F")


def _arm(g, x, y, key):
    arm = curve(((31, 34), ((31 + x) / 2 + 1, (34 + y) / 2 + 3), (x, y)), 1.9)
    g.part(arm, key, (ellipse(x, y, 2.8, 2.6), "F"))


def scratch(g, f):
    """Paws on a pole, which is 17 cells in front, raking down it in turns."""
    def paw(step):
        u = step % 8 / 8
        return (44.5, 17 + 12 * u / .7) if u < .7 else (42, 29 - 12 * (u - .7) / .3)

    _arm(g, *paw(f.step + 4), "D")
    _upright(g, f)
    head(g, *HEAD["scratch"], f)
    _arm(g, *paw(f.step), "B")


REACH = (38, 27), (38, 18), (42, 15), (45, 19)  # where the paw is as it swipes


def reach(g, f):
    """Standing up to swipe at something overhead."""
    _arm(g, 39, 30, "D")
    _upright(g, f)
    head(g, *HEAD["reach"], f)
    _arm(g, *REACH[f.step % 4], "B")


def den(g, f):
    """Lying in a doorway: only the head and front paws show, and the house hides the rest."""
    cx, cy = HEAD["den"]
    head(g, cx, cy + f.step % 2, f)
    for x in (cx - 6, cx + 6):
        g.part(above_ground(ellipse(x, 47, 3, 2)), "F")


def pounce(g, f):
    tail(g, (17, 39), (11, 38), (8, 32), (3, 33))
    g.part(curve(((34, 38), (45, 40)), 1.7), "D")
    trunk = curve(((21, 39), (28, 35), (35, 35)), 5.4, 5)
    back = curve(((19, 41), (11, 46)), 2.2, 1.7)
    front = curve(((36, 37), (48, 36)), 1.9)
    g.part(trunk | back | front, "B", *markings(19, 23, 27, top=31, length=5),
           ({c for c in front if c[0] >= 46} | {c for c in back if c[0] <= 12}, "F"))
    head(g, *HEAD["pounce"], f)


def fish(g, f):
    """Lying at the edge, one paw swiping at whatever is on the taskbar."""
    tail(g, (16, 43), (10, 45), (8, 40), (5, 37 + f.tail))
    g.part(above_ground(ellipse(27, 43, 12.5, 6.4)), "B", *markings(18, 22, 26, top=36, length=5))
    swing = (-3, 0, 3, 0)[f.step % 4]
    head(g, *HEAD["fish"], f)
    arm = curve(((44, 44), (46, 47), (45 + swing, 51)), 1.8)
    g.part(arm, "B", (ellipse(45 + swing, 51.4, 2.6, 2.2), "F"))


def held(g, f):
    """Hanging from the scruff, back end swinging behind the motion."""
    s = f.step * 2
    tail(g, (28 + s, 43), (30 + s, 48), (34 + s * 2, 48), (36 + s * 2, 44))
    trunk = curve(((28, 32), (28, 36), (28 + s, 41)), 5, 5.8)
    legs = curve(((25 + s, 43), (24 + s * 1.6, 49)), 2) | curve(((31 + s, 43), (32 + s * 1.6, 49)), 2)
    g.part(trunk | legs, "B", *FRONT, (ellipse(28 + s * .6, 38, 3.4, 6), "L"), ({c for c in legs if c[1] >= 48}, "F"))
    for x, d in ((23, -1), (33, 1)):
        arm = curve(((x, 33), (x + d * 1.5 + s * .3, 38)), 1.8)
        g.part(arm, "B", ({c for c in arm if c[1] >= 37}, "F"))
    head(g, *HEAD["held"], f)


def climb(g, f):
    """Seen from behind, hauling itself up the front of a window."""
    k = (0, 2, 0, -2)[f.step % 4]
    limbs = [curve(((28 + d * 4, 34), (28 + d * 13, 34), (28 + d * 13, 22 + d * k)), 1.9) for d in (-1, 1)]
    limbs += [curve(((28 + d * 4, 42), (28 + d * 9, 42), (28 + d * 8, 47 - d * k)), 2) for d in (-1, 1)]
    paws = {c for i, limb in enumerate(limbs) for c in limb
            if (c[1] <= 23 + (-1, 1)[i % 2] * k if i < 2 else c[1] >= 46 - (-1, 1)[i % 2] * k)}
    legs = set().union(*limbs)
    spine = {(x, y) for y0 in (34, 37, 40) for x in range(25, 31) for y in (y0,)}
    g.part(curve(((28, 31), (28, 42)), 5, 6) | legs, "B", (spine, "S"),
           (ellipse(26, 36, 5, 5), "2"), (ellipse(31, 41, 5, 5) | ellipse(31, 32, 4, 3), "1"), (paws, "F"))
    tail(g, (28, 44), (28, 48), (29 + f.tail, 49), (29 + f.tail * 2, 51))
    cx, cy = HEAD["climb"]
    ears = (polygon((cx - 8.8, cy - 2), (cx - 7, cy - 11.4), (cx - 1.6, cy - 5.6))
            | polygon((cx + 8.8, cy - 2), (cx + 7, cy - 11.4), (cx + 1.6, cy - 5.6)))
    skull = ellipse(cx, cy, 9.6, 7)
    g.part(skull | ears, "B", (ears - skull, "A"), (stripes(cx - 5, cx - 1, cx + 3, top=cy - 5), "S"),
           (skull | ears, "1"), (ellipse(cx + 3, cy - 3, 3.4, 5), "2"), (ellipse(cx - 7, cy + 3, 3, 3), "2"))


def fall(g, f):
    k = f.step % 2
    tail(g, (28, 36), (38, 34), (42, 28), (40 + k * 2, 21))
    limbs = [curve(((28 + dx * 5, 37 + dy * 2), (28 + dx * (13 + k), 38 + dy * 7)), 2)
             for dx in (-1, 1) for dy in (-1, 1)]
    legs = set().union(*limbs)
    g.part(ellipse(28, 38, 8, 6) | legs, "B", *FRONT, (ellipse(28, 39, 4.6, 4), "L"),
           ({c for c in legs if abs(c[0] + .5 - 28) > 11}, "F"))
    head(g, *HEAD["fall"], f)


def land(g, f):
    tail(g, (15, 43), (9, 42), (7, 36), (3, 35))
    g.part(above_ground(ellipse(27, 44.5, 14.5, 5)), "B", *markings(18, 22, 26, top=39, length=4))
    for x in (30, 42):
        g.part(above_ground(ellipse(x, 47, 3, 1.8)), "F")
    head(g, *HEAD["land"], f)


_DRAW = {name: globals()[name] for name in POSES}


@lru_cache(maxsize=512)
def render(frame, flip=False):
    g = Grid()
    _DRAW[frame.pose](g, frame)
    return {(W - 1 - x if flip else x, y): k for (x, y), k in g.px.items()}


# --- effects that float off the cat --------------------------------------------

ICONS = {
    "heart": (dict(r="#ff5d7a", w="#ffd0d9", o="#8f2540"), """
.oo.oo.
orrorro
orwrrro
orrrrro
.orrro.
..oro..
...o..."""),
    "cracked": (dict(r="#ff5d7a", w="#ffd0d9", o="#8f2540"), """
..ooo.ooo..
.orrroorrro.
orwrrorrrrro
orwrrrorrrro
orrrrorrrrro
.orrrrorrro.
..orrorrro..
...orrorro..
....orroo...
.....oo....."""),
    "heartleft": (dict(r="#ff5d7a", w="#ffd0d9", o="#8f2540"), """
..ooo..
.orrro.
orwrro.
orwrrro
orrrro.
.orrrro
..orro.
...orro
....oo."""),
    "heartright": (dict(r="#ff5d7a", o="#8f2540"), """
.ooo..
orrro.
orrrro
.orrro
orrrro
.orro.
orrro.
.oro..
.oo..."""),
    "z": (dict(z="#ffffff", o="#4a5a8a"), """
oooooo
ozzzzo
ooozzo
.ozzo.
ozzooo
ozzzzo
oooooo"""),
    "letter": (dict(w="#fffaf0", o="#4a2f2a", r="#d9604f"), """
ooooooooo
oowwwwwoo
owowwwowo
owworowwo
owwwwwwwo
ooooooooo"""),
    "file": (dict(w="#ffffff", o="#44556b", b="#8fb0d6"), """
ooooo..
owwwoo.
owwwwoo
owbbbwo
owwwwwo
owbbbwo
owwwwwo
ooooooo"""),
    "drop": (dict(b="#8fd3ff", w="#e6f7ff", o="#2f6f9f"), """
..o..
.obo.
obbbo
owbbo
.ooo."""),
    "fibre": (dict(c="#e2c391", d="#c29b63"), """
c.
cd
.d"""),
    "alert": (dict(y="#ffd84a", o="#6b4a10"), """
oooo
oyyo
oyyo
oyyo
oooo
oyyo
oooo"""),
}


@lru_cache(maxsize=None)
def icon(kind):
    colours, art = ICONS[kind]
    rows = art.strip("\n").split("\n")
    return len(rows[0]), len(rows), {(x, y): colours[c] for y, row in enumerate(rows)
                                     for x, c in enumerate(row) if c != "."}


# --- encoding ------------------------------------------------------------------

def encode_png(w, h, cells, scale):
    """RGBA PNG from (x, y) -> '#rrggbb', every cell blown up to scale x scale pixels."""
    clear, rows = bytes(4 * scale), []
    solid = {c: (bytes.fromhex(c[1:]) + b"\xff") * scale for c in set(cells.values())}
    for y in range(h):
        line = b"".join(solid[cells[x, y]] if (x, y) in cells else clear for x in range(w))
        rows.append((b"\0" + line) * scale)

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    header = struct.pack(">IIBBBBB", w * scale, h * scale, 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(b"".join(rows), 1)) + chunk(b"IEND", b""))


def frame_cells(frame, coat, flip=False):
    return W, H, {c: colour(coat, k) for c, k in render(frame, flip).items()}


def frame_png(frame, coat, scale, flip=False):
    return encode_png(*frame_cells(frame, coat, flip), scale)


def icon_png(kind, scale):
    return encode_png(*icon(kind), scale)
