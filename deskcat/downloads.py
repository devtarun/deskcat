"""Notices when a download finishes, by watching the Downloads folder.

Chrome, and browsers made from it such as Edge and Brave, write to a .crdownload file and rename
it at the end. So does Firefox with .part, which is only looked for on Linux so far. A renamed file keeps its
number, so what it became can be found under any name.
"""

import os
import time
from pathlib import Path

from .desktop import PARTIAL, downloads_folder
from .inbox import Message, spoken

LONG = 10  # seconds; anything quicker needs no announcement


def short(name, most=40):
    """A long name loses its middle, as the end says what kind of file it is."""
    return name if len(name) <= most else f"{name[:most - 15]}…{name[-14:]}"


def hold(path):
    """Linux gives the number of a deleted file to the next new one, but not while it is open. Windows
    doesn't do that, and wouldn't let the browser rename a file that is open."""
    return None if os.name == "nt" else open(path, "rb")


class Downloads:
    def __init__(self, where=None, long=LONG):
        self.where, self.long = Path(where or downloads_folder()), long
        self.partial = {}  # file number: (path, when it was started, the file held open)

    def poll(self):
        """Messages about downloads that ended since last time. A cancelled one just disappears."""
        try:
            names = os.listdir(self.where)
        except OSError:
            return []
        now = {}
        for name in names:
            if name.endswith(PARTIAL):
                try:
                    info = os.stat(self.where / name)
                    was = self.partial.get(info.st_ino)
                    _, start, held = was or (None, time.time(), hold(self.where / name))
                    now[info.st_ino] = self.where / name, getattr(info, "st_birthtime", start), held  # Linux doesn't tell
                except OSError:
                    pass  # finished between listing and looking, so it is found below
        ended = {n: was for n, was in self.partial.items() if n not in now}
        self.partial = now
        out = []
        for number, (path, start, held) in ended.items():
            done = self._renamed(number, path, names)
            if held:
                held.close()
            took = time.time() - start
            if done and took >= self.long:
                out.append(Message(short(done.name), f"downloaded in {spoken(took)}", file=str(done)))
        return out

    def _renamed(self, number, path, names):
        likely = path.stem
        for name in (likely, *names):
            try:
                if not name.endswith(PARTIAL) and os.stat(self.where / name).st_ino == number:
                    return self.where / name
            except OSError:
                pass
        return None
