import unittest
from datetime import datetime

from deskcat.ask import understand

NOW = datetime(2026, 12, 30, 14, 0)  # a Wednesday


class Reminders(unittest.TestCase):
    def test_times(self):
        for text, want, what in (
                ("call mum at 5", (30, 17, 0), "Call mum"), ("remind me to call mum at 5pm", (30, 17, 0), "Call mum"),
                ("stand up at 1", (31, 13, 0), "Stand up"), ("stand up at 1am", (31, 1, 0), "Stand up"), ("eat at 11", (30, 23, 0), "Eat"),
                ("stretch in 20 min", (30, 14, 20), "Stretch"), ("in an hour check the oven", (30, 15, 0), "Check the oven"),
                ("tea in 1h30m", (30, 15, 30), "Tea"), ("tea in 1 hour and 15 minutes", (30, 15, 15), "Tea"),
                ("tea in half an hour", (30, 14, 30), "Tea"), ("tea in an hour and a half", (30, 15, 30), "Tea"),
                ("standup tomorrow 9:30am", (31, 9, 30), "Standup"), ("tomorrow at 5 buy milk", (31, 17, 0), "Buy milk"),
                ("pay bills tomorrow", (31, 9, 0), "Pay bills"), ("run tomorrow evening", (31, 18, 0), "Run"),
                ("run tomorrow morning at 6", (31, 6, 0), "Run"), ("bins tonight at 9", (30, 21, 0), "Bins"),
                ("bins tonight", (30, 20, 0), "Bins"), ("lunch at noon", (31, 12, 0), "Lunch"),
                ("backup at 17:45", (30, 17, 45), "Backup"), ("buy 6 eggs at 7pm", (30, 19, 0), "Buy 6 eggs"),
                ("read chapter 3 at 4", (30, 16, 0), "Read chapter 3"), ("sit in the sun at 5", (30, 17, 0), "Sit in the sun"),
                ("remind me at 6 to water plants", (30, 18, 0), "Water plants"), ("sleep at midnight", (31, 0, 0), "Sleep"),
                ("focus at 5", (30, 17, 0), "Focus"), ("remind me to focus in 10 min", (30, 14, 10), "Focus")):
            ask = understand(text, NOW)
            self.assertEqual(ask.does, "remind", (text, ask))
            due = datetime.fromtimestamp(ask.args[0])
            self.assertEqual(((due.day, due.hour, due.minute), ask.args[1]), (want, what), text)

    def test_late_at_night(self):
        for text, want in (("call mum at 5", (31, 17)), ("up at 7", (31, 7)), ("up at 5am", (31, 5)), ("tea at 11", (30, 23))):
            due = datetime.fromtimestamp(understand(text, NOW.replace(hour=22)).args[0])
            self.assertEqual((due.day, due.hour), want, text)

    def test_days(self):
        for text, want in (("rent on friday at 10", (2027, 1, 1, 10)), ("rent friday 5pm", (2027, 1, 1, 17)),
                           ("gym on wednesday at 6", (2026, 12, 30, 18)), ("gym on wednesday at 9am", (2027, 1, 6, 9)),
                           ("gym on wed at 1pm", (2027, 1, 6, 13)), ("tax on 5 jan", (2027, 1, 5, 9)),
                           ("party on 31 december at 8pm", (2026, 12, 31, 20)), ("trip jan 5th at 7", (2027, 1, 5, 7)),
                           ("dentist in 2 days at 11", (2027, 1, 1, 11)), ("dentist in 2 weeks", (2027, 1, 13, 14))):
            ask = understand(text, NOW)
            self.assertEqual(ask.does, "remind", (text, ask))
            self.assertEqual(datetime.fromtimestamp(ask.args[0]), datetime(*want), text)

    def test_says_what_it_understood(self):
        self.assertEqual(understand("call mum at 5", NOW).reply, "Today, 5:00 PM: call mum")
        self.assertEqual(understand("rent on friday at 10", NOW).reply, "Friday, 10:00 AM: rent")

    def test_asks_when_something_is_missing(self):
        for text in ("", "call mum", "at 5", "remind me", "remind me at 5", "buy 6 eggs", "x today at 9am",
                     "x on 31 feb", "x in 99999999999 days", "x at 25", "hello", "in", "at", "@", "focus 0", "focus 900"):
            self.assertIsNone(understand(text, NOW).does, text)


class Focus(unittest.TestCase):
    def test_lengths(self):
        for text, minutes in (("focus", 25), ("Focus 50", 50), ("focus for 45 min", 45), ("start a focus session", 25),
                              ("start a 45 minute focus session", 45), ("start a 45-minute focus", 45), ("focus for an hour", 60),
                              ("focus on the report for 1.5 hours", 90), ("focus 1h 30m", 90)):
            ask = understand(text, NOW)
            self.assertEqual((ask.does, ask.args), ("focus", (minutes,)), (text, ask))
        for text in ("stop focus", "end the focus session", "cancel focus"):
            self.assertEqual(understand(text, NOW).does, "end_focus", text)

    def test_names(self):
        for text, name in (("your name is miso", "Miso"), ("I'll call you Mr. Whiskers!", "Mr. Whiskers"), ("You're called 'Zoë'", "Zoë")):
            for helper in (None, "Claude"):
                self.assertEqual(understand(text, helper=helper)[::2], ("name", (name,)))
        for text in ("your name is ", "Your name is", "your name is what?", "your name is " + "x" * 21):
            self.assertIsNone(understand(text, helper="Claude").does, text)
        self.assertEqual(understand("call mum at 5").does, "remind")
        self.assertEqual(understand("what's your name?", helper="Claude").does, "question")
