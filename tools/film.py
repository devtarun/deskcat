"""Films the cat for the readme and for posts, and takes the picture that goes with links to the page:

    python tools/film.py docs/deskcat.gif
    python tools/film.py docs/social.png

The cat is the real one, brain, drawings and all. Only the desktop around it is made up, so nothing of
anyone's own is in the picture. Needs Pillow (pip install pillow), which deskcat itself doesn't.
"""

import math
import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from deskcat.brain import BALL, Ball, Bowl, Cat, Dangle, Ledge, World, tree_ledges  # noqa: E402
from deskcat.inbox import Message  # noqa: E402
from deskcat.props import art  # noqa: E402
from deskcat.sprites import GROUND, H, HEAD, STRIDE, W, colour, icon, render  # noqa: E402

WIDTH, HEIGHT, FLOOR, S = 960, 540, 492, 3
DT = .04  # seconds a frame, which GIF counts in hundredths
HOUSE, TREE, FOOD, WATER = 850, 118, 262, 334
SKY, BAR, INK = ("#4aa8ec", "#63b7f2", "#82c8f8", "#a3d8fc", "#c2e6ff"), "#202a40", "#2a1d1a"
FONTS = {"text": "segoeui.ttf", "bold": "seguisb.ttf", "code": "consola.ttf"}


def font(kind, size):
    return ImageFont.truetype(FONTS[kind], size)


def picture(w, h, cells, scale=S):
    image = Image.new("RGBA", (w, h))
    for (x, y), k in cells.items():
        if 0 <= x < w and 0 <= y < h:
            image.putpixel((x, y), (*bytes.fromhex(k[1:]), 255))
    return image.resize((w * scale, h * scale), Image.NEAREST)


class Star(Cat):
    """The cat, told what to do first. How it does it is its own business."""

    def _enter(self):
        report = next(l for l in self.w.ledges if l.window == 2)
        yield from self._climb_to(report, report.button - 40 * S, 110, "run", STRIDE)
        yield from self._prank()


class Film:
    def __init__(self):
        self.cat = Star(-30 * S, FLOOR, S, random.Random(4))
        self.cat._do("enter")
        self.ball = Ball(430, FLOOR)
        self.rope, self.bowls = Dangle(), {"food": Bowl(FOOD), "water": Bowl(WATER)}
        self.cursor, self.t = (640, 430), 0.0
        self.happy = 0.0  # how long the cat has been, about the ball
        self.shrunk = 0.0  # how far the report has gone into the taskbar
        self.scene, self.since, self.mail = "climb", 0.0, None
        self.back = self._wallpaper()
        self.report = self._report()

    # --- the story --------------------------------------------------------------------

    def _cut(self, scene):
        self.scene, self.since = scene, self.t

    def _direct(self):
        cat, ball, t = self.cat, self.ball, self.t - self.since
        if cat.wants is not None:
            self.shrunk = max(self.shrunk, .01)
            cat.wants = None
        if self.shrunk:
            self.shrunk = min(1, self.shrunk + DT / .28)
        if self.scene == "climb" and self.shrunk == 1 and cat.grounded and cat.perch is None and cat._pose == "sit":
            self._cut("play")
            self.start = self.cursor
            cat._do("sit")  # that's enough of getting over the fall
        elif self.scene == "play":  # fetch the ball, hold it up, and throw it
            path = [(0, self.start), (.5, (ball.x, FLOOR - BALL * S)) if not ball.held else (.5, (430, FLOOR - BALL * S)),
                    (1.0, (400, 400)), (1.9, (380, 390)), (2.05, (440, 350))]
            self.cursor = self._along(path, t)
            if t >= .5:
                ball.held = True
                ball.x, ball.y = self.cursor[0], self.cursor[1] + BALL * S
            if t >= 2.05:
                ball.held, ball.thrown, ball.vx, ball.vy = False, True, 560, -520
                self._cut("fetch")
        elif self.scene == "fetch":
            self.cursor = self._along([(0, (440, 350)), (.6, (500, 420))], t) if not self.happy else \
                self._along([(0, (500, 420)), (.7, (640, 400))], self.happy)  # out of the picture's way
            if cat.doing == "fetch" and not ball.carried and cat._pose == "sit" and t > 1:
                self.happy += DT
                if self.happy > 1.3:
                    self.mail = Message("npm test", "done in 4m 12s", window=1)
                    self._cut("message")
                    cat._do("sit")  # rather than ask for another throw first

    @staticmethod
    def _along(path, t):
        for (t0, a), (t1, b) in zip(path, path[1:]):
            if t <= t1:
                u = max(0, (t - t0) / (t1 - t0))
                u = u * u * (3 - 2 * u)
                return tuple(p + (q - p) * u for p, q in zip(a, b))
        return path[-1][1]

    CAPTIONS = {"climb": "A cat that lives on your taskbar", "play": "Throw the ball...", "fetch": "...and get it back",
                "message": "It tells you when your build is done"}

    @property
    def caption(self):
        return "It helps with your windows" if self.scene == "climb" and (self.cat.perch is not None or self.cat._pose == "climb" or self.shrunk) \
            else self.CAPTIONS[self.scene]

    @property
    def over(self):
        return self.scene == "message" and self.t - self.since > 3.6

    def tick(self):
        self.t += DT
        self._direct()
        ledges = [Ledge(1, 214, 556, 84, 330, 214), Ledge(-1, 214, 556, 330, 330, 214)]
        if not self.shrunk:
            ledges = [Ledge(2, *self.PLACE[::2], self.PLACE[1], self.PLACE[3], self.PLACE[0], self.PLACE[2] - 115)] + ledges[:1]
        ledges = (*ledges, *tree_ledges(TREE, FLOOR, S))
        self.ball.update(DT, 0, WIDTH, FLOOR, S, ledges, [("house", HOUSE), ("tree", TREE), ("food", FOOD), ("water", WATER)])
        self.rope.update(DT, TREE, FLOOR, S)
        self.rope.meet(self.ball, DT)
        left = -60 * S if self.cat.x < 20 * S else 0  # it comes from outside the picture
        self.frame = self.cat.update(DT, World(left, WIDTH, FLOOR, self.cursor, 0, 12, ledges, house=HOUSE, tree=TREE, ball=self.ball,
                                               dangle=self.rope, mail=self.mail, **self.bowls))
        return self._draw(self.frame)

    # --- the picture ------------------------------------------------------------------

    PLACE = 372, 214, 752, 408  # the report's window

    def _wallpaper(self):
        image = Image.new("RGB", (WIDTH, HEIGHT), SKY[-1])
        d = ImageDraw.Draw(image)
        for i, shade in enumerate(SKY):
            d.rectangle((0, i * 66, WIDTH, HEIGHT), fill=shade)
        for base, high, wide, shift, shade in ((372, 40, 210, 0, "#8fce74"), (420, 34, 150, 2, "#68b45c"), (462, 18, 110, 4, "#4a9850")):
            for x in range(0, WIDTH, 6):
                y = round((base - high * math.sin(x / wide + shift)) / 6) * 6
                d.rectangle((x, y, x + 5, HEIGHT), fill=shade)
        d.rectangle((0, FLOOR, WIDTH, HEIGHT), fill=BAR)
        for i, shade in enumerate(("#f2a65a", "#7fb2e5", "#8fce74", "#e8705f", "#c9a7eb")):
            x = WIDTH // 2 - 110 + i * 46
            d.rounded_rectangle((x, FLOOR + 11, x + 26, FLOOR + 37), 6, fill=shade)
        d.text((WIDTH - 20, FLOOR + 24), "10:24", font=font("text", 17), fill="#e8ecf4", anchor="rm")
        for kind, x in (("house", HOUSE), ("tree", TREE)):
            self._prop(image, kind, 0, x, FLOOR)
        return image

    @staticmethod
    def _frame(w, h, title, dark):
        """An empty window."""
        image = Image.new("RGBA", (w, h))
        d = ImageDraw.Draw(image)
        d.rectangle((0, 0, w - 1, h - 1), fill="#161c2a" if dark else "#ffffff", outline="#0e131e" if dark else "#a9b4c4")
        d.rectangle((1, 1, w - 2, 32), fill="#2a3348" if dark else "#e6ebf3")
        ink = "#dfe5f0" if dark else "#39455a"
        d.text((14, 17), title, font=font("text", 16), fill=ink, anchor="lm")
        for i, x in enumerate((w - 115, w - 69, w - 23)):
            if i == 0:
                d.line((x - 5, 17, x + 5, 17), fill=ink)
            elif i == 1:
                d.rectangle((x - 5, 12, x + 5, 22), outline=ink)
            else:
                d.line((x - 5, 12, x + 5, 22), fill=ink)
                d.line((x - 5, 22, x + 5, 12), fill=ink)
        return image, d

    def _terminal(self):
        image, d = self._frame(342, 246, "Terminal", True)
        done = self.scene == "message"
        lines = [("> npm test", "#dfe5f0"), ("", "")]
        so_far = 3 if done else min(2, int(self.t / 2.5))  # the last test is the slow one
        lines += [(f"{'PASS' if i < so_far else ' RUN'}  {name}", "#8fce74" if i < so_far else "#77839a")
                  for i, name in enumerate(("sign-in", "search", "checkout")) if i <= so_far]
        if done:
            lines += [("", ""), ("210 passed (4m 12s)", "#dfe5f0")]
        for i, (text, shade) in enumerate(lines):
            if text:
                d.text((16, 46 + i * 24), text, font=font("code", 17), fill=shade)
        return image

    def _report(self):
        l, t, r, b = self.PLACE
        image, d = self._frame(r - l, b - t, "Quarterly report", False)
        d.text((22, 48), "Quarterly report", font=font("bold", 22), fill="#39455a")
        for i, wide in enumerate((150, 132, 146, 90)):
            d.rectangle((22, 92 + i * 20, 22 + wide, 99 + i * 20), fill="#d5dce7")
        for i, high in enumerate((28, 46, 38, 64, 84)):
            d.rectangle((212 + i * 30, 172 - high, 232 + i * 30, 172), fill="#7fb2e5")
        return image

    @staticmethod
    def _prop(image, kind, step, x, y):
        w, h, ground, cells = art(kind, step)
        drawn = picture(w, h, cells)
        image.paste(drawn, (round(x - w * S / 2), round(y - ground * S)), drawn)

    def _icon(self, image, kind, x, y, scale=S):
        w, h, cells = icon(kind)
        drawn = picture(w, h, cells, scale)
        image.paste(drawn, (round(x - w * scale / 2), round(y - h * scale / 2)), drawn)

    def _bubble(self, image, x, bottom, k=1):
        """As bubble.py draws it, k times as large."""
        d, s, message = ImageDraw.Draw(image), S * k, self.mail
        title, detail, tick = font("bold", 21 * k), font("text", 19 * k), ImageFont.truetype("seguisym.ttf", 18 * k)
        w = round(max(d.textlength(message.title, title) + 40 * k, d.textlength(message.detail, detail) + 22 * k) + 36 * k)
        h = 76 * k
        l, t = round(min(max(x - w / 2, 0), image.width - w)), round(bottom - h - 4 * s)
        for grow, fill in ((0, "#4a2f2a"), (s, "#fffaf0")):
            for a, b in ((0, 2), (1, 1), (2, 0)):
                d.rectangle((l + a * s + grow, t + b * s + grow, l + w - a * s - grow - 1, t + h - b * s - grow - 1), fill=fill)
        for i, (fill, inset) in enumerate((("#4a2f2a", 0), ("#fffaf0", s))):
            for row in range(4 - i):
                half, y = (4 - row) * s - inset, t + h + (row - i) * s
                if half > 0:
                    d.rectangle((x - half, y, x + half - 1, y + s - 1), fill=fill)
        d.text((l + 18 * k, t + 12 * k), message.title, font=title, fill=INK)
        d.text((l + 18 * k, t + 40 * k), "✓", font=tick, fill="#2f8f4e")
        d.text((l + 40 * k, t + 38 * k), message.detail, font=detail, fill="#2f8f4e")
        for i in range(5):
            for at in {i, 4 - i}:
                a, b = l + w - 26 * k + at * 2 * k, t + 14 * k + i * 2 * k
                d.rectangle((a, b, a + 2 * k - 1, b + 2 * k - 1), fill="#a08c80")

    def _mouth_of_cat(self):
        hx, hy = HEAD[self.cat._pose]
        return round(self.cat.x + (hx - W / 2) * self.cat.facing * S), self.cat.y + (hy - 13 - GROUND) * S

    def _draw(self, frame, bare=False):
        """Bare is only the cat and its belongings."""
        cat, image = self.cat, self.back.copy()
        windows = [] if bare else [(self._terminal(), 214, 84)]
        if self.shrunk < 1 and not bare:
            u, (l, t, r, b) = self.shrunk ** 1.5, self.PLACE
            size = max(1, round((r - l) * (1 - .9 * u))), max(1, round((b - t) * (1 - .9 * u)))
            middle = (l + r) / 2 + (WIDTH / 2 - 50 - (l + r) / 2) * u, (t + b) / 2 + (FLOOR + 10 - (t + b) / 2) * u
            windows.append((self.report.resize(size), round(middle[0] - size[0] / 2), round(middle[1] - size[1] / 2)))
        for window, x, y in windows:
            image.paste(window, (x, y), window)
        # The furniture and the taskbar are always in front of windows.
        for box in ((0, 300, 214, HEIGHT), (752, 300, WIDTH, HEIGHT), (0, FLOOR, WIDTH, HEIGHT)):
            image.paste(self.back.crop(box), box[:2])
        d = ImageDraw.Draw(image)
        d.line([(p[0] * S, p[1] * S) for p in self.rope.points], fill="#6b5a50", width=2)
        self._prop(image, "knob", 0, self.rope.x, self.rope.y)

        left, top = round(cat.x - W * S / 2), round(cat.y - GROUND * S)
        drawn = picture(W, H, {at: colour("Ginger", k) for at, k in render(frame, cat.facing < 0).items()})
        image.paste(drawn, (left, top), drawn)
        for p in cat.particles:
            self._icon(image, p.kind, left + p.x * S, top + p.y * S, S if p.age < p.life * .75 else S - 1)
        hx, hy = HEAD[cat._pose]
        if cat.holding:
            self._icon(image, cat.holding, left + (hx + 6 if cat.facing > 0 else W - hx - 6) * S, top + (hy + 7) * S)
        self._prop(image, "ball", round(self.ball.turn / math.tau * 8) % 8, self.ball.x, self.ball.y)
        for name, bowl in self.bowls.items():
            self._prop(image, name, math.ceil(bowl.level), bowl.x, FLOOR)
        if bare:
            return image
        if cat.speaking:
            self._bubble(image, *self._mouth_of_cat())
        x, y = map(round, self.cursor)
        arrow = [(0, 0), (0, 20), (5, 16), (8, 23), (12, 21), (9, 14), (15, 14)]
        ImageDraw.Draw(image).polygon([(x + a, y + b) for a, b in arrow], fill="#ffffff", outline="#1a1a1a")
        words = font("bold", 28)
        d = ImageDraw.Draw(image)
        half = d.textlength(self.caption, words) / 2 + 20
        d.rounded_rectangle((WIDTH / 2 - half, 18, WIDTH / 2 + half, 66), 10, fill=BAR)
        d.text((WIDTH / 2, 42), self.caption, font=words, fill="#fffaf0", anchor="mm")
        return image


def shoot():
    film, frames = Film(), []
    while not film.over and film.t < 40:
        frames.append(film.tick())
    return frames


def poster():
    """The end of the film from nearby, 1280 by 640 as GitHub wants it."""
    film = Film()
    film._draw = lambda frame: None
    while not film.over:
        film.tick()
    left, top = 300, HEIGHT - 320
    image = Film._draw(film, film.frame, bare=True).crop((left, top, left + 640, HEIGHT)).resize((1280, 640), Image.NEAREST)
    x, bottom = film._mouth_of_cat()
    film._bubble(image, (x - left) * 2, (bottom - top) * 2, 2)
    d = ImageDraw.Draw(image)
    d.rectangle((1180, (FLOOR - top) * 2 + 8, 1280, 640), fill=BAR)  # the clock, half out of the picture
    d.text((640, 28), "deskcat", font=font("bold", 92), fill="#14304f")
    d.text((644, 142), "A pixel-art cat for", font=font("text", 42), fill="#14304f")
    d.text((644, 192), "your Windows taskbar", font=font("text", 42), fill="#14304f")
    return image


def save(frames, path):
    """One palette for the whole film, so that only what moves takes up room."""
    some = frames[::12]
    sheet = Image.new("RGB", (WIDTH, HEIGHT * len(some)))
    for i, frame in enumerate(some):
        sheet.paste(frame, (0, HEIGHT * i))
    palette = sheet.quantize(200, Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    flat = [f.quantize(palette=palette, dither=Image.Dither.NONE) for f in frames]
    flat[0].save(path, save_all=True, append_images=flat[1:], duration=round(DT * 1000), loop=0, optimize=False, disposal=1)


def main(path):
    if path.endswith(".png"):
        poster().save(path, optimize=True)
        return
    frames = shoot()
    save(frames, path)
    print(f"{len(frames) * DT:.1f} s, {Path(path).stat().st_size / 1e6:.2f} MB")


if __name__ == "__main__":
    main(sys.argv[1])
