"""What the cat does. No Tk and no Windows calls, so it can be simulated in tests.

Each behaviour is a generator that yields one `Frame` per tick. `update` advances the
current one, swaps it out when something more interesting happens, and picks another
when it finishes. Positions are physical pixels on the desktop; (x, y) is the spot on
the floor between the cat's paws. Sizes and speeds are in cells (sprite pixels) and
get multiplied by `scale`.
"""

import math
import random
from dataclasses import dataclass, field
from typing import NamedTuple

from .inbox import Message
from .sprites import Frame, GROUND, HEAD, REACH, STRIDE, W
from .trees import BATTED, KNOB, LINE, ORIGINAL, SNAP, Tree, clamp, hook, outlines, posts

GRAVITY = 520  # cells/s^2
PAW = 17  # cells from the cat's middle to its swiping paw
BALL = 4  # radius of the ball, in cells
AWAY = 180  # seconds without input before the cat gives up on you and sleeps
SCRUFF = GROUND - 20  # how far the feet hang below the cursor when held
ASLEEP = "nap", "focus"
FLOP = 5  # clicks in a row that make the cat roll over
MARGIN = 16  # cells kept between the cat and the ends of the taskbar
FAR = 150  # cells; anything nearer is not worth running for


class Ledge(NamedTuple):
    """A visible stretch of a window's top or bottom edge."""
    window: int | str  # its handle, or minus that for the bottom edge; "tree0", "tree1"... for the tree's platforms
    left: float
    right: float
    y: float
    bottom: float  # of the window
    origin: float  # the window's left side, to tell when it is being moved
    button: float | None = None  # x of the minimise button, if the cat may press it


@dataclass
class Toy:
    """A taskbar icon in the cat's paws: where it belongs and where it is, by its centre."""
    home: tuple[float, float]
    x: float
    y: float


def tree_ledges(x, floor, scale, tree=ORIGINAL):
    """The tree's platforms work just like the edges of windows."""
    return tuple(Ledge(f"tree{i}", x + f.left * scale, x + f.right * scale, floor - f.top * scale, floor, x)
                 for i, f in enumerate(tree.flats))


def on_tree(window):
    return isinstance(window, str)


@dataclass
class Ball:
    x: float
    y: float  # of its underside
    vx: float = 0
    vy: float = 0
    turn: float = 0  # radians
    held: bool = False  # by the user
    thrown: bool = False  # by the user, and not yet noticed by the cat
    carried: bool = False  # by the cat
    perch: int | None = None  # the ledge it last landed on, or None for the taskbar
    origin: float = 0  # where that ledge's window was
    through: set = field(default_factory=set)  # furniture it is in front of, until it has left it
    solids: dict = field(default_factory=dict)  # where the furniture was: {kind: x}
    stuck: float = 0  # seconds it has been caught between things
    tree: Tree = ORIGINAL  # the one standing there

    def _under(self, ledges, y):
        """The highest place the ball can land in falling from its height to y: a window's bottom, or the tree."""
        return min((l for l in ledges if (on_tree(l.window) or l.window < 0)
                    and self.y <= l.y <= y and l.left <= self.x <= l.right), key=lambda l: l.y, default=None)

    def _ride(self, ledges):
        """Go where the window goes, or fall if its edge is gone from underneath."""
        for l in ledges:
            if l.window == self.perch and l.left <= self.x + l.origin - self.origin <= l.right:
                self.x += l.origin - self.origin
                self.origin = l.origin
                if self.vy == 0:  # lying on it, not in the middle of a bounce
                    self.y = l.y
                return
        self.perch = None

    def _touching(self, kind, x, floor, scale):
        """[(nx, ny, depth)] for each part of a piece of furniture that the ball is in, in cells, with y upwards."""
        at = (self.x - x) / scale, (floor - self.y) / scale + BALL
        half, high = (self.tree.half, self.tree.height) if kind == "tree" else (26, 51)
        if abs(at[0]) > half + 1 + BALL or at[1] > high + 1 + BALL:
            return []
        return [hit for shape in (outlines(self.tree) if kind == "tree" else SHAPES[kind]) if (hit := _overlap(shape, *at))]

    def update(self, dt, left, right, floor, scale, ledges=(), solids=()):
        """solids is the furniture: [(kind, x)]."""
        now, was = dict(solids), self.solids
        self.solids = now
        far = 40 * scale  # further than that it was put somewhere else, not pushed
        was = {k: was[k] if k in was and abs(x - was[k]) < far else None for k, x in now.items()}
        touching = {k for k, x in now.items() if self._touching(k, x, floor, scale)}
        if self.held or self.carried:
            self.perch, self.through, self.stuck = None, touching, 0
            return
        self.through = self.through & touching | {k for k in touching if was[k] is None}
        if self.perch is not None:
            self._ride(ledges)
        before, start = self.x, (self.x, self.y)
        pushed = max((abs(now[k] - x) for k, x in was.items() if x is not None), default=0)
        path = (math.hypot(self.vx, self.vy) + GRAVITY * scale * dt) * dt + pushed
        steps = min(40, max(1, math.ceil(path / (BALL * scale / 2)))) if solids and dt else 1  # so as not to jump through a wall
        for i in range(steps):
            self._move(dt / steps, left, right, floor, scale, ledges)
            for kind, x in now.items():
                if kind not in self.through:
                    old = x if was[kind] is None else was[kind]
                    self._bounce(kind, old + (x - old) * (i + 1) / steps, (x - old) / dt if dt else 0, floor, scale)
            self.x, self.y = self._between(left, right, scale), min(self.y, floor)
        # Squeezed against something, or caught between two things, it slips out in front of them.
        self.through |= {k for k, x in now.items() if any(depth > 1 for *_, depth in self._touching(k, x, floor, scale))}
        resting = self.perch is not None or self.y >= floor
        self.stuck = 0 if resting or math.dist(start, (self.x, self.y)) > 10 * scale * dt else self.stuck + dt
        if self.stuck > .7:
            self.stuck = 0
            self.through |= touching
        self.turn += (self.x - before) / (BALL * scale)

    def _between(self, left, right, scale):
        r = BALL * scale
        return clamp(self.x, left + r, max(left + r, right - r))

    def _move(self, dt, left, right, floor, scale, ledges):
        self.vy += GRAVITY * scale * dt
        self.x += self.vx * dt
        ledge = self._under(ledges, self.y + self.vy * dt) if self.vy > 0 else None
        self.y += self.vy * dt
        if ledge and ledge.y < floor:
            floor = ledge.y
        else:
            ledge = None
        if (inside := self._between(left, right, scale)) != self.x:
            self.x = inside
            self.vx *= -.7
        if self.y >= floor:
            self.y = floor
            self.perch, self.origin = (ledge.window, ledge.origin) if ledge else (None, 0)
            self.vy = -.55 * self.vy if self.vy > 45 * scale else 0
            self.vx *= math.exp(-1.1 * dt)
            if abs(self.vx) < 3 * scale:
                self.vx = 0

    def _bounce(self, kind, x, speed, floor, scale):
        """Off a piece of furniture that is itself moving at this speed."""
        for nx, ny, depth in self._touching(kind, x, floor, scale):
            self.x += nx * depth * scale
            self.y -= ny * depth * scale
            into = -((self.vx - speed) * nx - self.vy * ny)
            if into > 0:
                into *= 1.55 if into > 45 * scale else 1
                self.vx += into * nx
                self.vy -= into * ny
            if ny > .999:  # on the very top of the roof, or the edge of the platform: the cat couldn't get it there
                self.vx += math.copysign(2 * scale, self.x - x)


# The outlines of the other furniture as it is drawn, in cells from the middle of its base, y upwards and clockwise.
SHAPES = {
    "house": (((-20, 0), (-20, 24), (20, 24), (20, 0)), ((-26, 24), (-26, 25), (0, 51), (26, 25), (26, 24))),
    # Full to the brim, and higher at the back, so that the ball rolls off towards the middle of the taskbar.
    "food": (((-8, 0), (-10, 5), (-10, 11), (10, 7), (10, 5), (8, 0)),),
    "water": (((-8, 0), (-10, 5), (-10, 7), (10, 11), (10, 5), (8, 0)),),
}


def _overlap(shape, x, y):
    """How a ball at (x, y) is in a convex shape: which way is out, and how far. None if it isn't."""
    nearest, best = None, -math.inf
    for (ax, ay), (bx, by) in zip(shape, shape[1:] + shape[:1]):
        ex, ey = bx - ax, by - ay
        size = math.hypot(ex, ey)
        nx, ny = -ey / size, ex / size
        out = (x - ax) * nx + (y - ay) * ny
        if out >= BALL:
            return None
        if out > best:
            best = out
            u = clamp(((x - ax) * ex + (y - ay) * ey) / size ** 2, 0, 1)
            nearest = nx, ny, x - ax - ex * u, y - ay - ey * u
    nx, ny, dx, dy = nearest
    if best > 0 and (d := math.hypot(dx, dy)) > best + 1e-9:  # next to a corner
        return (dx / d, dy / d, BALL - d) if d < BALL else None
    return (nx, ny, BALL - best) if BALL - best > 1e-9 else None


class Dangle:
    """The ball on a rope under one of the tree's platforms. Everything in here is in cells.

    The rope is a chain of points that remember where they were, so their speed is implied
    (Verlet integration). Links only pull, which is what lets the rope go slack.
    """

    LINKS, STEP = 6, 1 / 120

    def __init__(self):
        self.points = []  # [x, y, previous x, previous y], from the hook to the ball
        self.scale, self.spare = 1, 0.0
        self.held = None  # where the user is holding the ball, in pixels
        self.still = True
        self.perch = None  # the platform it hangs from
        self.walls = -math.inf, math.inf  # the poles, from the hook
        self.met = None  # where this ball and the loose one last were, one after the other

    @property
    def x(self):
        return self.points[-1][0] * self.scale

    @property
    def y(self):
        return self.points[-1][1] * self.scale

    def update(self, dt, x, floor, scale, tree=ORIGINAL):
        """The tree must have a hook."""
        spot = hook(tree)
        self.perch, self.walls = f"tree{spot.flat}", (spot.low - spot.x, spot.high - spot.x)
        self._swing(dt, (x / scale + spot.x, floor / scale - spot.y), scale)

    def _swing(self, dt, hook, scale):
        if scale != self.scale or not self.points or math.dist(hook, self.points[0][:2]) > 3 * LINE:
            self.scale = scale
            self.met = None
            self.points = [[hook[0], hook[1] + LINE * i / self.LINKS] * 2 for i in range(self.LINKS + 1)]
        if self.still and not self.held and hook == tuple(self.points[0][:2]):
            return
        start = self.points[0][:2]
        self.spare = min(.1, self.spare + dt)
        steps = int(self.spare / self.STEP)
        self.spare -= steps * self.STEP
        for i in range(steps):  # move the hook smoothly, or dragging the tree would jerk the rope
            u = (i + 1) / steps
            self._step([a + (b - a) * u for a, b in zip(start, hook)])
        fastest = max(math.dist(p[:2], p[2:]) for p in self.points) / self.STEP
        x, y = self.points[-1][:2]
        self.still = not self.held and fastest < 1.5 and abs(x - hook[0]) < .3 and y > hook[1] + LINE - .3

    def _step(self, hook):
        slow, fall = math.exp(-.55 * self.STEP), GRAVITY * self.STEP ** 2
        for p in self.points:
            x, y, px, py = p
            p[:] = x + (x - px) * slow, y + (y - py) * slow + fall, x, y
        link, end = LINE / self.LINKS, self.points[-1]
        for _ in range(12):
            self.points[0][:2] = hook
            if self.held:
                end[:2] = self._within(hook, self.held[0] / self.scale, self.held[1] / self.scale)
            for i, (a, b) in enumerate(zip(self.points, self.points[1:])):
                dx, dy = b[0] - a[0], b[1] - a[1]
                d = math.hypot(dx, dy)
                if d <= link:
                    continue
                # The hook doesn't give, and the ball is much heavier than the rope.
                share = 1 if i == 0 else .1 if b is end else .5
                k = (d - link) / d
                a[0] += dx * k * (1 - share)
                a[1] += dy * k * (1 - share)
                b[0] -= dx * k * share
                b[1] -= dy * k * share
        self.points[0][2:] = hook
        d = math.dist(hook, end[:2])
        if d > LINE:  # however hard it is hit, the rope does not stretch
            end[:2] = [h + (v - h) * LINE / d for h, v in zip(hook, end)]
        x, y, px, py = end
        wall, top = clamp(x, hook[0] + self.walls[0], hook[0] + self.walls[1]), hook[1] + KNOB
        if x != wall:  # it knocks against a pole
            end[0], end[2] = wall, wall + (min(0, x - px) if x < wall else max(0, x - px)) * .6
        if y < top:  # and the platform
            end[1], end[3] = top, top + min(0, y - py) * .4

    def _within(self, hook, x, y):
        """The nearest place to (x, y) that the rope allows."""
        x, y = clamp(x, hook[0] + self.walls[0], hook[0] + self.walls[1]), max(y, hook[1] + KNOB)
        d = math.dist(hook, (x, y))
        k = min(1, LINE / d) if d else 1
        return hook[0] + (x - hook[0]) * k, hook[1] + (y - hook[1]) * k

    def hit(self, vx, vy):
        """Send the ball off, in cells per second."""
        end = self.points[-1]
        end[2:] = end[0] - vx * self.STEP, end[1] - vy * self.STEP
        self.still = False

    def meet(self, ball, dt):
        """Let the loose ball and this one knock each other about. Call it once both have moved."""
        s, end, reach = self.scale, self.points[-1], BALL + KNOB
        here, there = tuple(end[:2]), (ball.x / s, ball.y / s - BALL)
        (here0, there0), self.met = self.met or (here, there), (here, there)
        if math.dist(there, there0) > 40:  # put somewhere else, rather than moved
            here0, there0 = here, there
        # As seen from this ball, the other went from a to b. They touch where that line comes within reach.
        a, b = [t - h for t, h in zip(there0, here0)], [t - h for t, h in zip(there, here)]
        d = b[0] - a[0], b[1] - a[1]
        along, far, apart = d[0] ** 2 + d[1] ** 2, a[0] * d[0] + a[1] * d[1], a[0] ** 2 + a[1] ** 2 - reach ** 2
        inside = far * far - along * apart
        if apart > 0 and far < 0 < inside and (u := (-far - math.sqrt(inside)) / along) <= 1:
            touch = a[0] + d[0] * u, a[1] + d[1] * u
        elif math.hypot(*b) < reach:
            touch = b
        else:
            return
        size = math.hypot(*touch)
        nx, ny = (touch[0] / size, touch[1] / size) if size else (0, -1)

        fixed = ball.held or ball.carried  # it goes where the hand goes
        if fixed:
            v = [clamp((t - t0) / max(dt, 1e-3), -300, 300) for t, t0 in zip(there, there0)]
        else:
            v = [ball.vx / s, ball.vy / s]
        mine = [(end[i] - end[i + 2]) / self.STEP for i in (0, 1)]
        closing = (mine[0] - v[0]) * nx + (mine[1] - v[1]) * ny
        give, take = 0 if fixed else BALL ** -2, 0 if self.held else KNOB ** -2  # the bigger ball is the heavier one
        if closing > 0 and give + take:
            push = closing * (1.75 if closing > 15 else 1) / (give + take)
            if not fixed:
                ball.vx += push * give * nx * s
                ball.vy += push * give * ny * s
            mine = [mine[0] - push * take * nx, mine[1] - push * take * ny]
        # Neither may be left inside the other. This one moves first if the other is in somebody's hand.
        if fixed and not self.held:
            end[:2] = self._within(self.points[0][:2], there[0] - nx * reach, there[1] - ny * reach)
        gap = there[0] - end[0], there[1] - end[1]
        if math.hypot(*gap) < reach - 1e-6 or gap[0] * nx + gap[1] * ny < 0:
            ball.x, ball.y = (end[0] + nx * reach) * s, (end[1] + ny * reach + BALL) * s
        self.met = tuple(end[:2]), (ball.x / s, ball.y / s - BALL)
        self.hit(*mine)


@dataclass
class Bowl:
    x: float
    level: float = 3  # 0 is empty
    yours: bool = False  # it stands for the user's own glass, so the cat doesn't lower it


class World(NamedTuple):
    left: float
    right: float
    floor: float
    cursor: tuple[float, float] = (0, 0)
    idle: float = 0  # seconds since the user last touched mouse or keyboard
    hour: int = 12
    ledges: tuple[Ledge, ...] = ()
    icons: tuple[tuple[float, float], ...] = ()  # centres of the taskbar's app icons
    house: float | None = None  # x of its doorway
    tree: float | None = None
    ball: Ball | None = None
    food: Bowl | None = None
    water: Bowl | None = None
    hot: Message | None = None  # what to say while the processor is struggling
    low: Message | None = None  # and while the battery is nearly empty
    offered: bool = False  # something is being dragged towards the cat
    mail: object = None  # a message to deliver; it stays until the user has seen it
    focus: bool = False  # the user is concentrating, so keep out of the way
    dangle: Dangle | None = None  # the ball hanging from the tree
    asking: bool = False  # the user is typing something to the cat
    pondering: object = None  # what to say while an AI works on the answer
    design: Tree = ORIGINAL  # how the tree is built
    stiff: bool = False  # the user hasn't had a break for a long time


@dataclass
class Particle:
    kind: str
    x: float  # cells, in window coordinates
    y: float
    vx: float
    vy: float
    life: float
    age: float = 0


class Cat:
    # (behaviour, weight awake, weight when tired)
    HABITS = [("sit", 20, 14), ("wander", 26, 8), ("groom", 14, 8), ("loaf", 12, 22), ("fish", 12, 2),
              ("stretch", 7, 5), ("yawn", 3, 14), ("zoomies", 5, 0), ("chase_tail", 5, 0), ("nap", 4, 40),
              ("climb", 12, 4), ("hop_down", 9, 1), ("prank", 12, 0), ("icon", 14, 0),
              ("ball", 16, 0), ("scratch", 9, 2), ("dangle", 13, 0),
              ("eat", 12, 4), ("drink", 10, 4)]

    def __init__(self, x, floor, scale, rng=None):
        self.x, self.y, self.scale = x, floor, scale
        self.rng = rng or random.Random()
        self.facing = 1
        self.energy = 1.0
        self.particles = []
        self.clock = 0.0
        self.dt = 0.0
        self.w = None  # the world as seen from where the cat stands: left, right and floor are its ledge's
        self.base = None  # the world as given, where they are the taskbar's
        self.grounded = True
        self.perch = None  # the window being stood on, None for the taskbar
        self._origin = 0.0
        self._moved_at = -99.0
        self._prank_after = 45.0
        self._icon_after = 30.0
        self._ball_after = 15.0
        self._dangle_after = 10.0
        self._ail_after = {"hot": 0.0, "low": 0.0}
        self._nudge_after = 0.0
        self._told = {}  # when each complaint may next come with an explanation
        self._meal_after = {"food": 25.0, "water": 60.0}
        self._last_cursor = None
        self._cursor_speed = 0.0
        self._rubbed = 0.0
        self._petted_at = -99.0
        self._clicks, self._clicked_at = 0, -99.0
        self._blink_at = 2.0
        self._ear_at = 4.0
        self._hunt_after = 8.0
        self._do("sit")

    # --- the outside world pokes the cat through these ---------------------------

    def update(self, dt, world):
        self.dt, self.w, self.base = dt, world, world
        self.clock += dt
        self._sense()
        if self.grounded and self.perch is not None:
            self._ride()
        elif self.grounded:  # ride along when an auto-hiding taskbar slides
            self.y += (world.floor - self.y) * min(1, dt * 18)
            self.x = self._inside(self.x)
        ball = world.ball
        if world.focus:
            if ball:
                ball.thrown = False  # nor is it fetched afterwards
            if self.grounded and (self.doing in ("excited", "fetch") or not self._focused and self.doing in ("ball", "dangle")):
                self._do("focus")
        elif ball and self.grounded and self.doing not in ("fall", "cling"):  # nothing else beats the ball
            if ball.held and self.doing != "excited":
                self._do("excited")
            elif ball.thrown and self.doing != "fetch":
                self._do("fetch")
        self._focused = world.focus
        if world.offered and self.grounded and self.doing not in (
                "expect", "stow", *ASLEEP, "excited", "fetch", "fall", "cling"):
            self._do("expect")
        if (world.mail and self.grounded and world.idle < 60
                and self.doing not in ("deliver", "excited", "fetch", "fall", "cling", "petted", "belly", "expect", "stow", "listen")):
            self._do("deliver")
        if world.asking and self.grounded and self.doing not in (
                "listen", *ASLEEP, "deliver", "excited", "fetch", "fall", "cling"):
            self._do("listen")
        if world.pondering and not world.mail and self.grounded and self.doing not in (
                "ponder", "listen", "excited", "fetch", "fall", "cling", "petted", "belly", "stow"):
            self._do("ponder")
        if self.doing in ("sit", "loaf", "wander", "groom", "yawn"):
            if world.focus:
                self._do("focus")
            elif world.idle > AWAY:
                self._do("nap")
            elif world.hot and self.clock >= self._ail_after["hot"]:
                self._do("pant")
            elif world.low and self.clock >= self._ail_after["low"]:
                self._do("hungry")
            elif (world.water and world.water.yours and world.water.level <= .05
                  and self.clock >= self._meal_after["water"]):
                self._do("drink")
            elif world.stiff and self.clock >= self._nudge_after:
                self._do("nudge")
            elif self._tempted():
                self._do("hunt")
        if self.toy and self.toy.home not in world.icons:  # the taskbar rearranged itself
            self._do("sit")
        try:
            frame = next(self.script)
        except StopIteration:
            self._choose()
            frame = next(self.script)
        self._age_particles()
        return frame

    def rub(self, cells):
        """The cursor moved this far across the cat. Enough of it is petting."""
        self._rubbed += cells
        if self._rubbed > 45:
            self.pet()

    def pet(self):
        self._rubbed = 0
        self._petted_at = self.clock
        if self.doing in ASLEEP:
            self._emit("heart")  # let sleeping cats lie
        elif self.grounded and self.doing not in ("petted", "belly"):
            self._do("petted")

    def click(self):
        """A click is a pat. Keep them coming and the cat rolls over for a belly rub."""
        self._clicks = self._clicks + 1 if self.clock - self._clicked_at < 1 else 1
        self._clicked_at = self.clock
        self.pet()
        if self._clicks >= FLOP and self.doing == "petted":
            self._do("belly")

    def flopping(self):
        """Whether the cat has just rolled over under a cursor that is probably still clicking."""
        return self.doing == "belly" and self.clock - self._clicked_at < 1

    def grab(self):
        self.grounded, self.perch = False, None
        self._do("held")

    def drop(self, vx=0.0, vy=0.0):
        for l in self.w.ledges:  # aimed at a platform, and let go of a little low
            if on_tree(l.window) and l.left <= self.x <= l.right and 0 < self.y - l.y < 9 * self.scale:
                self.y = l.y
        limit = 260 * self.scale
        self._do("fall", clamp(vx, -limit, limit), clamp(vy, -limit, limit))

    def call(self):
        if self.grounded:
            self._do("come")

    def nap(self):
        if self.grounded:
            self._do("nap")

    def climb(self):
        if self.grounded:
            self._do("climb")

    def fetch(self):
        if self.grounded:
            self._do("ball")

    def served(self, bowl):
        """The user filled a bowl. That brings most cats running."""
        if self.grounded and self.doing not in (*ASLEEP, "eat", "drink"):
            self._do("eat" if bowl == "food" else "drink")

    def keep(self):
        """The user has given the cat a file."""
        if self.doing in ASLEEP:
            self._emit("heart")
        elif self.grounded:
            self._do("stow")

    def hush(self):
        """The user has read the thought. Don't go on about it."""
        if self.doing != "ponder":
            kind = {"pant": "hot", "hungry": "low", "nudge": "stiff"}.get(self.doing, "water")
            self._told[kind] = self.clock + 1800
        self._do("sit")

    def _think(self, kind, message):
        if self.clock >= self._told.get(kind, 0):
            self._told[kind] = self.clock + 600
            self.thought = message

    def agree(self):
        """The user asked for something, and it will be done."""
        if self.grounded:
            self._do("agree")

    def dine(self, bowl):
        if self.grounded:
            self._do("eat" if bowl == "food" else "drink")

    def scratch(self):
        if self.grounded:
            self._do("scratch")

    def tease(self):
        """The user has set the ball on the tree swinging."""
        if self.grounded and self.doing in ("sit", "loaf", "wander", "groom", "yawn", "petted", "dangle") and not self.w.focus:
            if self.doing != "dangle":
                self._do("dangle")

    def refuse_toy(self):
        """The icon it wanted can't be picked up."""
        self._do("sit")

    def play(self):
        if self.grounded:
            self._do("icon")

    # --- plumbing ------------------------------------------------------------------

    def _do(self, name, *args):
        self.doing = name
        self.wants = None  # a window the cat is trying to minimise; whoever does it sets this to None
        if self._mouth:  # whatever interrupts a cat also makes it drop the ball
            self._mouth.carried = False
            self._mouth = None
        self.holding = None  # "letter" or "file", in the mouth
        self.speaking = False  # showing the message being delivered
        self.thought = None  # a message of its own to show
        self.toy = None  # dropping it is all it takes to put the icon back, so any interruption does
        self.script = getattr(self, "_" + name)(*args)

    def _choose(self):
        if self.w.focus:
            self._do("focus")
            return
        tired = self.energy < .3 or self.w.hour >= 23 or self.w.hour < 6
        names, awake, sleepy = zip(*self.HABITS)
        barred = {self.doing}
        if not self._climbable():
            barred.add("climb")
        if self.perch is None:
            barred.add("hop_down")
        if self.clock < self._prank_after or not self._button():
            barred.add("prank")
        if self.clock < self._icon_after or not self._playable():
            barred.add("icon")
        if self.clock < self._ball_after or not (self._ball_in_reach() or self.w.ball and self.w.ball.perch is not None):
            barred.add("ball")
        if self.w.tree is None or self.perch is not None:
            barred.add("scratch")
        if not self.w.dangle or self.perch not in (None, self.w.dangle.perch) or self.clock < self._dangle_after:
            barred.add("dangle")
        for habit, bowl in (("eat", "food"), ("drink", "water")):
            if self.clock < self._meal_after[bowl] or not getattr(self.w, bowl) or self.perch is not None:
                barred.add(habit)
        weights = [0 if n in barred else k for n, k in zip(names, sleepy if tired else awake)]
        self._do(self.rng.choices(names, weights)[0])

    def _ledge(self, window, x):
        return next((l for l in self.base.ledges if l.window == window and l.left <= x <= l.right), None)

    def _stand_on(self, ledge):
        self.perch, self._origin, self.y = ledge.window, ledge.origin, ledge.y
        self.w = self.base._replace(left=ledge.left, right=ledge.right, floor=ledge.y)

    def _ride(self):
        """Stay with the window underfoot, or fall if it closed, got covered or was whipped away."""
        origin = next((l.origin for l in self.base.ledges if l.window == self.perch), self._origin)
        dx = origin - self._origin
        ledge = self._ledge(self.perch, self.x + dx)
        jolt = math.hypot(dx, ledge.y - self.y) if ledge else math.inf
        if jolt > 130 * self.scale:
            self.perch = None
            self._emit("alert", life=.8)
            self._do("fall", 0, 0)
            return
        self.x += dx
        self._stand_on(ledge)
        if jolt > 2:
            self._moved_at = self.clock
            if self.doing != "cling":
                self._do("cling")

    def _climbable(self):
        pad = MARGIN * self.scale
        return [l for l in self.base.ledges if l.y < self.y - 25 * self.scale
                and max(l.left, self.w.left) + pad < min(l.right, self.w.right) - pad]

    def _button(self):
        """The minimise button of the window underfoot, if the cat can stand beside it."""
        ledge = self._ledge(self.perch, self.x)
        if ledge and ledge.button and ledge.left + (PAW + MARGIN) * self.scale < ledge.button < ledge.right:
            return ledge.button
        return None

    def _ball_in_reach(self):
        ball = self.w.ball
        return bool(ball and not ball.held and not ball.carried and ball.perch == self.perch
                    and ball.y > self.w.floor - 60 * self.scale)

    def _join_ball(self):
        """Get to whatever the ball has landed on: the taskbar, the tree or the bottom edge of a window."""
        for _ in range(12):
            ball = self.w.ball
            if not ball or ball.held or ball.perch == self.perch:
                return
            if self.perch is not None:
                yield from self._hop_down()
                continue
            goal, pad = self._ledge(ball.perch, ball.x), MARGIN * self.scale
            if not goal:  # it is just falling off
                yield self._show("sit", eyes="wide")
                continue
            lo, hi = max(goal.left, self.w.left) + pad, min(goal.right, self.w.right) - pad
            yield from self._climb_to(goal, clamp(ball.x - 12 * self.scale, lo, max(lo, hi)), 90, "run", STRIDE)

    def _playable(self):
        """[(icon, where to stand, which way to face)], nearest first."""
        if self.perch is not None:
            return []
        out = []
        for icon in self.w.icons:
            side = 1 if icon[0] > self.x else -1
            spot = icon[0] - side * PAW * self.scale
            # Not one the cat overlaps now: its picture is taken off the screen before setting out.
            if abs(icon[0] - self.x) > 38 * self.scale and self._inside(spot) == spot:
                out.append((icon, spot, side))
        return sorted(out, key=lambda o: abs(o[1] - self.x))

    def _inside(self, x):
        pad = MARGIN * self.scale
        return clamp(x, self.w.left + pad, max(self.w.left + pad, self.w.right - pad))

    def _sense(self):
        cursor, dt = self.w.cursor, max(self.dt, 1e-3)
        if self._last_cursor:
            speed = math.dist(cursor, self._last_cursor) / dt / self.scale
            self._cursor_speed += (speed - self._cursor_speed) * min(1, dt * 6)
        self._last_cursor = cursor
        self._rubbed = max(0, self._rubbed - 18 * dt)
        self.energy = clamp(self.energy + (dt / 90 if self.doing in ASLEEP else -dt / 900), 0, 1)

    def _tempted(self):
        """A cursor wriggling just above the taskbar is prey, but not every time."""
        if self.perch is not None:  # up there the cursor is busy with tabs and buttons
            return False
        if self.clock < self._hunt_after or self._cursor_speed < 25:
            return False
        dx, up = abs(self.w.cursor[0] - self.x), self.w.floor - self.w.cursor[1]
        if not (30 * self.scale < dx < 220 * self.scale and 0 < up < 45 * self.scale):
            return False
        self._hunt_after = self.clock + self.rng.uniform(4, 12)
        return self.rng.random() < .5

    def _emit(self, kind, dx=0, life=1.6):
        hx, hy = HEAD[self._pose]
        x = hx if self.facing > 0 else W - hx
        self.particles.append(Particle(kind, x + dx + self.rng.uniform(-3, 3), hy - 12,
                                       self.rng.uniform(-3, 3), self.rng.uniform(-11, -8), life))

    def _age_particles(self):
        for p in self.particles:
            p.age += self.dt
            p.x += (p.vx + 4 * math.sin(p.age * 5)) * self.dt
            p.y += p.vy * self.dt
        self.particles = [p for p in self.particles if p.age < p.life]

    # --- building blocks for behaviours ----------------------------------------------

    _pose = "sit"
    _mouth = None  # the ball, while it is being carried
    _focused = False  # whether the user was concentrating a moment ago

    def _show(self, pose, step=0, eyes=None, look=None, mouth="cat", tail=None, ear=None):
        self._pose = pose
        return Frame(pose, step, eyes or self._eyes(), self._gaze() if look is None else look, mouth,
                     round(2 * math.sin(self.clock * 1.8)) if tail is None else tail,
                     self._ear() if ear is None else ear)

    def _eyes(self):
        if self.clock > self._blink_at + .13:
            self._blink_at = self.clock + self.rng.uniform(1.5, 6)
        return "closed" if self.clock >= self._blink_at else "open"

    def _ear(self):
        if self.clock > self._ear_at + .12:
            self._ear_at = self.clock + self.rng.uniform(2, 9)
        return int(self.clock >= self._ear_at)

    def _gaze(self):
        """Which way to turn the face to watch the cursor."""
        hx, hy = HEAD[self._pose]
        dx = (self.w.cursor[0] - self.x) / self.scale * self.facing - (hx - W / 2)
        dy = (self.w.cursor[1] - self.y) / self.scale - (hy - GROUND)
        return (dx > 14) - (dx < -14), (dy > 14) - (dy < -40)

    def _for(self, seconds):
        t = 0.0
        while t < seconds:
            yield t
            t += self.dt

    def _face(self, x):
        if abs(x - self.x) > self.scale:
            self.facing = 1 if x > self.x else -1

    def _travel(self, x, speed, pose="walk", stride=14, calm=False):
        """Walk or run to x, with paw movement tied to distance so feet don't skate.

        A walk to the far side of the screen becomes a run, if the cat is up to it and not calm, until it is nearly there.
        """
        phase, x = 6.0, self._inside(x)  # a run starts with a push of the hind legs
        far = max(FAR * self.scale, (self.base.right - self.base.left) / 2)
        dash = pose == "walk" and not calm and self.energy > .3 and abs(x - self.x) > far
        while abs(x - self.x) > self.scale:
            self._face(x)
            left = abs(x - self.x) / self.scale
            quick = dash and left > 30
            step = min((110 if quick else speed) * self.dt, left)
            self.x += step * self.scale * self.facing
            phase += step / (STRIDE if quick else stride) * 8
            yield self._show("run" if quick else pose, int(phase) % 8, look=(0, 0))

    # --- behaviours --------------------------------------------------------------------

    def _sit(self):
        for _ in self._for(self.rng.uniform(3, 8)):
            yield self._show("sit")

    def _wander(self):
        if self.rng.random() < .15:  # see what is at the other end
            left, right = self.w.left, self.w.right
            yield from self._travel(right if self.x < (left + right) / 2 else left, 22)
            for _ in self._for(1.5):
                yield self._show("sit", eyes="happy")
            return
        reach = self.rng.uniform(40, 260) * self.scale * self.rng.choice((-1, 1))
        if self._inside(self.x + reach) != self.x + reach:
            reach = -reach
        yield from self._travel(self.x + reach, self.rng.uniform(16, 24))
        for _ in self._for(1):
            yield self._show("sit")

    def _groom(self):
        for _ in range(self.rng.randint(1, 3)):
            for t in self._for(self.rng.uniform(1.5, 3)):
                lick = int(t * 5) % 2
                yield self._show("groom", lick, "closed", (0, 1), "cat" if lick else "tongue")
            for _ in self._for(.6):
                yield self._show("sit")

    def _loaf(self):
        for t in self._for(self.rng.uniform(8, 20)):
            yield self._show("loaf", int(t * .8) % 2, "half" if t > 5 else None)

    def _fish(self):
        for t in self._for(.8):
            yield self._show("crouch", 0, "wide", (1, 1))
        for _ in range(self.rng.randint(2, 4)):
            for t in self._for(.7):
                yield self._show("fish", int(t * 11) % 4, "wide", (1, 1))
            for _ in self._for(self.rng.uniform(.3, .9)):
                yield self._show("fish", 1, "wide", (1, 1))

    def _yawn(self):
        for _ in self._for(.4):
            yield self._show("sit", eyes="half")
        for _ in self._for(1.1):
            yield self._show("sit", eyes="closed", look=(0, -1), mouth="yawn")
        for _ in self._for(.5):
            yield self._show("sit", eyes="half")

    def _stretch(self):
        for t in self._for(1.8):
            yield self._show("stretch", int(t * 1.5) % 2, "closed", (0, 0), "open" if .4 < t < 1.3 else "cat")

    def _nudge(self):
        """Show the user how to stretch, sometimes from as close as the cat can get to leaving the screen."""
        self._nudge_after = self.clock + 1200
        if self.rng.random() < .5:
            while self.perch is not None:
                yield from self._hop_down()
            yield from self._travel(self.w.left if self.x < (self.w.left + self.w.right) / 2 else self.w.right, 40)
            for _ in self._for(3):  # well? are you coming?
                yield self._show("sit", eyes="wide", look=(0, 0))
        self._emit("alert")
        self._think("stiff", Message("Time to stretch", "You've been here for over an hour", mark=""))
        for _ in range(3):
            yield from self._stretch()
            for _ in self._for(.7):
                yield self._show("sit", eyes="happy", look=(0, 0))
        for _ in self._for(3):
            yield self._show("sit", eyes="wide", look=(0, 0))

    def _zoomies(self):
        for _ in self._for(.7):
            yield self._show("crouch", int(self.clock * 14) % 4, "wide", (0, 0))
        for _ in range(self.rng.randint(2, 4)):
            away = 1 if self.x < (self.w.left + self.w.right) / 2 else -1
            yield from self._travel(self.x + away * self.rng.uniform(150, 320) * self.scale, 130, "run", STRIDE)
        for _ in self._for(1.5):
            yield self._show("loaf", int(self.clock * 6) % 2, "happy", mouth="open")

    def _chase_tail(self):
        for t in self._for(.8):
            yield self._show("sit", eyes="wide", look=(-1, 1))
        for t in self._for(self.rng.uniform(1.6, 2.6)):
            self.facing = 1 if int(t * 7) % 2 else -1
            yield self._show("run", int(t * 16) % 8, "wide", (-1, 0))
        for t in self._for(1.4):  # dizzy
            yield self._show("sit", eyes="squint", look=(round(math.sin(t * 9)), 0))

    def _listen(self):
        while self.w.asking:
            yield self._show("sit", eyes="wide", look=(0, -1))

    def _agree(self):
        self._emit("heart")
        for _ in self._for(1.2):
            yield self._show("sit", eyes="happy")

    def _focus(self):
        """Out of the way until the user has finished concentrating."""
        while self.perch is not None:
            yield from self._hop_down()
        yield from self._nap(lambda: not self.w.focus)

    def _nap(self, over=None):
        yield from self._yawn()
        indoors = self.perch is None and self.w.house is not None
        if indoors:
            yield from self._travel(self.w.house, 22, calm=True)
        for _ in self._for(1.6):
            if indoors and self.w.house is not None:
                self.x = self._inside(self.w.house)
            yield self._show("den" if indoors else "loaf", 0, "half", (0, 1))
        length, puff = self.rng.uniform(25, 70), 1.0
        for t in self._for(math.inf):
            if over() if over else t > length and self.w.idle < 5:
                break
            if t > puff:
                puff = t + 2.4
                self._emit("z", 5, 2.2)
            indoors = indoors and self.w.house is not None
            if indoors:  # houses can be moved with the cat inside
                self.x = self._inside(self.w.house)
            yield self._show("den" if indoors else "sleep", int(t * .8) % 2, "closed", (0, 0), tail=0)
        yield from self._stretch()

    def _petted(self):
        beat = 0.0
        while self.clock - self._petted_at < 1.8:
            if self.clock >= beat:
                beat = self.clock + .45
                self._emit("heart")
            lean = 1 if (self.w.cursor[0] - self.x) * self.facing > 0 else -1
            yield self._show("sit", eyes="happy", look=(lean, -1))
        for _ in self._for(.8):
            yield self._show("sit", eyes="half")

    def _belly(self):
        """Roll over and offer the belly. Rubbing it makes the cat wriggle, and stay for more."""
        for _ in self._for(.15):
            yield self._show("crouch", eyes="happy")
        beat = 0.0
        while (since := self.clock - self._petted_at) < 6.5:
            if self._rubbed > 6:  # gentler than it takes to pet a cat sitting up
                self._petted_at = self.clock
            rubbed = since < .7
            if rubbed and self.clock >= beat:
                beat = self.clock + .45
                self._emit("heart")
            if rubbed:
                yield self._show("belly", int(self.clock * 10) % 4, "happy", (0, 0), "open")
            elif since < 5:  # well?
                yield self._show("belly", int(self.clock * 2.5) % 4, "open", (0, 0))
            else:
                yield self._show("belly", 0, "half", (0, 0))

    def _come(self):
        while self.perch is not None:
            yield from self._hop_down()
        self._emit("alert", life=.8)
        for _ in self._for(.3):
            yield self._show("sit", eyes="wide")
        yield from self._travel(self.w.cursor[0], 95, "run", STRIDE)
        for _ in self._for(2.5):
            yield self._show("sit", eyes="happy")

    def _hunt(self):
        self._emit("alert", life=.8)
        self._face(self.w.cursor[0])
        for _ in self._for(.35):
            yield self._show("crouch", 0, "wide")
        for t in self._for(4):
            gap = self.w.cursor[0] - self.x
            if self.w.floor - self.w.cursor[1] > 90 * self.scale:  # it flew away
                for _ in self._for(1.2):
                    yield self._show("sit", eyes="wide", look=(1, -1))
                return
            self._face(self.w.cursor[0])
            ahead = self._inside(self.x + 95 * self.scale * self.dt * self.facing)
            if abs(gap) < 34 * self.scale or ahead == self.x:  # close enough, or out of taskbar
                break
            self.x = ahead
            yield self._show("run", int(t * 95 / STRIDE * 8) % 8, "wide", (0, 0))
        for t in self._for(.8):
            self._face(self.w.cursor[0])
            yield self._show("crouch", int(t * 14) % 4, "wide")
        air = .42
        reach = clamp(self.w.cursor[0] - self.x, -60 * self.scale, 60 * self.scale)
        yield from self._fly(reach / air, -GRAVITY * self.scale * air / 2, "pounce")
        for t in self._for(1):
            yield self._show("fish", int(t * 11) % 4, "wide", (1, 1))
        self._hunt_after = self.clock + self.rng.uniform(20, 50)

    def _climb(self):
        options = self._climbable()
        if not options:
            for _ in self._for(1.5):
                yield self._show("sit", eyes="wide", look=(0, -1))
            return
        goal, pad = self.rng.choice(options), MARGIN * self.scale
        x = clamp(self.x + self.rng.uniform(-90, 90) * self.scale,
                  max(goal.left, self.w.left) + pad, min(goal.right, self.w.right) - pad)
        if (yield from self._climb_to(goal, x, 45)):
            for _ in self._for(2.5):
                yield self._show("sit", eyes="happy")

    def _climb_to(self, goal, x, speed, *gait):
        """Climb to a ledge at x. Returns whether there was still something to hold on to."""
        yield from self._travel(x, speed, *gait)
        for t in self._for(.8):
            yield self._show("crouch", int(t * 14) % 4, "wide", (0, -1))

        self.grounded, self.perch, self.w = False, None, self.base
        reach = 16 * self.scale  # from the feet to the paws
        grab = max(goal.y + reach, min(self.y - 26 * self.scale, goal.bottom))
        speed = -math.sqrt(2 * GRAVITY * self.scale * max(0, self.y - grab))
        while speed < 0:  # leap, and catch hold at the top of it
            self.y += speed * self.dt
            speed += GRAVITY * self.scale * self.dt
            yield self._show("climb", 0)
        climbed = 0.0
        while True:
            ledge = self._ledge(goal.window, self.x)
            if not ledge:  # nothing left to hold on to
                was, self.doing = self.doing, "fall"
                yield from self._fall(0, 0)
                self.doing = was
                return False
            if self.y <= ledge.y + reach:
                break
            step = 48 * self.dt * (.35 + abs(math.sin(climbed / 9)))  # in heaves
            climbed += step
            self.y -= step * self.scale
            yield self._show("climb", int(climbed / 4) % 4)
        rise = self.y - ledge.y + 8 * self.scale
        yield from self._fly(0, -math.sqrt(2 * GRAVITY * self.scale * max(rise, 0)), "climb")
        return True

    def _hop_down(self):
        if self.perch is None:
            return
        side = -1 if self.x - self.w.left < self.w.right - self.x else 1
        if on_tree(self.perch) or self.perch > 0:  # nothing is in the way below a bottom edge
            yield from self._travel(self.w.left if side < 0 else self.w.right, 22)
        self.facing = side
        for t in self._for(1.2):
            yield self._show("crouch", int(t * 14) % 4 if t > .5 else 0, "wide", (1, 1))
        yield from self._fly(side * 45 * self.scale, -110 * self.scale, "pounce", past={self.perch, *(l.window for l in self.base.ledges if l.y <= self.y)})
        for _ in self._for(.25):
            yield self._show("land", eyes="squint", look=(0, 0))

    def _prank(self):
        self._prank_after = self.clock + 60
        button = self._button()
        if button is None:
            return
        yield from self._travel(button - PAW * self.scale, 20, calm=True)
        self.facing = 1
        for _ in self._for(.9):  # ooh, what does this do
            yield self._show("crouch", 0, "wide", (1, 1))
        for t in self._for(1.5):
            yield self._show("fish", int(t * 9) % 4, "wide", (1, 1))
        self.wants = self.perch
        for t in self._for(10):
            yield self._show("fish", int(t * 9) % 4, "wide", (1, 1))
            if self.wants is None:
                self._prank_after = self.clock + self.rng.uniform(180, 420)
                break
        self.wants = None
        for _ in self._for(1.5):
            yield self._show("sit", eyes="happy")

    def _ball(self):
        self._ball_after = self.clock + self.rng.uniform(60, 180)
        reach = 21 * self.scale
        for _ in range(self.rng.randint(4, 7)):
            yield from self._join_ball()
            for t in self._for(7):
                if not self._ball_in_reach():  # someone took it: watch, and hope
                    yield self._show("sit", eyes="wide")
                    continue
                gap = self.w.ball.x - self.x
                self._face(self.w.ball.x)
                ahead = self._inside(self.x + 95 * self.scale * self.dt * self.facing)
                if abs(gap) < reach or ahead == self.x:
                    break
                self.x = ahead
                yield self._show("run", int(t * 95 / STRIDE * 8) % 8, "wide", (0, 0))
            for t in self._for(self.rng.uniform(.25, .8)):
                if self.w.ball:
                    self._face(self.w.ball.x)
                yield self._show("crouch", int(t * 14) % 4, "wide", (1, 1))
            hit = False
            for t in self._for(.4):
                ball = self.w.ball
                if not hit and t > .1 and self._ball_in_reach() and abs(ball.x - self.x) < reach * 1.3:
                    hit = True
                    ball.vx = self.facing * self.rng.uniform(50, 140) * self.scale
                    ball.vy = -self.rng.uniform(20, 110) * self.scale
                yield self._show("bat", int(t * 10) % 4, "wide", (1, 0), "open")
        for _ in self._for(2):
            yield self._show("sit", eyes="happy")

    def _excited(self):
        """The user has the ball!"""
        self._emit("alert", life=.8)
        while self.perch is not None:
            yield from self._hop_down()
        while (ball := self.w.ball) and ball.held:
            gap = ball.x - self.x
            ahead = self._inside(self.x + math.copysign(110 * self.scale * self.dt, gap))
            if abs(gap) > 24 * self.scale and ahead != self.x:
                self._face(ball.x)
                self.x = ahead
                yield self._show("run", int(self.clock * 110 / STRIDE * 8) % 8, "wide", (0, -1), "open")
                continue
            look = ((gap > 8 * self.scale) - (gap < -8 * self.scale)) * self.facing, -1
            for t in self._for(self.rng.uniform(.15, .6)):
                if not ball.held:
                    break
                yield self._show("beg", int(t * 14) % 4, "wide", look, "open")
            if self.rng.random() < .3:
                self._emit("heart")
            if ball.held:
                yield from self._fly(0, -self.rng.uniform(75, 125) * self.scale, "beg", look=look)
        # Let go of while the cat was in the air, or simply put down.
        self.doing = "fetch" if ball and ball.thrown else "ball"
        yield from self._fetch() if self.doing == "fetch" else self._ball()

    def _fetch(self):
        s, ball = self.scale, self.w.ball
        if not ball:
            return
        ball.thrown = False
        while self.perch is not None:
            yield from self._hop_down()
        caught = False
        for _ in range(5):
            caught = yield from self._chase(ball)
            if caught or not self.w.ball or ball.perch == self.perch:
                break
            yield from self._join_ball()
        if not caught:
            return
        self._face(ball.x)
        ball.carried, self._mouth = True, ball

        def bring(frame):
            ball.x, ball.y = self.x + 11 * s * self.facing, self.y - 6 * s
            return frame

        for _ in self._for(.2):
            yield bring(self._show("walk", 0, "happy", (0, 0)))
        while self.perch is not None:
            for frame in self._hop_down():
                yield bring(frame)
        for frame in self._travel(self.w.cursor[0], 90, "run", STRIDE):
            yield bring(frame._replace(eyes="open"))
        ball.carried, self._mouth = False, None
        ball.vx, ball.vy = 12 * s * self.facing, 0
        self._ball_after = self.clock + self.rng.uniform(60, 180)
        self._emit("heart")
        for _ in self._for(1.5):
            yield self._show("sit", eyes="happy", mouth="open")
        for _ in self._for(3):  # again?
            yield self._show("sit", eyes="wide")

    def _chase(self, ball):
        """Run after the ball. Returns whether it was caught, giving up if it lands somewhere else."""
        s = self.scale
        for t in self._for(20):
            if not self.w.ball or ball.perch != self.perch:
                return False
            gap = ball.x - self.x
            if abs(gap) < 17 * s and abs(ball.y - self.w.floor) < 10 * s:
                return True
            ahead = self._inside(self.x + math.copysign(min(130 * s * self.dt, abs(gap)), gap))
            if abs(gap) < 10 * s or ahead == self.x:  # it is overhead, coming down
                yield self._show("beg", int(t * 14) % 4, "wide", (0, -1), "open")
                continue
            self._face(ball.x)
            self.x = ahead
            yield self._show("run", int(t * 130 / STRIDE * 8) % 8, "wide", (0, 0), "open")
        return False

    def _deliver(self):
        """Show the message at once, wherever the cat is: news shouldn't wait for a cat to walk over."""
        mail = self.w.mail
        self.holding = "letter" if getattr(mail, "letter", True) else None
        self.speaking = True
        self._emit("alert", life=.8)
        for t in self._for(math.inf):
            if self.w.mail is not mail:
                break
            yield self._show("sit", eyes="wide" if t < 2 else None) if t < 60 else self._show("loaf", int(t * .8) % 2)
        self.holding, self.speaking = None, False
        for _ in self._for(1.2):
            yield self._show("sit", eyes="happy")

    def _ponder(self):
        self.thought = self.w.pondering
        for t in self._for(math.inf):
            if self.w.pondering is not self.thought:
                break
            yield self._show("sit", look=(1 if t % 5 < 2.5 else -1, -1))

    def _pant(self):
        self._ail_after["hot"] = self.clock + 45
        self._think("hot", self.w.hot)
        drip = 0
        for t in self._for(10):
            if t > drip:
                drip = t + 1.1
                self._emit("drop")
            yield self._show("sit", eyes="half", look=(0, 0), mouth="tongue" if int(t * 7) % 2 else "open")

    def _hungry(self):
        self._ail_after["low"] = self.clock + 90
        while self.perch is not None:
            yield from self._hop_down()
        if self.w.food:
            side = -1 if self.w.food.x < (self.w.left + self.w.right) / 2 else 1
            yield from self._travel(self.w.food.x - side * 13 * self.scale, 24, calm=True)
            self.facing = side
        self._think("low", self.w.low)
        for t in self._for(12):
            if not self.w.low:  # plugged in!
                self.thought = None
                self._emit("heart")
                for _ in self._for(2):
                    yield self._show("sit", eyes="happy")
                return
            yield self._show("sit", eyes="half" if t % 4 > 3 else "wide", look=(0, 1) if t % 4 < 2 else None)

    def _expect(self):
        """Something is coming. Hold still for it."""
        while self.w.offered:
            self._face(self.w.cursor[0])
            yield self._show("beg", int(self.clock * 5) % 4, "wide", (0, -1), "open")
        for _ in self._for(.8):
            yield self._show("sit", eyes="wide")

    def _stow(self):
        self.holding = "file"
        self._emit("heart")
        for _ in self._for(.6):
            yield self._show("sit", eyes="happy")
        while self.perch is not None:
            yield from self._hop_down()
        if self.w.house is not None:
            yield from self._travel(self.w.house, 90, "run", STRIDE)
            for t in self._for(1):
                self.holding = "file" if t < .3 else None
                yield self._show("den", int(t * 6) % 2, look=(0, 1))
        self.holding = None
        for _ in self._for(1.5):
            yield self._show("sit", eyes="happy")

    def _eat(self):
        return self._meal("food", 1.2)

    def _drink(self):
        return self._meal("water", .8)

    def _meal(self, name, helping):
        while self.perch is not None:
            yield from self._hop_down()
        self._meal_after[name] = self.clock + self.rng.uniform(120, 300)
        bowl = getattr(self.w, name)
        if not bowl:
            return
        side = -1 if bowl.x < (self.w.left + self.w.right) / 2 else 1
        yield from self._travel(bowl.x - side * 13 * self.scale, 40)
        self.facing = side
        if bowl.level <= .05:  # stare at the staff until something is done
            self._emit("alert")
            if bowl.yours:
                self._think(name, Message("Time for a drink", "Have some water, then click the bowl", mark=""))
            for t in self._for(12 if bowl.yours else 8):
                if bowl.level > .05:
                    break
                yield self._show("sit", eyes="wide", look=(0, 1) if t % 3 < 1 else None)
            else:
                self.thought = None
                self._meal_after[name] = self.clock + (240 if bowl.yours else 60)
                return
            self.thought = None
        goal, sips = max(0, bowl.level - helping), 0
        while sips < 3 if bowl.yours else bowl.level > goal:
            sips += 1
            for t in self._for(1.3):
                if not bowl.yours:
                    bowl.level = max(goal, bowl.level - .13 * self.dt)
                yield self._show("eat", int(t * 10) % 4, "half", (0, 1), "tongue" if name == "water" else "cat")
            for _ in self._for(.5):  # look up and chew
                yield self._show("eat", 0, "closed", (0, 0))
        self.energy = min(1, self.energy + .15)
        for t in self._for(1.6):  # lick lips
            yield self._show("sit", eyes="happy", mouth="tongue" if t % .5 < .25 else "cat", look=(0, 0))

    def _scratch(self):
        """Stand up against the pole of the tree and rake it."""
        while self.perch is not None:
            yield from self._hop_down()
        if self.w.tree is None:
            return
        post = min(posts(self.w.design), key=lambda p: abs(self.w.tree + p * self.scale - self.x))

        def pole():
            """Where it is by now, which is nowhere if the tree has been rebuilt without it."""
            return self.w.tree + post * self.scale if post in posts(self.w.design) else math.inf

        side = 1 if self.x < pole() else -1
        if self._inside(pole() - side * PAW * self.scale) != pole() - side * PAW * self.scale:
            side = -side
        for _ in range(8):  # it may be moved while the cat is on its way
            tree = pole()
            yield from self._travel(tree - side * PAW * self.scale, 24)
            if self.w.tree is None or pole() == math.inf:
                return
            if abs(pole() - tree) < self.scale:
                break
        else:
            return
        tree = pole()
        self.x = self._inside(tree - side * PAW * self.scale)
        shred = 0.0
        for _ in range(self.rng.randint(2, 4)):
            for t in self._for(self.rng.uniform(1.7, 2.5)):
                if self.w.tree is None:
                    return
                if abs(pole() - tree) > 2 * self.scale:
                    yield from self._heartbreak()
                    return
                self.facing = side
                rest = t > 1.3 and int(t * 2) % 4 == 3  # a pause to admire it
                if not rest and self.clock > shred:
                    shred = self.clock + .22
                    x = 44 if side > 0 else W - 44
                    self.particles.append(Particle("fibre", x + self.rng.uniform(-3, 3), 28, self.rng.uniform(-9, 9), 14, .9))
                yield self._show("scratch", 0 if rest else int(t * 14) % 8,
                                 "happy" if rest else "squint" if t % 1.1 < .5 else "open", (1, -1))
        yield from self._stretch()

    def _heartbreak(self):
        """Somebody took the tree away in the middle of a good scratch."""
        for _ in self._for(.25):
            yield self._show("land", eyes="wide")
        self.facing = -self.facing  # not looking at you, or at it
        hx, hy = HEAD["sit"]
        x, y = hx if self.facing > 0 else W - hx, hy - 17
        self.particles.append(Particle("cracked", x, y, 0, -2, .9))
        for _ in self._for(.9):
            yield self._show("sit", eyes="wide", look=(0, 0))
        self.particles += [Particle("heartleft", x - 3, y - 2, -7, 11, 1.5), Particle("heartright", x + 3, y - 2, 7, 11, 1.5)]
        for t in self._for(4):
            yield self._show("sit", eyes="closed" if t % 2 > 1.7 else "half", look=(0, 1), tail=0, ear=0)

    def _dangle(self):
        """Bat at the ball hanging from the tree, from below or from on top."""
        self._dangle_after = self.clock + self.rng.uniform(50, 150)
        if self.w.dangle and self.perch == self.w.dangle.perch:
            yield from self._dangle_above()
            return
        while self.perch is not None:
            yield from self._hop_down()
        if not (ball := self.w.dangle):
            return
        s, away = self.scale, 14  # cells from the cat's middle to its raised paw
        x = ball.points[0][0] * s
        spot = hook(self.w.design)
        if spot and abs(spot.y - BATTED) > SNAP:  # out of reach from down here
            if goal := self._ledge(ball.perch, x):
                pad = MARGIN * s
                yield from self._climb_to(goal, clamp(x - PAW * s, goal.left + pad, goal.right - pad), 45)
            if self.w.dangle and self.perch == ball.perch:
                yield from self._dangle_above()
            else:
                yield from self._sit()
            return
        side = 1 if self.x < x else -1
        if self._inside(x - side * away * s) != x - side * away * s:
            side = -side
        yield from self._travel(x - side * away * s, 40)
        self.facing = side

        def swipe(paw):
            """Whether the paw, at a cell of the sprite, has just knocked the ball."""
            x, y = self.x + (paw[0] - W / 2) * side * s, self.y + (paw[1] - GROUND) * s
            if not self.w.dangle or ball.held or math.dist((x, y), (ball.x, ball.y)) > 7.5 * s:
                return False
            ball.hit(side * self.rng.uniform(60, 170), -self.rng.uniform(0, 90))
            return True

        for _ in range(self.rng.randint(5, 9)):
            for t in self._for(self.rng.uniform(.5, 1.6)):  # wait for it...
                if not self.w.dangle:
                    return
                self.x += clamp(self._inside(ball.points[0][0] * s - side * away * s) - self.x, -s, s)
                gap = (ball.x - self.x) * side / s
                if t > .25 and abs(gap - away) < 5:
                    break
                yield self._show("reach", 0, "wide", ((gap > 4) - (gap < -4), -1))
            hit = False
            if self.rng.random() < .3:
                for frame in self._fly(0, -self.rng.uniform(55, 80) * s, "reach"):
                    hit = hit or swipe(REACH[1])
                    yield frame._replace(step=2 if hit else 1, look=(1, -1))
                for _ in self._for(.15):
                    yield self._show("land", eyes="squint")
            else:
                for t in self._for(.32):
                    step = min(3, int(t / .08))
                    hit = hit or step > 0 and swipe(REACH[step])
                    yield self._show("reach", step, "wide", (1, -1), "open")
            if hit and self.rng.random() < .25:
                self._emit("heart")
        for _ in self._for(1.5):
            yield self._show("sit", eyes="happy", look=(0, -1))

    def _dangle_above(self):
        """Lie on the platform and hook the rope with a paw."""
        ball, s = self.w.dangle, self.scale
        x = ball.points[0][0] * s
        side = 1 if self._inside(x - PAW * s) == x - PAW * s else -1
        yield from self._travel(x - side * PAW * s, 20)
        self.facing = side
        for _ in range(self.rng.randint(3, 6)):
            for t in self._for(self.rng.uniform(.4, 1.2)):
                yield self._show("crouch", int(t * 8) % 4, "wide", (1, 1))
            if not self.w.dangle:
                return
            if not ball.held:
                ball.hit(self.rng.choice((-1, 1)) * self.rng.uniform(40, 110), 0)
            for t in self._for(.5):
                yield self._show("fish", int(t * 12) % 4, "wide", (1, 1))
        for _ in self._for(1.5):
            yield self._show("sit", eyes="happy")

    def _icon(self):
        options = self._playable()
        if not options:
            for _ in self._for(1.5):
                yield self._show("sit", eyes="wide", look=(0, 1))
            return
        self._icon_after = self.clock + self.rng.uniform(90, 240)
        home, spot, side = self.rng.choice(options[:4])
        toy = self.toy = Toy(home, *home)
        s = self.scale

        def spot_at(cx, cy):  # sprite cell to desktop
            return self.x + (cx - W / 2) * side * s, self.y + (cy - GROUND) * s

        def carry(to, seconds, arc=0):
            a, b = toy.x, toy.y
            for t in self._for(seconds):
                u = t / seconds
                toy.x = a + (to[0] - a) * u
                toy.y = b + (to[1] - b) * u - arc * s * 4 * u * (1 - u)
                yield u
            toy.x, toy.y = to

        yield from self._travel(spot, 40)
        self.facing = side
        for t in self._for(.9):
            yield self._show("crouch", 0, "wide", (1, 1))
        for t in self._for(2.4):  # scratch, scratch
            busy = t % .8 < .55
            toy.x = home[0] + (s * .7 * math.sin(t * 34) if busy else 0)
            yield self._show("fish", int(t * 12) % 4 if busy else 1, "wide", (1, 1))
        toy.x = home[0]

        paws = spot_at(43, 38)
        for u in carry(paws, .5, 4):
            yield self._show("fish" if u < .4 else "hold", 1, "wide", (1, 1 if u < .4 else 0))
        for t in self._for(1.4):  # turn it over, have a sniff
            toy.y = paws[1] - s * (1 + math.sin(t * 7))
            yield self._show("hold", round(1 + math.sin(t * 7)), look=(1, 1))
        toy.y = paws[1]
        for height in (12, 17, 22):
            for u in carry(paws, .5 + height / 60, height):
                up = .2 < u < .8
                yield self._show("hold", 3 if u < .2 else 0, "wide", (1, -1 if up else 0), "open" if up else "cat")
            for _ in self._for(.25):
                yield self._show("hold", 0, "happy", (1, 0))
        ground = spot_at(52, 44)
        for _ in carry(ground, .35, 5):
            yield self._show("crouch", 0, "wide", (1, 0))
        for _ in range(4):  # bat it about
            for t in self._for(self.rng.uniform(.3, .6)):
                yield self._show("crouch", int(t * 14) % 4, "wide", (1, 0))
            for u in carry(ground, .4, self.rng.uniform(5, 10)):
                yield self._show("crouch", 0, "wide", (1, -1 if .2 < u < .8 else 0), "open")
        for _ in carry(paws, .35, 3):
            yield self._show("hold", 1, "half", (1, 0))
        for t in self._for(1.2):  # one last cuddle
            yield self._show("hold", 1, "happy", (0, 1))

        for u in carry(home, .6, 3):  # and back exactly where it was
            yield self._show("hold" if u < .5 else "fish", 1, look=(1, 1))
        for t in self._for(.6):
            yield self._show("fish", int(t * 8) % 4, look=(1, 1))  # pat, pat
        self.toy = None
        for _ in self._for(2):
            yield self._show("sit", eyes="happy")

    def _cling(self):
        while self.clock - self._moved_at < .6:
            yield self._show("crouch", int(self.clock * 10) % 4, "wide", (0, 0))
        for _ in self._for(1):
            yield self._show("sit", eyes="wide")

    def _held(self):
        swing, last = 0.0, self.w.cursor[0]
        while True:
            x, y = self.w.cursor
            speed = (x - last) / max(self.dt, 1e-3) / self.scale
            swing += (clamp(-speed / 60, -2, 2) - swing) * min(1, self.dt * 9)
            last, self.x, self.y = x, x, y + SCRUFF * self.scale
            yield self._show("held", round(swing * self.facing), "wide" if abs(swing) > .8 else "half",
                             (0, 0), tail=0)

    def _fly(self, vx, vy, pose, past=(), look=(0, 0)):
        """Ballistic flight until something is underfoot. `past` is the windows to drop past."""
        self.grounded, self.perch, self.w = False, None, self.base
        t = 0.0
        while True:
            vy += GRAVITY * self.scale * self.dt
            self.x = self._inside(self.x + vx * self.dt)
            above = self.y
            self.y += vy * self.dt
            if vy > 0:
                under = [l for l in self.w.ledges if l.window not in past
                         and above <= l.y <= self.y and l.left <= self.x <= l.right]
                if under:
                    self._stand_on(min(under, key=lambda l: l.y))
                    break
                if self.y >= self.w.floor:
                    self.y = self.w.floor
                    break
            t += self.dt
            yield self._show(pose, int(t * 12) % 2, "wide", look, "open")
        self.grounded = True

    def _fall(self, vx, vy):
        top = self.y
        yield from self._fly(vx, vy, "fall")
        for _ in self._for(.28 if self.y - top > 25 * self.scale else .1):
            yield self._show("land", eyes="squint", look=(0, 0))
        for _ in self._for(1.2):
            yield self._show("sit", eyes="open", look=(0, 0))
        yield from self._groom()  # meant to do that
