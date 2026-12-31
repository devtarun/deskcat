"""What the cat has to tell the user, and when: messages, reminders and focus sessions. No Tk and no Windows calls."""

import math
import time
from datetime import datetime

from . import ask
from .inbox import Message
from .props import BAR

BREAK = 180  # seconds away from the computer that count as a break
SNOOZE = 600
STIFF = 3600  # seconds at the computer without one before the cat shows how to stretch


class Diary:
    """Needs `settings`, `_set(field, value)` to change and keep one, `cat`, `mail` and `idle`."""

    stage = None, 0  # of the break after focusing, and since when
    _rested = None  # when the user last came back from a break
    _noticed = 0  # when that was last looked into
    _length = 25  # minutes in the last focus session

    def _dismiss(self):
        if self.cat.thought:
            self.cat.hush()
        elif message := self._mail():
            self.mail.remove(message)
            if message.reminder in self.settings["reminders"]:
                self._forget_reminder(message.reminder)

    def _press_button(self):
        message = self._mail()
        self._dismiss()
        if message and message.reminder:
            self._ask_remind(time.time() + SNOOZE, message.reminder[1])
        elif message:
            self._ask_focus(self._length)

    def _asked(self, request):
        getattr(self, "_ask_" + request.does)(*request.args)

    def _ask_remind(self, due, what):
        self._set("reminders", sorted([*self.settings["reminders"], [due, what]]))
        self.cat.agree()

    def _ask_name(self, name):
        self._set("name", name)
        self.cat.agree()

    def _forget_reminder(self, reminder):
        self._set("reminders", [r for r in self.settings["reminders"] if r is not reminder])
        self.mail = [m for m in self.mail if m.reminder is not reminder]

    def _ask_focus(self, minutes):
        now = time.time()
        self.mail = [m for m in self.mail if m.letter]  # any talk of the last session
        self.stage = None, 0
        self._set("focus", [now, now + minutes * 60])
        self.cat.agree()

    def _ask_end_focus(self):
        self._set("focus", None)
        self.cat.agree()

    def _bar(self):
        if not self.settings["focus"]:
            return 0
        start, end = self.settings["focus"]
        return 1 + min(BAR, max(0, math.ceil(BAR * (end - time.time()) / (end - start))))

    def _mail(self):
        """The message to deliver next. While the user concentrates, only what can't wait."""
        return next((m for m in self.mail if not self.settings["focus"] or m.reminder or m.asked or m.question or m.detail.startswith("needs")), None)

    def _stiff(self, now):
        """Whether it is time to get up. The end of a focus session has its own way of saying so."""
        return bool(self.settings["breaks"] and not self.settings["focus"] and not self.stage[0] and self.idle < 30
                    and self._rested is not None and now - self._rested >= STIFF)

    def _keep_time(self, now):
        if self._rested is None or self.idle >= BREAK or now - self._noticed > BREAK:  # the last if the computer slept
            self._rested = now
        self._noticed = now
        for reminder in self.settings["reminders"]:
            due, what = reminder
            if due <= now and not any(m.reminder is reminder for m in self.mail):
                when = datetime.fromtimestamp(due)
                late = now - due > 120
                text = ask.clock(when) if when.date() == datetime.fromtimestamp(now).date() else ask.say(when, datetime.fromtimestamp(now))
                self.mail.append(Message(what, f"was due at {text}" if late else text, mark="",
                                               button="10 minutes later", reminder=reminder))
        stage, since = self.stage
        if self.settings["focus"] and now >= self.settings["focus"][1]:
            start, end = self.settings["focus"]
            self._length = round((end - start) / 60)
            self._set("focus", None)
            if now - end < 3600:  # or the computer was off, and it is old news
                self._say("break", now, f"{self._length} minutes done", "Take a break?")
        elif stage == "break":
            if self.idle >= BREAK:
                self._say("away", now)
            elif not self._talking():
                self.stage = None, 0
        elif stage == "away" and self.idle < 5:
            self._say("back", now, "Welcome back!", "Ready for more?", f"Focus for {self._length} min")
        elif stage == "back" and (now - since > 90 or not self._talking()):
            self._say(None, now)

    def _talking(self):
        return any(not m.letter for m in self.mail)

    def _say(self, stage, now, *words):
        self.stage = stage, now
        self.mail = [m for m in self.mail if m.letter]
        if words:
            title, detail, *button = words
            self.mail.insert(0, Message(title, detail, mark="", button=button[0] if button else None, letter=False))
