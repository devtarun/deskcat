import importlib.util
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deskcat.sprites import COATS, H, POSES, W, frame_png, icon_png

_spec = importlib.util.spec_from_file_location("preview", Path(__file__).resolve().parent.parent / "tools" / "preview.py")
preview = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(preview)


def size(png):
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", png[16:24])


class Icon(unittest.TestCase):
    def test_every_size_is_a_picture_of_that_size(self):
        spec = importlib.util.spec_from_file_location("exe", Path(__file__).parent.parent / "tools" / "exe.py")
        exe = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(exe)
        data = exe.icon()
        kind, count = struct.unpack("<HH", data[2:6])
        self.assertEqual((kind, count), (1, 3))
        for i in range(count):
            side, size, at = data[6 + 16 * i], *struct.unpack("<II", data[14 + 16 * i:22 + 16 * i])
            self.assertEqual(struct.unpack(">II", data[at + 16:at + 24]), (side or 256,) * 2)
            self.assertTrue(data[at:].startswith(b"\x89PNG") and data[at:at + size].endswith(b"IEND\xaeB`\x82"))


class Preview(unittest.TestCase):
    def test_draws_a_sheet(self):
        with tempfile.TemporaryDirectory() as folder:
            for args, pictures in ((("Calico",), len(preview.SHEET)), (("all",), 4 * len(COATS))):
                path = Path(folder, "out.png")
                preview.main(path, *args)
                self.assertEqual(size(path.read_bytes()), (8 * W * 4, -(-pictures // 8) * H * 4))

    def test_shows_every_pose(self):
        self.assertEqual(set(POSES) - {f.pose for f in preview.SHEET}, set())

    def test_pictures_for_the_app(self):
        self.assertEqual(size(frame_png(preview.F("sit"), "Ginger", 3, True)), (W * 3, H * 3))
        self.assertGreater(size(icon_png("heart", 2))[0], 5)


@unittest.skipUnless(importlib.util.find_spec("PIL") and sys.platform == "win32", "needs Pillow, and the fonts of Windows")
class Film(unittest.TestCase):
    def test_the_story_plays_to_its_end(self):
        spec = importlib.util.spec_from_file_location("film", Path(__file__).parent.parent / "tools" / "film.py")
        film = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(film)
        with mock.patch.object(film.Film, "_draw", lambda f, frame: (f.scene, f.cat.doing, f.cat.speaking, f.ball.carried)):
            seen = film.shoot()
        self.assertLess(len(seen) * film.DT, 25)
        self.assertEqual(list(dict.fromkeys(s[0] for s in seen)), ["climb", "play", "fetch", "message"])
        self.assertTrue(any(s[1] == "excited" for s in seen) and any(s[3] for s in seen))
        self.assertGreater(sum(s[2] for s in seen) * film.DT, 3)  # long enough to read


if __name__ == "__main__":
    unittest.main()
