"""Write a contact sheet of every pose, for judging the art without running the app.

    python tools/preview.py out.png [coat]
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from deskcat.sprites import COATS, GROUND, H, W, Frame, colour, encode_png, render  # noqa: E402

F = Frame
SHEET = [
    F("sit"), F("sit", look=(1, -1), tail=2), F("sit", look=(-1, 1), tail=-2), F("sit", eyes="closed", mouth="yawn"),
    F("sit", eyes="happy"), F("sit", eyes="half", ear=1), F("groom", 0, "closed", mouth="tongue"),
    F("groom", 1, "closed", mouth="tongue"),
    F("walk", 0), F("walk", 2), F("walk", 4), F("walk", 6), F("run", 0), F("run", 2), F("run", 4), F("run", 6),
    F("loaf"), F("loaf", 1, "half"), F("belly", 0), F("belly", 1, "happy", mouth="open"), F("belly", 3, "happy", mouth="open", tail=2), F("sleep", 0, "closed"), F("sleep", 1, "closed"), F("stretch", 0, "closed", mouth="open"),
    F("crouch", 1, "wide"), F("crouch", 3, "wide"), F("pounce", eyes="wide", mouth="open"),
    F("fish", 0, "wide", (1, 1)), F("fish", 2, "wide", (1, 1)), F("held", 0, "wide"), F("held", 1, "half"),
    F("fall", 0, "wide", mouth="open"), F("fall", 1, "wide", mouth="open"), F("land", 0, "squint"), F("sit", eyes="wide"),
    F("climb", 0), F("climb", 1, tail=2), F("climb", 3, tail=-2), F("bat", 0), F("bat", 2), F("scratch", 0, look=(1, -1)), F("scratch", 3, look=(1, -1)), F("reach", 0, "wide", (1, -1)), F("reach", 2, "wide", (1, -1), "open"), F("den", 0, "closed"), F("eat", 0, "half", (0, 1)), F("beg", 0, "wide", (0, -1), "open"), F("beg", 1, "wide"), F("hold", 0), F("hold", 3, look=(1, -1)),
]


def main(path, coat="Ginger"):
    frames = [(f, c) for c in COATS for f in (F("sit"), F("walk", 2), F("sleep", 0, "closed"), F("loaf"))] \
        if coat == "all" else [(f, coat) for f in SHEET]
    cols, cells = 8, {}
    rows = -(-len(frames) // cols)
    for x in range(cols * W):
        for y in range(rows * H):
            cells[x, y] = "#26324a" if y % H >= GROUND else ("#8fb7d9" if (x // W + y // H) % 2 else "#9cc3e3")
    for i, (frame, c) in enumerate(frames):
        for (x, y), k in render(frame).items():
            cells[i % cols * W + x, i // cols * H + y] = colour(c, k)
    Path(path).write_bytes(encode_png(cols * W, rows * H, cells, 4))


if __name__ == "__main__":
    main(*sys.argv[1:])
