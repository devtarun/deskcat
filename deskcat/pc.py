"""How the computer is feeling: processor load, and who is to blame for it."""

import time

from . import desktop
from .watch import stem


class Load:
    """Smoothed over about 20 seconds, so that a brief spike doesn't count."""

    def __init__(self):
        self.last = None
        self.level = 0.0
        self.hot = False

    def update(self, dt):
        now = desktop.processor_times()
        if self.last and now[1] > self.last[1]:
            self.feel(100 * (1 - (now[0] - self.last[0]) / (now[1] - self.last[1])), dt)
        self.last = now

    def feel(self, percent, dt):
        self.level += (percent - self.level) * min(1, dt / 20)
        self.hot = self.level > (65 if self.hot else 85)


def busiest(over=.6):
    """The name of the program using the most processor time, measured over a moment."""
    def spent():
        out = {}
        for pid, (_, exe) in desktop.processes().items():
            if pid and (handle := desktop.open_process(pid)):
                if (used := desktop.time_used(handle)) is not None:
                    out[pid] = stem(exe), used
                desktop.close_process(handle)
        return out

    before = spent()
    time.sleep(over)
    totals = {}
    for pid, (name, ticks) in spent().items():
        if pid in before:
            totals[name] = totals.get(name, 0) + ticks - before[pid][1]
    return max(totals, key=totals.get, default="")
