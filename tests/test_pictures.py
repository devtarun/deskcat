"""Pictures, in both of the ways a system may need them."""

import tkinter as tk
import unittest
from unittest import mock

from deskcat import desktop, windows

CELLS = {(0, 0): "#ff0000", (1, 0): "#ff0000", (3, 0): "#00ff00", (1, 1): "#00ff00"}


class Cells(unittest.TestCase):
    def test_spans_cover_each_stretch_of_a_row(self):
        self.assertEqual(windows.spans(CELLS, 2), [(0, 0, 4, 2), (6, 0, 2, 2), (2, 2, 2, 2)])
        self.assertEqual(windows.spans({}, 2), [])

    def test_a_bitmap_has_a_bit_for_each_pixel(self):
        text = windows.bitmap(5, 2, {(0, 0), (4, 1), (9, 9)}, 2)  # what lies outside is left out
        self.assertIn("cat_width 10\n#define cat_height 4\n", text)
        self.assertIn("{ 3,0,3,0,0,3,0,3 }", text)


class Shown(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.addCleanup(self.root.destroy)
        self.root.withdraw()
        self.canvas = tk.Canvas(self.root)

    def shown(self):
        return [self.canvas.itemcget(i, "image") for i in self.canvas.find_all() if self.canvas.itemcget(i, "state") == "normal"]

    def test_one_photo_or_a_bitmap_for_each_colour(self):
        for photos, number in ((True, 1), (False, 2)):
            with self.subTest(photos=photos), mock.patch.object(desktop, "PHOTOS", photos):
                art, small = windows.Art(self.root, 4, 2, CELLS, 3), windows.Art(self.root, 1, 1, {(0, 0): "#0000ff"}, 3)
                self.assertEqual((art.size, len(art.images), bool(art.spans)), ((12, 6), number, not photos))
                self.assertEqual({(i.width(), i.height()) for i in art.images}, {(12, 6)})
                picture = windows.Picture(self.canvas, "nw")
                picture.move(5, 7)
                for one in (art, small, art, small):
                    picture.show(one)
                    self.assertEqual(self.shown(), [str(i) for i in one.images])
                self.assertEqual({tuple(self.canvas.coords(i)) for i in picture.items}, {(5, 7)})
                picture.move(8, 9)
                self.assertEqual({tuple(self.canvas.coords(i)) for i in self.canvas.find_withtag(picture.tag)}, {(8, 9)})
                picture.show(None)
                self.assertEqual(self.shown(), [])


if __name__ == "__main__":
    unittest.main()
