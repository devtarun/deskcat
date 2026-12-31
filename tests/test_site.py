import contextlib
import html
import importlib.util
import io
import json
import random
import re
import shlex
import struct
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import stage as page  # noqa: E402
from deskcat import app, brain, command, connect, desktop  # noqa: E402

DT = 1 / 30
TOOLS = Path(__file__).resolve().parent.parent / "tools"
_spec = importlib.util.spec_from_file_location("site_generator", TOOLS / "site.py")  # Python has a module called site itself
generator = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(generator)


def view(**kw):
    return {"width": 1300, "floor": 700, "scale": 3, "cursor": [600, 100], "idle": 0, "hour": 14,
            "windows": [[1, 700, 250, 1200, 520, 1080]], "icons": [[400 + 90 * i, 728] for i in range(7)],
            "house": 900, "tree": 1150, "rope": [1150, 3], "food": 60, "water": 160, "card": True, "greet": False, **kw}


class Playing(unittest.TestCase):
    def setUp(self):
        self.stage = page.Stage(500, 700, 3, random.Random(1))
        self.now = time.time()
        clock = mock.patch("time.time", lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)

    def run_for(self, seconds, *events, until=None, **kw):
        for i in range(round(seconds / DT)):
            self.now += DT
            out = self.stage.tick(DT, view(**kw), events if i == 0 else ())
            if until and until(out):
                break
        return out


class Stage(Playing):
    def test_brings_the_first_message_and_gives_up_on_it(self):
        out = self.run_for(30, greet=True, until=lambda o: o["say"])
        self.assertEqual((out["say"]["title"], out["say"]["detail"], out["say"]["window"]), ("pytest", "✓ done in 4m 12s", 1))
        out = self.run_for(20, greet=True, until=lambda o: not o["say"])
        self.assertIsNone(out["say"])

    def test_a_reminder_waits_to_be_dismissed(self):
        self.run_for(1, ["ask", "tea in 10 seconds"])
        out = self.run_for(60)
        self.assertEqual(out["say"]["title"], "Tea")
        self.assertIsNone(self.run_for(1, ["dismiss"])["say"])

    def test_says_what_it_understood(self):
        self.assertEqual(self.run_for(DT, ["type", "focus for 50 min"])["reply"][1], True)
        self.assertEqual(self.run_for(DT, ["type", "tea"])["reply"][1], False)
        self.assertIn("ask an AI", self.run_for(DT, ["type", "what is the capital of australia"])["reply"][0])

    def test_rests_until_woken(self):
        self.run_for(2)
        out = self.run_for(200, ["rest", True])
        self.assertTrue(out["asleep"] and out["resting"])
        out = self.run_for(3, ["rest", False])
        self.assertFalse(out["asleep"] or out["resting"])

    def test_focus_ends_with_a_suggestion(self):
        self.run_for(2, ["ask", "focus for 1 min"])
        out = self.run_for(50)
        self.assertTrue(out["asleep"])
        self.assertNotEqual(out["house"], "house-0")
        out = self.run_for(60, until=lambda o: o["say"])
        self.assertEqual(out["say"]["title"], "1 minutes done")

    def test_the_ball_knocks_the_one_on_the_tree(self):
        self.run_for(1)
        rope, ball = self.stage.rope, self.stage.ball
        rest = rope.x
        ball.x, ball.y, ball.vx, ball.vy = rest + 36, 700 - 28 * 3, -450, 0
        self.run_for(DT * 4)
        self.assertGreater(abs(rope.x - rest), 9)
        self.assertGreater(ball.vx, -300)

    def test_pictures_are_sent_once(self):
        first = self.run_for(DT)
        self.assertIn(first["cat"][0], first["pictures"])
        self.assertNotIn("house-0", self.run_for(DT)["pictures"])

    def test_speaks_json(self):
        with mock.patch.object(page, "stage", None):
            self.assertIn("cat", json.loads(page.turn(json.dumps([DT, view(x=300), [["wear", "Black"]]]))))


class Visitors(Playing):
    """Whatever scrolls away, changes size or gets thrown, nothing breaks and the cat stays on the page."""

    def ten_minutes(self, seed):
        rng = random.Random(seed)
        self.stage = page.Stage(500, 700, 3, rng)
        doings = [
            lambda: ["click"], lambda: ["rub", rng.uniform(0, 90)], lambda: ["grab"], lambda: ["drop", rng.uniform(-3e3, 3e3), rng.uniform(-3e3, 3e3)],
            lambda: ["ball_grab"], lambda: ["ball_move", rng.uniform(0, 1300), rng.uniform(0, 700)],
            lambda: ["ball_drop", rng.uniform(-3e3, 3e3), rng.uniform(-3e3, 3e3)],
            lambda: ["rope_move", rng.uniform(0, 1300), rng.uniform(0, 700)], lambda: ["rope_drop", rng.uniform(-999, 999), 0],
            lambda: ["card_hit", 100, -40], lambda: ["fill", rng.choice(["food", "water"])], lambda: ["dismiss"], lambda: ["press"],
            lambda: ["rest", rng.random() < .3], lambda: ["asking", rng.random() < .3], lambda: ["type", rng.choice(["", "tea at 5", "zz"])],
            lambda: ["ask", rng.choice(["tea in 5 seconds", "focus for 1 min", "end focus", "what"])],
            lambda: ["wear", rng.choice(["Calico", "Black", "nonsense"]), True]]
        kw, held = {}, False
        for i in range(round(600 / DT)):
            self.now += DT
            if rng.random() < .01:  # the visitor scrolls or resizes
                gone = {k: None for k in ("house", "tree", "rope", "food", "water") if rng.random() < .4}
                kw = {"scale": rng.choice([2, 3, 4]), "width": rng.choice([360, 800, 1300]), "greet": rng.random() < .5,
                      "windows": [[1, 700, rng.uniform(-200, 700), 1200, 760, 1080]] if rng.random() < .7 else [],
                      "icons": [] if rng.random() < .2 else view()["icons"], "idle": rng.choice([0, 0, 0, 400]), **gone}
            if rng.random() < .05:
                kw["cursor"] = [rng.uniform(0, 1300), rng.uniform(0, 760)]
            events = [rng.choice(doings)()] if rng.random() < .02 else []
            v = view(**kw)
            out = self.stage.tick(DT, v, events)
            cat = self.stage.cat
            for n in (*out["cat"][1:3], *out["ball"][1:]):
                self.assertTrue(abs(n) < 5000, (seed, i, cat.doing, out["cat"], out["ball"]))
            if cat.doing != "held" and i % 30 == 0:
                self.assertTrue(-60 <= cat.x <= 1360 and cat.y <= v["floor"] + 60 * cat.scale, (seed, i, cat.doing, cat.x, cat.y))
        json.dumps(out)

    def test_one(self):
        self.ten_minutes(0)

    def test_two(self):
        self.ten_minutes(1)

    def test_three(self):
        self.ten_minutes(2)

    def test_four(self):
        self.ten_minutes(3)


class Page(unittest.TestCase):
    def test_a_link_to_it_comes_with_a_picture(self):
        docs = TOOLS.parent / "docs"
        text = (docs / "index.html").read_text("utf-8")
        said = dict(re.findall(r'<meta\s+property="og:([\w:]+)"\s+content="([^"]*)"', text))
        self.assertTrue(said["image"].startswith(said["url"]))
        data = (docs / said["image"].removeprefix(said["url"])).read_bytes()
        self.assertEqual(struct.unpack(">II", data[16:24]), (int(said["image:width"]), int(said["image:height"])))
        self.assertLess(len(data), 1_000_000)  # as much as GitHub takes

    def test_search_engines_are_told_the_same(self):
        docs = TOOLS.parent / "docs"
        text = (docs / "index.html").read_text("utf-8")
        url = re.search(r'property="og:url" content="([^"]*)"', text)[1]
        self.assertEqual(re.search(r'rel="canonical" href="([^"]*)"', text)[1], url)
        self.assertEqual(re.findall(r"<loc>(.*?)</loc>", (docs / "sitemap.xml").read_text("utf-8")), [url])
        told = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', text, re.S)[1])
        self.assertEqual(told["url"], url)
        for link in told["downloadUrl"]:
            self.assertIn(f'href="{link}"', text)
        self.assertTrue((docs / told["image"].removeprefix(url)).exists())
        icons = re.findall(r'<link rel="((?:apple-touch-)?icon)"[^>]*href="([^"]*)"', text)
        self.assertEqual({rel for rel, _ in icons}, {"icon", "apple-touch-icon"})
        for _, icon in icons:
            w, h = struct.unpack(">II", (docs / icon).read_bytes()[16:24])
            self.assertEqual((w, w % 48), (h, 0))  # square, and a size that Google takes

    """docs/index.html is written by hand, so somebody has to notice what it doesn't say."""

    # Deliberately not on the page: things any cat does, and settings that need no explaining.
    LEFT_OUT = {"sit", "wander", "groom", "loaf", "fish", "stretch", "yawn", "zoomies", "chase_tail", "hop_down"}

    def test_is_up_to_date(self):
        self.assertEqual(generator.stale(), [], "run: python tools/site.py")

    def test_bringing_it_up_to_date(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(generator, "DOCS", Path(folder)):
            page = (TOOLS.parent / "docs" / "index.html").read_text("utf-8")
            old = page.replace("It is time to stretch", "Bed time").replace(generator.facts()["heard"], "something else")
            self.assertNotEqual(old, page)
            Path(folder, "index.html").write_text(old, "utf-8")
            generator.main()
            self.assertEqual(generator.stale(), [])
            new = Path(folder, "index.html").read_text("utf-8")
            self.assertIn(generator.facts()["heard"], new)
            self.assertIn("It is time to stretch", new)
            self.assertEqual({p.name for p in Path(folder, "art").iterdir()}, {p.name for p in (TOOLS.parent / "docs" / "art").iterdir()})
        self.assertRaises(SystemExit, generator.fill, "a page without any facts")

    def test_the_cat_is_neither_he_nor_she(self):
        root = TOOLS.parent
        for path in (*root.glob("deskcat/*.py"), *root.glob("tools/*.py"), *root.glob("docs/*.*"), root / "README.md"):
            if path.suffix not in (".png", ".gif"):
                found = re.search(r".*\b(she|her|hers|he|him|his)\b.*", path.read_text("utf-8"), re.I)
                self.assertIsNone(found, path.name)

    def test_the_prompt_only_asks_for_what_there_is(self):
        prompt = generator.prompt()
        for words in ("install", "connect claude", "connect codex", "autostart on", 'say "Hello" "I\'m connected"', "uninstall"):
            self.assertRegex(prompt, rf'(?m)(: |"){re.escape(words)}($|"| \|)')
            args, done = shlex.split(words), mock.Mock(return_value="fine")
            with mock.patch.object(connect, args[0], done, create=True), mock.patch.object(command, "say", done), \
                    mock.patch.object(desktop, "READY", True), contextlib.redirect_stdout(io.StringIO()):
                command.run(args)
            done.assert_called_once()
        self.assertIn(str(connect.EXE).split("Local", 1)[-1].replace("/", "\\").lstrip("\\") if sys.platform == "win32" else "deskcat.exe", prompt)
        self.assertNotRegex(prompt, r"(?i)password|token")
        page = (generator.DOCS / "index.html").read_text("utf-8")
        self.assertEqual(re.findall(r'<code id="(\w+)"', page), re.findall(r'data-copies="(\w+)"', page))
        links = re.findall(r'https://github\.com/devtarun/deskcat/releases/[^\s"<)]*', page + prompt + (TOOLS.parent / "README.md").read_text("utf-8"))
        self.assertEqual(set(links), {f"https://github.com/devtarun/deskcat/releases/latest/download/{name}{end}" for name in ("deskcat-stable.exe", "deskcat-linux") for end in ("", ".sha256")})
        for name in ('NAME = "deskcat-stable"', 'LINUX = "deskcat-linux"'):
            self.assertIn(name, (TOOLS / "exe.py").read_text("utf-8"))
        self.assertNotIn(app.__version__, page + prompt)  # so that a release needs no change to the page
        self.assertEqual(html.unescape(re.search(r'<code id="prompt">([^<]*)<', page)[1]), prompt)

    def test_a_code_formatter_may_tidy_the_page(self):
        neat = generator.menu().replace("<li", "\n    <li").replace("</ul>", "</li>\n</ul>")
        self.assertEqual(generator.bare(neat), generator.bare(generator.menu()))
        self.assertNotEqual(generator.bare(neat.replace("Climb", "Jump")), generator.bare(generator.menu()))

    def test_mentions_every_trick_and_setting(self):
        page = (generator.DOCS / "index.html").read_text("utf-8")
        told = {name for names in re.findall(r'data-for="([^"]*)"', page) for name in names.split()}
        tricks = {name for name, *_ in brain.Cat.HABITS}
        settings = {name for name, value in app.default_settings().items() if isinstance(value, bool)}
        self.assertEqual((tricks | settings) - told - self.LEFT_OUT, set(),
                         "give a card in docs/index.html this data-for, or add it to LEFT_OUT")
        self.assertEqual(told - tricks - settings - {"hunt", "belly"}, set(), "the page shows something the cat no longer does")

    def test_source_runs_without_tk_or_windows(self):
        """The page has neither, so nothing it is given may import them."""
        for name in generator.SOURCE:
            text = (generator.ROOT / name).read_text("utf-8")
            self.assertIsNone(re.search(r"^\s*(import|from) .*(tkinter|ctypes|desktop|furniture|helpers|answers|\bapp\b)", text, re.M), name)


if __name__ == "__main__":
    unittest.main()
