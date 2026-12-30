"""The landing page's counterpart of app.py: runs the real cat in a visitor's browser.

docs/worker.js calls `turn` about 30 times a second. In goes what the page measured (in CSS
pixels) and what the visitor did, out comes what to draw. Nothing in here knows about browsers,
so tests/test_site.py can play with it for hours.
"""

import base64
import json
import math
import time

from deskcat import ask
from deskcat.brain import ASLEEP, BALL, Ball, Bowl, Cat, Dangle, Ledge, World, clamp, tree_ledges
from deskcat.diary import Diary
from deskcat.inbox import Message
from deskcat.props import art
from deskcat.sprites import COATS, GROUND, H, HEAD, W, colour, render

GREET = 4  # seconds until the cat brings the first message
LINGER = 15  # seconds it waits with one the visitor didn't ask for


class Stage(Diary):
    def __init__(self, x, floor, scale, rng=None):
        self.settings = {"reminders": [], "focus": None}
        self.mail, self.idle, self.scale = [], 0, scale
        self.cat = Cat(x, floor, scale, rng)
        self.ball = Ball(x - 60 * scale, floor)
        self.bowls = {"food": Bowl(0), "water": Bowl(0)}
        self.rope, self.card = Dangle(), Dangle()  # the tree's, and the one in the pictures
        self.coat = "Ginger"
        self.resting = self.asking = False
        self.greeted = False
        self.spoke = 0  # how long the cat has been showing the message
        self.sent = set()  # pictures the page has already
        self.reply = None
        self.cat._do("stretch")  # the page showed the cat asleep until now

    def _set(self, field, value):
        self.settings[field] = value

    # --- what the visitor does, by the name the page gives it ------------------------------

    def do_wear(self, coat, show=False):
        if coat in COATS:
            self.coat = coat
            if show:
                self.cat.agree()

    def do_click(self):
        if self.cat.speaking or self.cat.thought:
            self._dismiss()
        else:
            self.cat.click()

    def do_rub(self, pixels):
        self.cat.rub(min(pixels / self.scale, 12))

    def do_grab(self):
        self.cat.grab()

    def do_drop(self, vx, vy):
        self.cat.drop(vx, vy)

    def do_ball_grab(self):
        self.resting = False
        self.ball.held, self.ball.carried, self.ball.thrown = True, False, False

    def do_ball_move(self, x, y):
        if self.ball.held:
            self.ball.x, self.ball.y = x, y + BALL * self.scale

    def do_ball_drop(self, vx, vy):
        limit = 300 * self.scale
        self.ball.held, self.resting = False, False
        self.ball.vx, self.ball.vy = clamp(vx, -limit, limit), clamp(vy, -limit, limit)
        self.ball.thrown = math.hypot(self.ball.vx, self.ball.vy) > 50 * self.scale

    def do_rope_move(self, x, y):
        self.rope.held = x, y

    def do_rope_drop(self, vx, vy):
        if self.rope.held and self.rope.points:
            self.rope.held = None
            self.rope.hit(*(clamp(v / self.rope.scale, -260, 260) for v in (vx, vy)))
            self.cat.tease()
        self.rope.held = None

    def do_card_hit(self, vx, vy):
        if self.card.points:
            self.card.hit(vx, vy)

    def do_fill(self, name):
        self.bowls[name].level = 3
        self.cat.served(name)

    def do_dismiss(self):
        self._dismiss()

    def do_press(self):
        self._press_button()

    def do_rest(self, on):
        self.resting = on
        if on and self.cat.grounded:
            self.cat._do("focus")
        elif not on:
            self._set("focus", None)

    def do_asking(self, on):
        self.asking = on

    def do_type(self, text):
        heard = ask.understand(text)
        if not heard.does and ask.QUESTION.match(text.strip()):  # there is no AI on the page
            heard = heard._replace(reply='At home I can ask an AI. Here, try "tea in 10 seconds"')
        self.reply = heard.reply, bool(heard.does)

    def do_ask(self, text):
        request = ask.understand(text)
        if request.does:
            self.greeted = True  # what they asked for comes before the cat's own errands
            self._asked(request)

    # --- each tick -------------------------------------------------------------------------

    def tick(self, dt, view, events=()):
        for name, *args in events:
            getattr(self, "do_" + name)(*args)
        dt = clamp(dt, 0, .1)
        s = self.scale = self.cat.scale = view["scale"]
        width, floor, self.idle = view["width"], view["floor"], view["idle"]
        cat, ball, tree = self.cat, self.ball, view["tree"]
        self._keep_time(time.time())
        self._errands(dt, view)

        ledges = tuple(self._ledges(view["windows"], width, floor))
        if tree is not None:
            ledges += tree_ledges(tree, floor, s)
        ball.update(dt, 0, width, floor, s, ledges, [(k, view[k]) for k in ("house", "tree", "food", "water") if view[k] is not None])
        for name, bowl in self.bowls.items():
            bowl.x = view[name] if view[name] is not None else bowl.x
        if view["rope"]:  # it swings wherever it can be seen, but the cat only reaches it at its own size
            x, size = view["rope"]
            self.rope.update(dt, x, floor, size)
            if tree is not None:
                self.rope.meet(ball, dt)
        if view["card"]:
            self.card.update(dt, 0, 0, 1)
        icons = tuple(map(tuple, view["icons"]))
        bowls = [self.bowls[n] if view[n] is not None else None for n in self.bowls]
        frame = cat.update(dt, World(
            0, width, floor, tuple(view["cursor"]), self.idle, view["hour"], ledges, icons,
            view["house"], tree, ball, *bowls, mail=self._mail(),
            focus=self.resting or self.settings["focus"] is not None,
            dangle=self.rope if tree is not None and self.rope.points else None, asking=self.asking))
        return self._draw(frame, icons)

    def _errands(self, dt, view):
        if not self.greeted and self.cat.clock > GREET and view["greet"] and not self.resting:
            self.greeted = True
            self.mail.append(Message("pytest", "done in 4m 12s", window=1))
        self.spoke = self.spoke + dt if self.cat.speaking else 0
        message = self._mail()
        if self.spoke > LINGER and message and message.letter and not message.reminder:
            self.mail.remove(message)

    def _ledges(self, windows, width, floor):
        """Both edges of the page's windows, where there is room for the cat. As desktop.ledges does."""
        s = self.scale
        for number, left, top, right, bottom, button in windows:
            a, z = max(0, left), min(width, right)
            if z - a >= 52 * s:
                if 38 * s <= top <= floor - 30 * s:
                    yield Ledge(number, a, z, top, bottom, left, button)
                if 38 * s <= bottom <= floor - 8 * s:
                    yield Ledge(-number, a, z, bottom, bottom, left)

    def _draw(self, frame, icons):
        cat, s, ball = self.cat, self.scale, self.ball
        left, top = cat.x - W * s / 2, cat.y - GROUND * s
        hx, hy = HEAD[cat._pose]
        pictures = {}
        out = {
            "cat": [self._picture(pictures, ("cat", self.coat, *frame), lambda: self._cells(frame)), left, top, cat.facing],
            "ball": [self._prop(pictures, "ball", round(ball.turn / math.tau * 8) % 8), ball.x, ball.y],
            "house": self._prop(pictures, "house", 2 * self._bar()),
            **{n: self._prop(pictures, n, math.ceil(b.level)) for n, b in self.bowls.items()},
            "fx": [[p.kind, left + p.x * s, top + p.y * s, 1 if p.age < p.life * .75 else .67] for p in cat.particles],
            "held": cat.holding and [cat.holding, left + (hx + 6 if cat.facing > 0 else W - hx - 6) * s, top + (hy + 7) * s],
            "rope": self._string(self.rope), "card": self._string(self.card),
            "toy": [icons.index(cat.toy.home), cat.toy.x, cat.toy.y] if cat.toy and cat.toy.home in icons else None,
            "minimise": cat.wants, "say": None, "reply": self.reply,
            "asleep": cat.doing in ASLEEP and cat._pose in ("den", "sleep"),
            "resting": self.resting or self.settings["focus"] is not None,
            "doing": cat.doing, "pictures": pictures}
        cat.wants = self.reply = None
        if message := cat.thought or (self._mail() if cat.speaking else None):
            mark = message.mark if message.mark is not None else "✓" if message.ok else "✗"
            out["say"] = dict(title=message.title, detail=f"{mark} {message.detail}".strip(), ok=message.ok, button=message.button,
                              window=message.window, x=cat.x + (hx - W / 2) * cat.facing * s, y=cat.y + (hy - 13 - GROUND) * s)
        return out

    @staticmethod
    def _string(dangle):
        """The rope's points, from its hook, in cells."""
        return [[round(p[0] - dangle.points[0][0], 2), round(p[1] - dangle.points[0][1], 2)] for p in dangle.points]

    def _cells(self, frame):
        return W, H, {at: colour(self.coat, k) for at, k in render(frame).items()}

    def _prop(self, pictures, kind, step):
        def draw():
            w, h, _, cells = art(kind, step)
            return w, h, cells
        return self._picture(pictures, (kind, step), draw)

    def _picture(self, pictures, key, draw):
        """The name of a picture. The first time, the picture goes along."""
        name = "-".join(map(str, key))
        if name not in self.sent:
            self.sent.add(name)
            w, h, cells = draw()
            pixels = bytearray(4 * w * h)
            for (x, y), k in cells.items():
                if 0 <= x < w and 0 <= y < h:
                    pixels[4 * (y * w + x):4 * (y * w + x) + 4] = bytes.fromhex(k[1:]) + b"\xff"
            pictures[name] = [w, h, base64.b64encode(pixels).decode()]
        return name


stage = None


def turn(text):
    """One tick, for the page: JSON in, JSON out."""
    global stage
    dt, view, events = json.loads(text)
    if stage is None:
        stage = Stage(view["x"], view["floor"], view["scale"])
    return json.dumps(stage.tick(dt, view, events))
