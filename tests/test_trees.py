import json
import math
import random
import unittest

from deskcat import trees
from deskcat.brain import Ball, Cat, Dangle, World, tree_ledges
from deskcat.props import art
from deskcat.trees import CAT, HALF, HIGH, LINE, LOW, MOST, NARROW, ORIGINAL, SHORT, Flat, Pole, Tree

DT = 1 / 30
LAYERS = Tree((Pole(0, 0, 51), Pole(-20, 56, 91), Pole(-10, 96, 131)), (Flat(-22, 22, 56), Flat(-40, 0, 96), Flat(-20, 40, 136)))
STAIRS = Tree((Pole(-40, 0, 25), Pole(0, 0, 55), Pole(40, 0, 85)), (Flat(-60, -22, 30), Flat(-20, 20, 60), Flat(22, 60, 90)))


def grown(rng, steps=25):
    """A tree as somebody with a mouse and no plan might build it."""
    tree = ORIGINAL
    for _ in range(steps):
        kind = rng.choice(("pole", "flat"))
        parts = getattr(tree, kind + "s")
        i, d = rng.randrange(len(parts)) if parts else 0, lambda: rng.randint(-50, 50)
        do = rng.choice(["add"] * 2 + ["move"] * 3 + ["stretch"] * 2 + ["remove"]) if parts else "add"
        tree = {"add": lambda: getattr(trees, "add_" + kind)(tree) or tree, "remove": lambda: trees.remove(tree, kind, i),
                "move": lambda: getattr(trees, "move_" + kind)(tree, i, d(), d()),
                "stretch": lambda: trees.stretch_pole(tree, i, d()) if kind == "pole" else trees.stretch_flat(tree, i, rng.choice((-1, 1)), d())}[do]()
        yield tree


def sound(rng, count):
    """Trees the user could save."""
    found = []
    while len(found) < count:
        good = [t for t in grown(rng) if t.poles and t.flats and not trees.faults(t)]
        found += good[-1:]
    return [trees.middle(t) for t in found]


class Building(unittest.TestCase):
    def test_whatever_is_done_to_it_it_stays_within_bounds(self):
        rng = random.Random(3)
        for _ in range(150):
            for t in grown(rng):
                self.assertLessEqual(max(len(t.poles), len(t.flats)), MOST)
                for p in t.poles:
                    self.assertTrue(abs(p.x) <= HALF - trees.POST and p.bottom + SHORT <= p.top <= HIGH, t)
                    self.assertTrue(p.bottom == 0 or any(f.top == p.bottom and f.over(p.x) for f in t.flats), t)  # never in the air
                for f in t.flats:
                    self.assertTrue(-HALF <= f.left <= f.right - NARROW and f.right <= HALF and LOW <= f.top <= HIGH, t)

    def test_what_can_be_saved_can_be_read_back(self):
        for t in [ORIGINAL, LAYERS, STAIRS, *sound(random.Random(4), 40)]:
            self.assertEqual(trees.read(json.loads(json.dumps(t))), t)

    def test_nonsense_in_the_settings_is_refused(self):
        for bad in (None, 5, "tree", [], [[]], [[], []], [[[0, 0, 51]], [[-22, 22]]], [[[0, 0, 51.5]], []], [[[0, 0, True]], []],
                    [[[0, 0, 999]], []], [[[0, 0, 51]], [[-22, 22, 80]]], [[[0, 7, 51]], []], {"0": 1}, [[["a", 0, 51]], []],
                    [[[0, 0, 51]] * 9, []], [[[0, 0, 51]], [[-22, 22, 56]], []], [[[0, 0, float("nan")]], []]):
            self.assertIsNone(trees.read(bad), bad)

    def test_faults(self):
        self.assertEqual([trees.faults(t) for t in (ORIGINAL, LAYERS, STAIRS)], [{}] * 3)
        self.assertEqual(set(trees.faults(LAYERS._replace(poles=LAYERS.poles[1:]))), {("flat", 0), ("flat", 1), ("flat", 2), ("pole", 0), ("pole", 1)})
        self.assertEqual(set(trees.faults(Tree((Pole(0, 0, 80),), (Flat(-20, 20, 56), Flat(-20, 20, 66))))), {("flat", 1)})  # no room between
        self.assertEqual(trees.faults(Tree((Pole(0, 0, 100),), (Flat(-20, 20, 40), Flat(-20, 20, 80)))), {})  # one pole through both

    def test_moving_a_platform_stretches_its_poles(self):
        up = trees.move_flat(LAYERS, 0, 0, 10)
        self.assertEqual((up.flats[0].top, up.poles[0], up.poles[1]), (66, Pole(0, 0, 61), Pole(-20, 66, 91)))
        self.assertEqual(up.flats[1:], LAYERS.flats[1:])
        self.assertEqual(trees.move_flat(LAYERS, 0, 0, 500).flats[0].top, 91 - SHORT)
        self.assertEqual(trees.move_flat(LAYERS, 0, 0, -500).flats[0].top, LOW)
        aside = trees.move_flat(LAYERS, 0, 38, 0)  # from under the pole that stood on it
        self.assertEqual(aside.poles[1].bottom, 0)

    def test_parts_snap_together(self):
        apart = Tree((Pole(0, 0, 51), Pole(30, 0, 70)), (Flat(-22, 22, 56),))
        self.assertEqual(trees.move_flat(apart, 0, 30, 17).flats[0].top, 75)
        self.assertEqual(trees.move_pole(apart, 1, -20, 60).poles[1].bottom, 56)  # set down on the platform
        self.assertEqual(trees.stretch_pole(apart, 0, 2).poles[0].top, 51)

    def test_adding_makes_a_sound_tree_until_it_is_full(self):
        for add in (trees.add_flat, trees.add_pole):
            tree, count = ORIGINAL, 0
            while new := add(tree):
                tree, count = new, count + 1
                self.assertEqual(trees.faults(tree), {})
            self.assertGreater(count, 2)
        first = trees.add_flat(ORIGINAL).flats
        self.assertGreaterEqual(first[1].top - first[0].top, CAT)

    def test_removing(self):
        t = trees.remove(LAYERS, "flat", 0)
        self.assertEqual((len(t.flats), t.poles[1]), (2, Pole(-20, 0, 91)))  # it reaches the floor instead


class Living(unittest.TestCase):
    """The cat and its ball on trees of all shapes."""

    def world(self, design, **kw):
        return World(**{"left": 0, "right": 2000, "floor": 1000, "cursor": (900, 50), "tree": 1200, "design": design,
                        "ledges": tree_ledges(1200, 1000, 3, design), **kw})

    def trees(self, seed, count):
        return [LAYERS, STAIRS, *sound(random.Random(seed), count)]

    def test_drawn_as_solid_as_it_is(self):
        for t in self.trees(1, 12):
            w, h, ground, px = art("tree", t)
            self.assertTrue(all(0 <= x < w and 0 <= y < h for x, y in px))
            for x, top in [(f.left + 1, f.top) for f in t.flats] + [(p.x, p.top) for p in t.poles]:
                self.assertIn((w // 2 + x, ground - top), px)

    def test_climbs_to_every_layer_and_gets_down_again(self):
        for n, t in enumerate(self.trees(2, 10)):
            w = self.world(t)
            for ledge in w.ledges:
                cat = Cat(600, 1000, 3, random.Random(n))
                cat.update(DT, w)
                def go():
                    yield from cat._climb_to(ledge, (ledge.left + ledge.right) / 2, 90)
                    yield from cat._sit()
                cat.doing, cat.script = "climb", go()
                for _ in range(900):
                    cat.update(DT, w)
                    if cat.grounded and cat.perch:
                        break
                self.assertEqual(cat.perch, ledge.window, t)
                cat._do("scratch")  # which starts from the floor
                heights = [cat.y]
                for _ in range(3000):
                    cat.update(DT, w)
                    if cat.grounded and cat.y != heights[-1]:
                        heights.append(cat.y)
                    if cat._pose == "scratch":
                        break
                self.assertEqual(cat._pose, "scratch", t)
                self.assertEqual(heights, sorted(heights), t)  # never back up
                self.assertIn(round((cat.x + cat.facing * 51 - 1200) / 3), trees.posts(t))

    def test_climbs_from_layer_to_layer_by_itself(self):
        seen, w = set(), self.world(LAYERS)
        for seed in range(6):
            cat = Cat(1200, 1000, 3, random.Random(seed))
            cat.update(DT, w)
            for _ in range(4):
                cat.climb()
                for _ in range(450):
                    cat.update(DT, w)
                    if cat.grounded and cat.doing != "climb":
                        break
                seen.add(cat.perch)
        self.assertLessEqual({"tree0", "tree1", "tree2"}, seen)

    def test_can_be_dropped_on_any_layer(self):
        for t in self.trees(5, 10):
            w = self.world(t)
            for ledge in w.ledges:
                for low in (-20, 0, 12, 25):  # pixels below it
                    x = (ledge.left + ledge.right) / 2
                    cat = Cat(600, 1000, 3)
                    cat.update(DT, w)
                    cat.grab()
                    cat.x, cat.y = x, ledge.y + low
                    cat.drop()
                    for _ in range(60):
                        cat.update(DT, w)
                    self.assertEqual((cat.perch, cat.y), (ledge.window, ledge.y), (t, low))

    def test_rebuilding_it_under_the_cat(self):
        cat, w = Cat(1200, 1000, 3, random.Random(1)), self.world(LAYERS)
        cat.update(DT, w)
        cat._stand_on(w.ledges[2])
        for _ in range(90):
            cat.update(DT, self.world(ORIGINAL))
        self.assertIn(cat.perch, (None, "tree0"))
        self.assertTrue(cat.grounded)
        two = Tree((Pole(-30, 0, 60), Pole(30, 0, 60)), ())
        cat = Cat(900, 1000, 3, random.Random(1))
        cat.update(DT, self.world(two))
        cat.scratch()
        while cat._pose != "scratch":
            cat.update(DT, self.world(two))
        seen = set()
        for _ in range(60):  # the pole is gone from under its claws
            cat.update(DT, self.world(two._replace(poles=two.poles[1:])))
            seen |= {p.kind for p in cat.particles}
        self.assertIn("cracked", seen)

    def test_the_ball_hangs_where_it_has_room_and_gets_played_with(self):
        self.assertEqual(trees.hook(ORIGINAL)[:3], (15.5, 51, 0))
        self.assertIsNone(trees.hook(Tree((Pole(0, 0, 50),), ())))
        self.assertIsNone(trees.hook(Tree((Pole(0, 0, 25),), (Flat(-20, 20, LOW),))))  # too low
        for n, t in enumerate([ORIGINAL, *self.trees(6, 14)]):
            if not (spot := trees.hook(t)):
                continue
            d, w = Dangle(), self.world(t)
            d.update(DT, 1200, 1000, 3, t)
            cat = Cat(700, 1000, 3, random.Random(n))
            cat.update(DT, w._replace(dangle=d))
            cat._do("dangle")
            moved = False
            for i in range(1500):
                cat.update(DT, w._replace(dangle=d))
                d.update(DT, 1200, 1000, 3, t)
                moved |= not d.still
                x = d.points[-1][0] - 400
                self.assertTrue(spot.low - 1e-6 <= x <= spot.high + 1e-6, t)
                self.assertLessEqual(math.dist(d.points[0][:2], d.points[-1][:2]), LINE * 1.05)
                if cat.doing != "dangle":
                    break
            self.assertTrue(moved, t)

    def test_throws_end_where_the_cat_can_fetch_the_ball(self):
        rng = random.Random(8)
        for n, t in enumerate(self.trees(7, 14)):
            for _ in range(6):
                ball = Ball(rng.uniform(900, 1500), rng.uniform(500, 1000), held=True, tree=t)
                w = self.world(t, ball=ball)
                go = lambda: ball.update(DT, 0, 2000, 1000, 3, w.ledges, (("tree", 1200),))
                go()
                ball.held, ball.vx, ball.vy = False, rng.uniform(-900, 900), rng.uniform(-900, 300)
                for _ in range(700):
                    go()
                    if ball.vx == ball.vy == 0:
                        break
                self.assertTrue(ball.vx == ball.vy == 0 and (ball.y == 1000 or ball.perch), (t, ball))
            cat = Cat(300, 1000, 3, random.Random(n))  # the last one is fetched
            ball.thrown, caught = True, False
            for _ in range(2400):
                go()
                cat.update(DT, w)
                caught |= ball.carried
                if caught and not ball.carried:
                    break
            self.assertTrue(caught, (t, ball))


if __name__ == "__main__":
    unittest.main()
