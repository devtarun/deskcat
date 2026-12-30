import math
import random
import unittest

from deskcat.brain import KNOB, LINE, AWAY, MARGIN, BALL, SHAPES, Ball, Bowl, Cat, Dangle, Ledge, World, tree_ledges
from deskcat.sprites import POSES, render
from deskcat.trees import ORIGINAL, POST, TREE, outlines

HOOK = 15.5  # how far to the right of the pole the ball hangs

DT = 1 / 30
ICONS = ((145, 1020), (183, 1020), (1000, 1020))
FAR = (900, 100)  # a cursor too high up to interest the cat


def world(**kw):
    return World(**{"left": 0, "right": 2000, "floor": 1000, "cursor": FAR, **kw})


def make(seed=0, **kw):
    return Cat(kw.pop("x", 1000), 1000, 3, random.Random(seed))


def shelf(**kw):
    return Ledge(**{"window": 7, "left": 500, "right": 1300, "y": 600, "bottom": 900, "origin": 500, "button": 1200, **kw})


def perched(**kw):
    """A cat sitting on a window."""
    cat = make(**kw)
    w = world(ledges=(shelf(),))
    run(cat, 1, w)
    cat.climb()
    run(cat, 40, w, until=lambda: cat.perch == 7)
    assert cat.perch == 7
    run(cat, 1, w)
    return cat


def run(cat, seconds, w=None, until=None):
    """Tick until time is up or until() holds; returns the frames shown."""
    frames = []
    for _ in range(round(seconds / DT)):
        frames.append(cat.update(DT, w or world()))
        if until and until():
            break
    return frames


class LongRun(unittest.TestCase):
    def test_every_habit_happens_and_every_frame_draws(self):
        seen, frames = set(), set()
        for seed in range(4):
            cat = make(seed)
            ball, dangle = Ball(800, 1000), Dangle()
            dangle.update(DT, 1700, 1000, 3)
            w = world(icons=ICONS, house=1500, tree=1700, ball=ball, dangle=dangle, food=Bowl(33), water=Bowl(1967),
                      ledges=(shelf(), shelf(window=8, left=900, right=1900, y=300), *tree_ledges(1700, 1000, 3)))
            for _ in range(round(600 / DT)):
                ball.update(DT, 0, 2000, 1000, 3)
                dangle.update(DT, 1700, 1000, 3)
                frames.add((cat.update(DT, w), cat.facing < 0))
                self.assertTrue(0 <= ball.x <= 2000 and ball.y <= 1000)
                seen.add(cat.doing)
                self.assertGreaterEqual(cat.x, MARGIN * 3)
                self.assertLessEqual(cat.x, 2000 - MARGIN * 3)
                if cat.grounded:
                    self.assertEqual(cat.y, {None: 1000, 7: 600, 8: 300, "tree0": 1000 - TREE * 3}[cat.perch])
                self.assertLess(len(cat.particles), 12)
        self.assertEqual({h for h, *_ in Cat.HABITS} - seen, set())
        for frame, flip in frames:
            render(frame, flip)

    def test_a_taskbar_narrower_than_the_cat_is_survivable(self):
        run(make(x=10), 120, world(right=40))


class Running(unittest.TestCase):
    def go(self, start, goal, energy=1.0, **kw):
        cat = make(x=start)
        run(cat, DT)
        cat.energy, cat.doing = energy, "trip"
        cat.script = cat._travel(goal, 22, **kw)
        frames, places = [], [cat.x]
        while True:
            try:
                frames.append(next(cat.script))
            except StopIteration:
                return cat, frames, places
            places.append(cat.x)

    def test_from_one_edge_to_the_other(self):
        cat, frames, places = self.go(0, 2000)
        poses = [f.pose for f in frames]
        self.assertEqual((poses[0], poses[-1], poses), ("run", "walk", sorted(poses)))  # and slows down once, at the end
        self.assertLess(len(frames) * DT, 9)
        self.assertAlmostEqual(cat.x, 2000 - MARGIN * 3, delta=3)
        self.assertLess(max(b - a for a, b in zip(places, places[1:])), 12)

    def test_walks_when_near_tired_or_calm(self):
        for trip in (dict(start=900, goal=1500), dict(start=0, goal=2000, energy=.2), dict(start=0, goal=2000, calm=True)):
            self.assertEqual({f.pose for f in self.go(**trip)[1]}, {"walk"}, trip)

    def test_it_is_something_the_cat_does_by_itself(self):
        cat, crossed = make(1), 0
        for _ in range(round(900 / DT)):
            pose = cat.update(DT, world()).pose
            crossed += cat.doing == "wander" and pose == "run"
        self.assertTrue(crossed)


class Reactions(unittest.TestCase):
    def test_click_gets_hearts_then_wears_off(self):
        cat = make()
        run(cat, 1)
        cat.pet()
        run(cat, 1)
        self.assertEqual(cat.doing, "petted")
        self.assertIn("heart", {p.kind for p in cat.particles})
        run(cat, 5)
        self.assertNotEqual(cat.doing, "petted")

    def test_five_quick_clicks_make_her_offer_her_belly(self):
        for gap, count, flat in ((.3, 4, False), (.3, 5, True), (.3, 9, True), (1.5, 9, False)):
            cat = make()
            run(cat, 1)
            for _ in range(count):
                cat.click()
                run(cat, gap)
            self.assertEqual(cat.doing == "belly", flat, (gap, count))
            if flat:
                self.assertEqual({f.pose for f in run(cat, 2)}, {"belly"})
                run(cat, 8)
                self.assertNotEqual(cat.doing, "belly")

    def test_rubbing_her_belly_keeps_her_there(self):
        cat = make()
        run(cat, 1)
        for _ in range(5):
            cat.click()
        run(cat, 4)
        for _ in range(240):  # gently: too slow to count as petting otherwise
            run(cat, .05)
            cat.rub(1.7)
        self.assertEqual(cat.doing, "belly")
        self.assertIn("heart", {p.kind for p in cat.particles})
        run(cat, 12)
        self.assertNotEqual(cat.doing, "belly")

    def test_rubbing_pets_but_a_cursor_passing_by_does_not(self):
        cat = make()
        run(cat, 1)
        cat.rub(30)
        self.assertNotEqual(cat.doing, "petted")
        run(cat, 3)
        for _ in range(8):
            cat.rub(8)
        self.assertEqual(cat.doing, "petted")

    def test_petting_a_sleeping_cat_does_not_wake_it(self):
        cat = make()
        run(cat, 1)
        cat.nap()
        run(cat, 8)
        cat.pet()
        self.assertEqual(cat.doing, "nap")
        self.assertIn("heart", {p.kind for p in cat.particles})

    def test_sleeps_while_you_are_away_and_wakes_when_you_return(self):
        cat = make()
        run(cat, 60, world(idle=AWAY + 1), until=lambda: cat.doing == "nap")
        self.assertEqual(cat.doing, "nap")
        run(cat, 300, world(idle=AWAY + 1))
        self.assertEqual(cat.doing, "nap")
        run(cat, 5, until=lambda: cat.doing != "nap")
        self.assertNotEqual(cat.doing, "nap")

    def test_held_follows_the_cursor_then_falls_to_the_floor(self):
        for vx, vy in ((0, 0), (99999, -99999), (-3000, 500)):
            cat = make()
            run(cat, 1)
            cat.grab()
            run(cat, 1, world(cursor=(700, 300)))
            self.assertEqual((cat.doing, cat.x), ("held", 700))
            self.assertLess(cat.y, 500)
            cat.drop(vx, vy)
            run(cat, 10, until=lambda: cat.grounded)
            self.assertTrue(cat.grounded)
            self.assertEqual(cat.y, 1000)
            self.assertTrue(MARGIN * 3 <= cat.x <= 2000 - MARGIN * 3)

    def test_dropped_below_the_taskbar_edge_comes_back_up(self):
        cat = make()
        cat.grab()
        run(cat, .5, world(cursor=(700, 1030)))
        cat.drop()
        run(cat, .2)
        self.assertEqual(cat.y, 1000)

    def test_comes_when_called(self):
        cat = make(x=300)
        run(cat, 1)
        cat.call()
        run(cat, 15, world(cursor=(1500, 100)), until=lambda: abs(cat.x - 1500) < 5)
        self.assertLess(abs(cat.x - 1500), 5)

    def test_hunts_a_cursor_wriggling_over_the_taskbar(self):
        hunts = 0
        for seed in range(12):
            cat = make(seed)
            run(cat, 9)
            for i in range(round(25 / DT)):
                cat.update(DT, world(cursor=(cat.x + 250 + i % 2 * 40, 950)))
                if cat.doing == "hunt":
                    hunts += 1
                    break
        self.assertGreater(hunts, 4)

    def test_rides_an_auto_hiding_taskbar(self):
        cat = make()
        run(cat, 1)
        run(cat, 1, world(floor=1040))
        self.assertAlmostEqual(cat.y, 1040, delta=.5)


class Windows(unittest.TestCase):
    def test_climbs_up_and_hops_down(self):
        for seed in range(8):
            cat = perched(seed=seed)
            self.assertEqual((cat.y, cat.grounded), (600, True))
            cat.call()
            run(cat, 40, world(ledges=(shelf(),)), until=lambda: cat.grounded and cat.perch is None)
            self.assertEqual(cat.y, 1000)

    def test_rides_a_dragged_window(self):
        cat = perched()
        x = cat.x
        for i in range(1, 31):
            run(cat, DT, world(ledges=(shelf(left=500 + i * 10, right=1300 + i * 10, origin=500 + i * 10, y=600 - i),)))
        self.assertAlmostEqual(cat.x, x + 300)
        self.assertEqual((cat.y, cat.doing), (570, "cling"))

    def test_falls_when_the_window_goes_or_is_whipped_away(self):
        for after in ((), (shelf(left=1200, right=2000, origin=1200),), (shelf(right=520),)):
            cat = perched()
            run(cat, DT, world(ledges=after))
            self.assertEqual((cat.doing, cat.perch), ("fall", None))
            run(cat, 5)
            self.assertEqual(cat.y, 1000)

    def test_window_closing_mid_climb_drops_the_cat(self):
        cat = make()
        w = world(ledges=(shelf(),))
        run(cat, 1, w)
        cat.climb()
        run(cat, 40, w, until=lambda: cat.y < 800)
        run(cat, 5)
        self.assertEqual((cat.y, cat.grounded, cat.perch), (1000, True, None))

    def test_can_be_dropped_onto_a_window(self):
        cat = make()
        w = world(ledges=(shelf(),), cursor=(700, 200))
        cat.grab()
        run(cat, .5, w)
        cat.drop()
        run(cat, 5, w, until=lambda: cat.grounded)
        self.assertEqual((cat.y, cat.perch), (600, 7))


class Focus(unittest.TestCase):
    def test_ignores_the_ball(self):
        cat, ball = make(), Ball(1200, 950)
        w = world(house=1500, focus=True, ball=ball)
        run(cat, 60, w)
        for held, thrown in ((True, False), (False, True)):
            ball.held, ball.thrown = held, thrown
            for frame in run(cat, 5, w):
                self.assertEqual((cat.doing, frame.pose), ("focus", "den"))
        ball.held = False
        cat.update(DT, world(house=1500, ball=ball))
        self.assertNotEqual(cat.doing, "fetch")  # it was thrown long ago

    def test_stops_playing_when_it_begins(self):
        for game in ("excited", "fetch", "ball"):
            cat, ball = make(), Ball(1200, 950)
            run(cat, 1, world(house=1500, ball=ball))
            ball.held, ball.thrown = game == "excited", game == "fetch"
            if game == "ball":
                cat.fetch()
            run(cat, .2, world(house=1500, ball=ball))
            self.assertEqual(cat.doing, game)
            cat.update(DT, world(house=1500, ball=ball, focus=True))
            self.assertEqual(cat.doing, "focus", game)
            self.assertFalse(ball.carried)

    def test_stays_in_the_house_until_it_is_over(self):
        w = world(house=1500, tree=1700, focus=True, icons=ICONS, hot=object(), low=object(), water=Bowl(1967, 0, yours=True),
                  food=Bowl(33), ledges=(shelf(),))
        for cat in (make(), perched()):
            run(cat, 60, w)
            for frame in run(cat, 900, w):
                self.assertEqual((cat.doing, frame.pose), ("focus", "den"))
            self.assertIsNone(cat.thought)
        cat.pet()
        run(cat, 1, w)
        self.assertEqual(cat.doing, "focus")
        cat.call()
        run(cat, 60, w)
        self.assertEqual(cat.doing, "focus")
        run(cat, 10, world(house=1500), until=lambda: cat.doing != "focus")
        self.assertNotEqual(cat.doing, "focus")

    def test_listens_while_you_type(self):
        cat = make()
        run(cat, 3)
        run(cat, 10, world(asking=True))
        x = cat.x
        run(cat, 20, world(asking=True))
        self.assertEqual((cat.doing, cat.x), ("listen", x))
        run(cat, 1)
        self.assertNotEqual(cat.doing, "listen")


class Tree(unittest.TestCase):
    def swing(self, dangle, seconds, tree=1000, watch=lambda: None):
        for _ in range(round(seconds / DT)):
            dangle.update(DT, tree, 1000, 3)
            for p in dangle.points:
                self.assertTrue(abs(p[0]) < 1e4 and abs(p[1]) < 1e4)
            hook, ball = dangle.points[0], dangle.points[-1]
            self.assertLess(math.dist(hook[:2], ball[:2]), LINE * 1.05)
            self.assertGreaterEqual(ball[0], hook[0] - HOOK + POST + KNOB - 1e-6)
            watch()

    def test_the_ball_swings_and_comes_to_rest(self):
        d, xs = Dangle(), []
        self.swing(d, 1)
        self.assertTrue(d.still)
        rest = d.x
        d.hit(90, -20)
        self.swing(d, 3, watch=lambda: xs.append(d.x - rest))
        self.assertGreater(max(xs), 15)
        self.assertLess(min(xs), -10)
        self.swing(d, 25)
        self.assertTrue(d.still)
        self.assertAlmostEqual(d.x, rest, delta=2)

    def meet(self, ball, seconds, move=lambda i: None, tree=1000):
        """Both balls for a while. They may touch, but never overlap. Returns the hanging one and how far it swung."""
        d = Dangle()
        d.update(DT, tree, 1000, 3)
        rest, far = d.x, 0
        for i in range(round(seconds / DT)):
            move(i)
            ball.update(DT, 0, 2000, 1000, 3)
            d.update(DT, tree, 1000, 3)
            d.meet(ball, DT)
            far = max(far, abs(d.x - rest))
            self.assertGreater(math.dist((d.x, d.y), (ball.x, ball.y - BALL * 3)), (BALL + KNOB) * 3 - .01, i)
            self.assertLess(math.dist(d.points[0][:2], d.points[-1][:2]), LINE * 1.05)
        return d, far

    def test_a_thrown_ball_knocks_the_hanging_one_and_bounces_off(self):
        for speed in (60, 150, 300):  # at 300 it moves further in a tick than it is wide
            for start in range(8):  # wherever between two ticks they touch
                ball = Ball(1080 + start * speed * 3 * DT / 8, 1000 - 28 * 3, vx=-speed * 3, vy=-20 * 3)
                d, far = self.meet(ball, .5)
                self.assertGreater(far, 9, (speed, start))
                self.assertGreater(ball.vx, -speed * 3 * .6, (speed, start))

    def test_a_ball_in_the_hand_pushes_it_aside(self):
        ball = Ball(1200, 1000 - 28 * 3, held=True)

        def move(i):
            ball.x = max(1040, ball.x - 6)
        d, far = self.meet(ball, 3, move)
        self.assertGreater(far, 9)

        def shake(i):  # as wildly as it gets, against the pole, the platform and the rope
            ball.x, ball.y = 1046 + 90 * math.sin(i * 1.3), 900 + 90 * math.sin(i * .7)
        self.meet(ball, 20, shake)

    def test_swinging_it_into_a_ball_lying_there_sends_that_off(self):
        d = Dangle()
        d.update(DT, 1000, 1000, 3)
        ball = Ball(d.x + 30, d.y + BALL * 3)
        d.hit(150, 0)
        for _ in range(3):
            d.update(DT, 1000, 1000, 3)
            d.meet(ball, DT)
        self.assertGreater(ball.vx, 60)

    def test_they_leave_each_other_alone_otherwise(self):
        d, far = self.meet(Ball(1200, 1000, vx=-400), 3)  # rolling along the floor, underneath
        self.assertTrue(far == 0 and d.still)
        ball = Ball(1500, 900, held=True)
        d, far = self.meet(ball, 1, lambda i: setattr(ball, "x", 1500 if i % 2 else 600))  # put elsewhere, not moved through
        self.assertEqual(far, 0)

    def test_hard_hits_moves_and_long_ticks_stay_in_one_piece(self):
        d = Dangle()
        for vx, vy in ((900, 0), (-900, -900), (0, -2000), (260, -260)):
            self.swing(d, .5)
            d.hit(vx, vy)
            self.swing(d, 2)
        d.update(.1, 1000, 1000, 3)
        self.swing(d, 1, tree=1060)  # dragged along
        self.assertFalse(d.still)
        d.held = (5000, -5000)
        self.swing(d, 1, tree=1060)

    def play(self, cat, seconds, d, **kw):
        out = []
        for _ in range(round(seconds / DT)):
            d.update(DT, 1000, 1000, 3)
            out.append((cat.update(DT, world(tree=1000, dangle=d, ledges=tree_ledges(1000, 1000, 3), **kw)), cat.doing, cat.x))
        return out

    def test_bats_the_hanging_ball(self):
        hits = 0
        for seed in range(12):
            cat, d = make(seed, x=600 + seed * 60), Dangle()
            self.play(cat, 1, d)
            cat._do("dangle")
            for _ in range(20):
                self.play(cat, 1, d)
                hits += not d.still
        self.assertGreater(hits, 100)

    def test_plays_with_it_from_the_platform(self):
        cat, d = make(x=1000), Dangle()
        self.play(cat, .5, d)
        cat._stand_on(tree_ledges(1000, 1000, 3)[0])
        cat._do("dangle")
        poses = {f.pose for f, doing, _ in self.play(cat, 6, d) if doing == "dangle"}
        self.assertIn("fish", poses)
        self.assertEqual(cat.perch, "tree0")
        self.assertFalse(d.still)

    def test_gets_down_to_scratch_when_asked(self):
        cat, d = make(x=1000), Dangle()
        self.play(cat, .5, d)
        cat._stand_on(tree_ledges(1000, 1000, 3)[0])
        cat.scratch()
        self.assertIn("scratch", {f.pose for f, _, _ in self.play(cat, 20, d)})
        self.assertIsNone(cat.perch)
        cat.scratch()  # and with no tree, nothing breaks
        run(cat, 1)

    def test_moving_the_tree_while_she_scratches_breaks_her_heart(self):
        cat, d = make(x=800), Dangle()
        w = lambda x: world(tree=x, dangle=d, ledges=tree_ledges(x, 1000, 3))
        d.update(DT, 1000, 1000, 3)
        run(cat, .5, w(1000))
        cat.scratch()
        run(cat, 20, w(1000), until=lambda: cat._pose == "scratch")
        run(cat, 1, w(1000))
        self.assertEqual(cat._pose, "scratch")
        run(cat, .2, w(1003))  # a nudge is forgiven
        self.assertEqual(cat._pose, "scratch")
        at, seen, poses = cat.x, set(), set()
        for x in range(1010, 1100, 3):
            poses |= {f.pose for f in run(cat, .1, w(x))}
            seen |= {p.kind for p in cat.particles}
        self.assertLessEqual({"cracked", "heartleft", "heartright"}, seen)
        self.assertEqual((cat.x, "scratch" in poses), (at, False))  # left standing there

    def test_follows_a_tree_moved_before_she_gets_there(self):
        cat, d = make(x=400), Dangle()
        run(cat, .5, world(tree=1000))
        cat.scratch()
        run(cat, 1, world(tree=1000))
        run(cat, 25, world(tree=1200), until=lambda: cat._pose == "scratch")
        self.assertEqual((cat._pose, round(cat.x)), ("scratch", 1200 - 51))

    def test_scratches_with_her_paws_on_the_pole(self):
        for x in (300, 1700):
            cat, d = make(x=x), Dangle()
            self.play(cat, .5, d)
            cat._do("scratch")
            at = {(round(px - 1000), cat.facing) for f, _, px in self.play(cat, 14, d) if f.pose == "scratch"}
            self.assertEqual(at, {(-51, 1)} if x < 1000 else {(51, -1)})


class BallOnEdge(unittest.TestCase):
    EDGE = shelf(window=-7, y=800, button=None)

    def play(self, cat, ball, seconds, ledges, until=lambda: False, **kw):
        for _ in range(round(seconds / DT)):
            ball.update(DT, 0, 2000, 1000, 3, ledges)
            cat.update(DT, world(ball=ball, ledges=ledges, **kw))
            if until():
                break

    def settle(self, *ledges, x=900):
        ball = Ball(x, 650)
        for _ in range(round(8 / DT)):
            ball.update(DT, 0, 2000, 1000, 3, ledges)
        return ball

    def test_lands_on_bottom_edges_only(self):
        ball = self.settle(shelf(y=700), self.EDGE)
        self.assertEqual((ball.y, ball.vy, ball.perch), (800, 0, -7))
        self.assertEqual(self.settle(shelf(y=700)).y, 1000)
        self.assertEqual(self.settle(self.EDGE, x=1500).y, 1000)

    def test_rides_the_window_and_falls_when_it_goes(self):
        ball = self.settle(self.EDGE)
        moved = self.EDGE._replace(left=560, right=1360, origin=560, y=740)
        ball.update(DT, 0, 2000, 1000, 3, (moved,))
        self.assertEqual((ball.x, ball.y), (960, 740))
        for _ in range(round(8 / DT)):
            ball.update(DT, 0, 2000, 1000, 3)
        self.assertEqual((ball.y, ball.perch), (1000, None))

    def test_rolls_off_the_end(self):
        ball = self.settle(self.EDGE, x=1250)
        ball.vx = 300
        for _ in range(round(8 / DT)):
            ball.update(DT, 0, 2000, 1000, 3, (self.EDGE,))
        self.assertEqual((ball.y, ball.perch), (1000, None))

    def test_climbs_up_to_fetch_it_and_brings_it_down(self):
        for seed, (x, vx) in enumerate([(900, 200), (520, 0), (1290, 0), (700, -300), (1200, 400)]):
            cat, ball = make(seed, x=1700), Ball(x, 650, vx, 0, thrown=True)
            self.play(cat, ball, 60, (self.EDGE,), lambda: ball.carried, cursor=(1600, 700))
            self.assertTrue(ball.carried, seed)
            self.play(cat, ball, 60, (self.EDGE,), lambda: not ball.carried, cursor=(1600, 700))
            self.assertEqual((cat.doing, cat.perch), ("fetch", None), seed)
            self.assertLess(abs(ball.x - 1600), 60)

    def test_goes_up_to_play_with_it(self):
        cat, ball = make(x=600), self.settle(self.EDGE)
        cat._do("ball")
        self.play(cat, ball, 20, (self.EDGE,), lambda: cat.perch == -7)
        self.assertEqual(cat.perch, -7)
        x = ball.x
        self.play(cat, ball, 10, (self.EDGE,), lambda: ball.x != x)
        self.assertNotEqual(ball.x, x)


class Solid(unittest.TestCase):
    """The ball and the furniture."""
    PLACES = (("house", 1300), ("tree", 1600), ("food", 33), ("water", 1967))

    def go(self, ball, seconds, places=PLACES, each=lambda i: None):
        """Returns everywhere the ball has been."""
        path = []
        for i in range(round(seconds / DT)):
            now = places(i) if callable(places) else places
            ledges = tuple(l for kind, x in now if kind == "tree" for l in tree_ledges(x, 1000, 3))
            ball.update(DT, 0, 2000, 1000, 3, ledges, now)
            path.append((ball.x, ball.y))
            each(i)
        return path

    def test_rolling_into_things(self):
        for kind, x, near in (("house", 1300, 60), ("tree", 1600, 15), ("food", 1000, 24), ("water", 1000, 24)):
            for side in (-1, 1):
                for speed in (60, 300):
                    ball = Ball(x + side * 160, 1000, vx=-side * speed * 3)
                    path = self.go(ball, 3, ((kind, x),))
                    closest = min(abs(px - x) for px, _ in path)
                    self.assertGreaterEqual(closest, near + BALL * 3 - 3, (kind, side, speed))
                    self.assertLess(closest, near + BALL * 3 + 45, (kind, side, speed))
                    self.assertGreater((ball.x - x) * side, 0, (kind, side, speed))

    def test_rolls_down_the_roof(self):
        for dx in (-40, -1, 0, 1, 40):
            ball = Ball(1300 + dx, 700)
            self.go(ball, 8)
            self.assertEqual(ball.y, 1000)
            self.assertGreater(abs(ball.x - 1300), 60)

    def test_comes_to_rest_on_top_of_the_tree_and_the_cat_fetches_it(self):
        ball = Ball(1620, 700)
        self.go(ball, 5)
        self.assertEqual((ball.perch, ball.y), ("tree0", 1000 - TREE * 3))
        for x in range(1600, 1700, 4):  # it comes along when the tree is moved
            self.go(ball, DT, (("tree", x),))
        self.assertEqual((ball.perch, ball.x), ("tree0", 1716))
        self.go(ball, DT)
        cat, ledges = make(), tree_ledges(1600, 1000, 3)
        ball.x, ball.y, ball.perch, ball.origin, ball.thrown = 1620, 1000 - TREE * 3, "tree0", 1600, True
        for _ in range(round(60 / DT)):
            ball.update(DT, 0, 2000, 1000, 3, ledges, self.PLACES)
            cat.update(DT, world(ball=ball, tree=1600, ledges=ledges, cursor=(700, 100)))
            if cat.doing != "fetch" and ball.perch is None:
                break
        self.assertLess(abs(ball.x - 700), 150)

    def test_rolls_off_the_edge_of_the_platform(self):
        for x in range(1660, 1684, 2):
            ball = Ball(x, 700)
            self.go(ball, 8)
            self.assertTrue(ball.y == 1000 or ball.perch == "tree0" and ball.x <= 1666, (x, ball))

    def test_hits_the_platform_from_below(self):
        ball = Ball(1650, 960, vy=-900)
        path = self.go(ball, .5)
        self.assertGreaterEqual(min(y for _, y in path), 1000 - 51 * 3 + 2 * BALL * 3 - 3)

    def test_never_rests_in_a_bowl(self):
        for kind, x in self.PLACES[2:]:
            for dx in range(-20, 21, 5):
                ball = Ball(max(12, min(1988, x + dx)), 800)
                self.go(ball, 6)
                self.assertEqual((ball.y, ball.vx), (1000, 0), (kind, dx))

    def test_moving_furniture_pushes_it(self):
        for kind, near in (("house", 60), ("tree", 15)):
            for step in (2, 9, 30):
                ball = Ball(1000, 1000)
                self.go(ball, 4, lambda i: ((kind, 850 + min(i, 200 // step) * step),))
                self.assertGreater(ball.x, 850 + 200 // step * step + near, (kind, step))

    def test_is_never_trapped(self):
        ball = Ball(40, 1000)  # shoved into the end of the taskbar
        self.go(ball, 4, lambda i: (("house", max(60, 300 - i * 8)),))
        self.assertEqual((ball.y, 12 <= ball.x), (1000, True))
        for gap in range(120, 160, 4):  # dropped between a house and a tree that are close together
            ball = Ball(1300 + gap / 2 + 15, 700)
            self.go(ball, 12, (("house", 1300), ("tree", 1300 + gap)))
            self.assertTrue(ball.y == 1000 or ball.perch == "tree0", (gap, ball))
            self.assertEqual((ball.vx, ball.vy), (0, 0))

    def test_let_go_in_front_of_the_house_it_just_falls(self):
        ball = Ball(1310, 940, held=True)
        self.go(ball, .2)
        ball.held = False
        path = self.go(ball, 2)
        self.assertEqual({x for x, _ in path}, {1310})
        self.assertEqual(ball.y, 1000)
        ball.vx = 500  # but once it has left, it can't roll back in
        self.go(ball, 1)
        self.assertEqual(ball.through, set())
        ball.x, ball.vx = 1400, -600
        self.go(ball, 2)
        self.assertGreater(ball.x, 1360)

    def test_any_throw_ends_where_the_cat_can_get_it(self):
        rng = random.Random(5)
        for i in range(150):
            ball = Ball(rng.uniform(12, 1988), rng.uniform(500, 1000), held=True)
            self.go(ball, DT)
            ball.held, ball.vx, ball.vy = False, rng.uniform(-900, 900), rng.uniform(-900, 300)
            for _ in range(20):
                self.go(ball, 1)
                self.assertTrue(12 <= ball.x <= 1988 and ball.y <= 1000)
                if ball.vx == ball.vy == 0:
                    break
            self.assertTrue(ball.vx == 0 and (ball.y == 1000 or ball.perch == "tree0"), (i, ball))

    def test_the_outlines_match_the_drawings(self):
        from deskcat.props import art
        for kind, shapes in {**SHAPES, "tree": outlines(ORIGINAL)}.items():
            w, h, ground, px = art(kind, 3 if kind in ("food", "water") else 0)
            for x in range(w):
                for y in range(ground):
                    at = x + .5 - w / 2, ground - y - .5
                    inside = any(self.depth(s, *at) > .8 for s in shapes)
                    outside = all(self.depth(s, *at) < -1.8 for s in shapes)
                    if inside and kind in ("house", "tree"):  # a bowl's back is a bit higher than it looks
                        self.assertIn((x, y), px, kind)
                    if outside and (x, y) in px and kind != "food":
                        self.fail(f"{kind} is drawn at {at}, where the ball passes through")

    @staticmethod
    def depth(shape, x, y):
        """How far inside a point is."""
        return min(((x - ax) * (by - ay) - (y - ay) * (bx - ax)) / math.dist((ax, ay), (bx, by))
                   for (ax, ay), (bx, by) in zip(shape, shape[1:] + shape[:1]))


class BottomEdge(unittest.TestCase):
    BOTH = (shelf(), shelf(window=-7, y=900, button=None))

    def test_dropped_inside_a_window_lands_on_its_bottom_edge(self):
        cat, w = make(), world(ledges=self.BOTH, cursor=(700, 680))
        cat.grab()
        run(cat, .5, w)
        cat.drop()
        run(cat, 5, w, until=lambda: cat.grounded)
        self.assertEqual((cat.y, cat.perch), (900, -7))

    def test_hops_straight_off_a_bottom_edge(self):
        cat, w = make(), world(ledges=self.BOTH, cursor=(700, 680))
        cat.grab()
        run(cat, .5, w)
        cat.drop()
        run(cat, 5, w, until=lambda: cat.grounded)
        x = cat.x
        cat._do("hop_down")
        run(cat, 5, w, until=lambda: cat.perch is None and cat.grounded)
        self.assertEqual(cat.y, 1000)
        self.assertLess(abs(cat.x - x), 200)

    def test_comes_all_the_way_down_when_called(self):
        cat, w = make(), world(ledges=self.BOTH, cursor=(700, 380))
        cat.grab()
        run(cat, .5, w)
        cat.drop()
        run(cat, 5, w, until=lambda: cat.grounded)
        self.assertEqual(cat.perch, 7)
        cat.call()
        run(cat, 60, w, until=lambda: cat.doing != "come")
        self.assertEqual((cat.y, cat.perch), (1000, None))


class Prank(unittest.TestCase):
    def start(self, **kw):
        cat = perched()
        cat._do("prank")
        w = world(ledges=(shelf(**kw),))
        run(cat, 60, w, until=lambda: cat.wants or cat.doing != "prank")
        return cat, w

    def test_reaches_the_button_asks_and_falls_with_the_window(self):
        cat, w = self.start()
        self.assertEqual((cat.wants, cat.facing), (7, 1))
        self.assertAlmostEqual(cat.x + 17 * 3, 1200, delta=4)
        cat.wants = None
        run(cat, .3, w)
        run(cat, .1)
        self.assertEqual(cat.doing, "fall")
        self.assertGreater(cat._prank_after, cat.clock + 170)

    def test_gives_up_if_refused_or_interrupted(self):
        cat, w = self.start()
        run(cat, 11, w)
        self.assertIsNone(cat.wants)
        cat, w = self.start()
        cat.grab()
        self.assertIsNone(cat.wants)

    def test_leaves_windows_without_a_reachable_button_alone(self):
        for button in (None, 520, 1400):
            cat, _ = self.start(button=button)
            self.assertIsNone(cat.wants)


class Icons(unittest.TestCase):
    def start(self, seed=0):
        cat, w = make(seed, x=600), world(icons=ICONS)
        run(cat, 1, w)
        cat.play()
        run(cat, DT, w)
        return cat, w

    def test_picks_one_up_and_puts_it_back_exactly(self):
        for seed in range(6):
            cat, w = self.start(seed)
            toy, highest = cat.toy, 9999
            while cat.toy:
                last = toy.x, toy.y
                run(cat, DT, w)
                highest = min(highest, toy.y)
                self.assertLess(cat.clock, 90)
            self.assertLess(highest, 1000 - 25 * 3)
            self.assertEqual(last, toy.home)
            self.assertIn(toy.home, ICONS)

    def test_any_interruption_lets_go(self):
        for poke in (lambda c: c.grab(), lambda c: c.pet(), lambda c: c.nap(), lambda c: c.refuse_toy()):
            cat, w = self.start()
            run(cat, 60, w, until=lambda: cat.toy.y < 950)
            poke(cat)
            self.assertIsNone(cat.toy)

    def test_lets_go_if_the_taskbar_rearranges(self):
        cat, w = self.start()
        run(cat, 60, w, until=lambda: cat.toy.y < 950)
        run(cat, DT, world(icons=((150, 1020),)))
        self.assertIsNone(cat.toy)


class Furniture(unittest.TestCase):
    def test_naps_in_the_house_and_stays_in_if_it_is_moved(self):
        cat = make()
        run(cat, 1)
        cat.nap()
        frames = run(cat, 40, world(house=1300), until=lambda: cat._pose == "den")
        self.assertEqual(frames[-1].pose, "den")
        frame = run(cat, 3, world(house=1450))[-1]
        self.assertEqual((cat.x, frame.pose, frame.eyes), (1450, "den", "closed"))
        self.assertEqual(run(cat, .1)[-1].pose, "sleep")  # house taken away

    def test_climbs_the_tree_and_rides_it(self):
        for seed in range(6):
            cat = make(seed)
            w = world(tree=1300, ledges=tree_ledges(1300, 1000, 3))
            run(cat, 1, w)
            cat.climb()
            run(cat, 40, w, until=lambda: cat.perch)
            self.assertEqual((cat.perch, cat.y), ("tree0", 1000 - TREE * 3))
            x = cat.x
            run(cat, DT, world(tree=1310, ledges=tree_ledges(1310, 1000, 3)))
            self.assertEqual(cat.x, x + 10)

    def test_bats_the_ball_about(self):
        for seed in range(6):
            cat, ball = make(seed), Ball(1400, 1000)
            w = world(ball=ball)
            run(cat, 1, w)
            cat.fetch()
            travelled = 0
            while cat.doing == "ball":
                before = ball.x
                ball.update(DT, 0, 2000, 1000, 3)
                cat.update(DT, w)
                travelled += abs(ball.x - before)
                self.assertLess(cat.clock, 90)
            self.assertGreater(travelled, 300)

    def test_eats_from_the_bowl_until_it_is_empty_then_begs(self):
        for name, x, call in (("food", 33, "eat"), ("water", 1967, "drink")):
            cat, bowl = make(), Bowl(x)
            w = world(**{name: bowl})
            run(cat, 1, w)
            for _ in range(5):
                before = bowl.level
                cat._do(call)
                frames = run(cat, 60, w, until=lambda: cat.doing != call)
                self.assertEqual(any(f.pose == "eat" for f in frames), before > .5)
            self.assertLess(bowl.level, .5)
            cat._do(call)
            run(cat, 30, w, until=lambda: cat.particles)
            bowl.level = 3
            self.assertTrue(any(f.pose == "eat" for f in run(cat, 5, w)))

    def play(self, cat, ball, seconds, until=lambda: False, **kw):
        frames = []
        for _ in range(round(seconds / DT)):
            ball.update(DT, 0, 2000, 1000, 3)
            frames.append(cat.update(DT, world(ball=ball, **kw)))
            self.assertTrue(cat.y <= 1000 and 0 <= cat.x <= 2000)
            if until():
                break
        return frames

    def test_picking_up_the_ball_excites_even_a_sleeping_cat(self):
        cat, ball = make(x=400), Ball(1400, 1000)
        self.play(cat, ball, 1)
        cat.nap()
        self.play(cat, ball, 8)
        ball.held, ball.y = True, 700
        frames = self.play(cat, ball, 12)
        self.assertEqual(cat.doing, "excited")
        self.assertLess(abs(cat.x - 1400), 30 * 3)
        self.assertIn("beg", {f.pose for f in frames})

    def test_fetches_a_thrown_ball_back_to_the_cursor(self):
        for seed in range(10):
            for vx, vy in ((1200, -900), (-1200, -200), (0, -1200), (400, 0)):
                cat, ball = make(seed), Ball(1000, 700, held=True)
                self.play(cat, ball, 2 + seed / 7)  # so that some throws catch the cat in the air
                ball.held, ball.thrown, ball.vx, ball.vy = False, True, vx, vy
                self.play(cat, ball, 25, lambda: ball.carried, cursor=(1000, 700))
                self.assertTrue(ball.carried, (seed, vx))
                self.play(cat, ball, 25, lambda: not ball.carried, cursor=(1000, 700))
                self.assertEqual(cat.doing, "fetch")
                self.assertLess(abs(ball.x - 1000), 20 * 3)

    def test_drops_the_ball_if_interrupted(self):
        for poke in (lambda c, b: c.grab(), lambda c, b: c.pet()):
            cat, ball = make(), Ball(1500, 1000, thrown=True)
            self.play(cat, ball, 20, lambda: ball.carried)
            poke(cat, ball)
            self.assertFalse(ball.carried)

    def test_plays_with_a_ball_that_is_only_put_down(self):
        cat, ball = make(), Ball(1000, 900, held=True)
        self.play(cat, ball, 2)
        ball.held = False
        self.play(cat, ball, 2)
        self.assertEqual(cat.doing, "ball")

    def test_ball_bounces_and_comes_to_rest(self):
        ball = Ball(100, 300, 900, 0)
        for _ in range(round(20 / DT)):
            ball.update(DT, 0, 2000, 1000, 3)
        self.assertEqual((ball.y, ball.vx, ball.vy), (1000, 0, 0))


class Changes(unittest.TestCase):
    """Things can be moved, closed or switched off at any moment, whatever the cat is in the middle of."""

    def around(self, **kw):
        ball, dangle = Ball(1200, 1000), Dangle()
        dangle.update(DT, 1700, 1000, 3)
        return world(**{"icons": ICONS, "house": 1500, "tree": 1700, "ball": ball, "dangle": dangle, "food": Bowl(33), "water": Bowl(1967),
                        "ledges": (shelf(), *tree_ledges(1700, 1000, 3)), **kw})

    def test_everything_vanishing_never_leaves_her_stuck(self):
        for name in [h for h, *_ in Cat.HABITS] + ["excited", "fetch", "stow", "hungry", "come", "hunt", "agree"]:
            for start, moments in ((make, (.1, 1, 2.5, 5, 9, 14)), (perched, (.1, 2, 6))):
                for seed, moment in enumerate(moments):
                    cat, w = start(seed=seed), self.around()
                    if name == "excited":
                        w.ball.held = True
                    cat.update(DT, w)
                    cat._do(name)
                    run(cat, moment, w)
                    frames = run(cat, 12, world())
                    self.assertTrue(cat.grounded and cat.perch is None and cat.y == 1000, (name, moment))
                    self.assertEqual((cat.toy, cat.wants), (None, None), (name, moment))
                    render(frames[-1])

    def test_a_ball_taken_away_is_waited_for(self):
        cat, w = make(), self.around()
        cat.update(DT, w)
        cat.fetch()
        run(cat, .5, w)
        w.ball.carried = True  # any reason the cat can't reach it
        x = cat.x
        run(cat, 2, w)
        self.assertEqual((cat.doing, cat.x), ("ball", x))

    def test_nothing_to_do_it_with(self):
        for do in ("climb", "play"):
            cat = make()
            run(cat, .1)
            getattr(cat, do)()
            x, frames = cat.x, run(cat, 1)
            self.assertTrue(cat.x == x and {f.pose for f in frames} == {"sit"}, do)

    def test_watches_a_cursor_that_flies_away_from_the_hunt(self):
        cat = make()
        run(cat, .1)
        cat._do("hunt")
        run(cat, .6, world(cursor=(1600, 990)))
        self.assertGreater(cat.x, 1000)
        x, frames = cat.x, run(cat, 1, world(cursor=(1600, 100)))
        self.assertTrue(cat.x == x and {f.pose for f in frames} == {"sit"})

    def test_pounces_on_the_cursor(self):
        cat = make()
        run(cat, .1)
        cat._do("hunt")
        frames = run(cat, 6, world(cursor=(1300, 990)), until=lambda: cat.doing != "hunt")
        self.assertIn("pounce", {f.pose for f in frames})
        self.assertLess(abs(cat.x - 1300), 60)

    def test_eats_when_told_or_served(self):
        for ask in (Cat.dine, Cat.served):
            for bowl, doing in (("food", "eat"), ("water", "drink")):
                cat = make()
                run(cat, .1, self.around())
                ask(cat, bowl)
                self.assertEqual(cat.doing, doing)
        cat.nap()
        cat.served("food")
        self.assertEqual(cat.doing, "nap")  # filling a bowl doesn't wake a cat, but the menu does
        cat.dine("food")
        self.assertEqual(cat.doing, "eat")

    def test_keeps_a_file_without_waking_up(self):
        cat, w = make(), self.around()
        run(cat, .1, w)
        cat.nap()
        run(cat, 10, w)
        cat.keep()
        self.assertEqual((cat.doing, cat.particles[-1].kind), ("nap", "heart"))

    def test_holds_still_for_what_you_are_bringing(self):
        cat = make()
        run(cat, 1)
        x, frames = cat.x, run(cat, 2, world(offered=True, cursor=(1050, 950)))
        self.assertTrue(cat.doing == "expect" and cat.x == x and frames[-1].pose == "beg")
        run(cat, 3)
        self.assertNotEqual(cat.doing, "expect")


class Messages(unittest.TestCase):
    def test_shows_a_message_at_once_and_waits_until_it_is_seen(self):
        cat, mail = make(x=300), object()
        run(cat, 1)
        cat.nap()
        run(cat, 8)
        x = cat.x
        run(cat, DT, world(mail=mail, cursor=(1500, 200)))
        self.assertTrue(cat.speaking and cat.holding == "letter" and cat.x == x)
        run(cat, 300, world(mail=mail))
        self.assertTrue(cat.speaking)
        run(cat, 3)
        self.assertFalse(cat.speaking or cat.holding or cat.doing == "deliver")

    def test_shows_it_from_up_on_a_window(self):
        cat, w = perched(), world(ledges=(shelf(),), mail=object())
        run(cat, DT, w)
        self.assertTrue(cat.speaking)
        run(cat, 5, w)
        self.assertTrue(cat.speaking and cat.perch == 7)

    def test_ponders_until_there_is_an_answer(self):
        cat, note = make(), object()
        run(cat, 1)
        run(cat, 20, world(pondering=note))
        self.assertTrue(cat.doing == "ponder" and cat.thought is note)
        run(cat, DT, world(mail=object()))
        self.assertTrue(cat.speaking and cat.thought is None)

    def test_waits_for_you_to_come_back(self):
        cat = make()
        run(cat, 30, world(mail=object(), idle=100))
        self.assertNotEqual(cat.doing, "deliver")

    def test_resumes_after_being_interrupted(self):
        cat, w = make(), world(mail=object())
        run(cat, 20, w, until=lambda: cat.speaking)
        cat.grab()
        self.assertFalse(cat.speaking)
        cat.drop()
        run(cat, 20, w, until=lambda: cat.speaking)
        self.assertTrue(cat.speaking)


class Extras(unittest.TestCase):
    def test_pants_when_hot_and_explains_only_sometimes(self):
        cat, hot, told, shown = make(), object(), 0, False
        run(cat, 1)
        for _ in range(round(400 / DT)):
            frame = cat.update(DT, world(hot=hot))
            told += cat.thought is hot and not shown
            shown = cat.thought is hot
        self.assertEqual(told, 1)
        self.assertNotEqual(cat._ail_after["hot"], 0)

    def test_hush_ends_the_complaint(self):
        cat = make()
        run(cat, 20, world(hot=object()), until=lambda: cat.thought)
        cat.hush()
        self.assertIsNone(cat.thought)
        for _ in range(round(900 / DT)):
            cat.update(DT, world(hot=object()))
            self.assertIsNone(cat.thought)

    def test_begs_at_the_food_bowl_until_plugged_in(self):
        cat, low, food = make(), object(), Bowl(33)
        run(cat, 90, world(low=low, food=food), until=lambda: cat.thought is low)
        self.assertLess(cat.x, 33 + 15 * 3)
        run(cat, 1, world(food=food))
        self.assertIsNone(cat.thought)

    def test_your_glass_is_not_drained_by_the_cat(self):
        cat, water = make(), Bowl(1967, 2, yours=True)
        run(cat, 1, world(water=water))
        cat._do("drink")
        self.assertIn("eat", {f.pose for f in run(cat, 40, world(water=water), until=lambda: cat.doing != "drink")})
        self.assertEqual(water.level, 2)

    def test_an_empty_glass_gets_a_reminder(self):
        cat, water = make(), Bowl(1967, 0, yours=True)
        run(cat, 150, world(water=water), until=lambda: cat.thought)
        self.assertEqual(cat.thought.title, "Time for a drink")

    def test_shows_how_to_stretch_but_does_not_nag(self):
        edges = 0
        for seed in range(6):
            cat, starts, told, was, shown = make(seed), 0, 0, None, None
            for _ in range(round(1500 / DT)):
                cat.update(DT, world(stiff=True))
                starts += cat.doing == "nudge" != was
                edges += cat.doing == "nudge" and cat.x < 100 or cat.x > 1900 and cat.doing == "nudge"
                told += cat.thought is not None and shown is None
                was, shown = cat.doing, cat.thought
                if shown:
                    cat.hush()
                    shown = None
            self.assertEqual((starts, told), (2, 1), seed)
        self.assertTrue(edges)

    def test_stretches_on_the_tree_too(self):
        cat, w = make(3), world(tree=1700, stiff=True, ledges=tree_ledges(1700, 1000, 3))
        poses = {f.pose for f in run(cat, 60, w)}
        self.assertIn("stretch", poses)

    def test_takes_a_file_home(self):
        cat, w = make(), world(house=1500)
        run(cat, 1, w)
        run(cat, 2, world(house=1500, offered=True))
        self.assertEqual(cat.doing, "expect")
        cat.keep()
        run(cat, DT, w)
        self.assertEqual(cat.holding, "file")
        self.assertIn("den", {f.pose for f in run(cat, 20, w, until=lambda: cat.doing != "stow")})
        self.assertLess(abs(cat.x - 1500), 5)


class Art(unittest.TestCase):
    def test_planted_paws_move_back_and_lifted_ones_forward(self):
        from math import tau
        from deskcat.sprites import _step
        for i in range(64):
            (x0, up0), (x1, up1) = _step(i / 64 * tau, 3), _step((i + 1) / 64 * tau, 3)
            self.assertEqual(x1 > x0, max(up0, up1) > 1e-9, i)

    def test_every_coat_has_a_colour_for_every_key(self):
        from deskcat.sprites import COATS, Frame, colour
        keys = {k for pose in POSES for eyes in ("open", "happy", "half") for mouth in ("cat", "yawn", "tongue")
                for k in render(Frame(pose, 0, eyes, mouth=mouth)).values()}
        self.assertLessEqual({"B1", "B2", "D1", "E1"}, keys)
        for coat in COATS:
            for key in keys:
                self.assertRegex(colour(coat, key), "^#[0-9a-f]{6}$")
        self.assertEqual(colour("Ginger", "B1"), colour("Ginger", "B"))

    def test_no_pose_is_clipped_by_the_window(self):
        from deskcat.sprites import GROUND, H, W, Frame
        for pose in POSES:
            steps = range(-2, 3) if pose == "held" else range(8)
            for step in steps:
                for tail in (-2, 2):
                    for look in ((0, 0), (1, 1), (-1, -1)):
                        cells = render(Frame(pose, step, "wide", look, "yawn", tail, 1))
                        xs, ys = {x for x, _ in cells}, {y for _, y in cells}
                        self.assertTrue(0 <= min(xs) and max(xs) < W, (pose, step, tail, min(xs), max(xs)))
                        self.assertTrue(0 <= min(ys) and max(ys) < H, (pose, step, tail, min(ys), max(ys)))
                        if pose not in ("held", "fall", "pounce", "climb"):
                            leaps = pose == "run" and step in (0, 4)
                            self.assertEqual(any((x, GROUND - 1) in cells for x in xs), not leaps, f"{pose} {step} floats, or doesn't leap")

    def test_paws_on_the_ground_stay_where_they_are_in_a_run(self):
        from deskcat.sprites import GALLOP, STRIDE
        for end, paws in ((1, 4), (2, 5)):  # hips and hind paws, shoulders and front paws
            down = [i for i, step in enumerate(GALLOP) if step[paws][1] == 0]
            self.assertEqual(len(down), 3)
            at = [GALLOP[i][end] + GALLOP[i][paws][0] + i * STRIDE / 8 for i in down]
            self.assertEqual(len(set(at)), 1, at)

    def test_brings_the_ball_back_at_a_run(self):
        cat = make()
        run(cat, 1)
        ball = Ball(cat.x + 300, world().floor)
        ball.thrown = True
        poses = set()
        for _ in range(round(20 / DT)):
            pose = cat.update(DT, world(ball=ball, cursor=(cat.x - 900 if not ball.carried else 100, 0))).pose
            if ball.carried:
                poses.add(pose)
        self.assertIn("run", poses)


if __name__ == "__main__":
    unittest.main()
