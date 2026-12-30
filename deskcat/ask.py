"""Works out what the user has typed to the cat. No Tk and no Windows calls in here.

Each skill looks at the text and returns an `Ask` if it is meant for it, or None. To teach the
cat something new, write a skill, add it to SKILLS, and give Diary an `_ask_<does>` method.
"""

import re
from datetime import datetime, timedelta
from typing import NamedTuple


class Ask(NamedTuple):
    does: str | None  # None if something is still missing, and the reply says what
    reply: str  # what the cat understood, shown while typing
    args: tuple = ()


NAME = 20  # letters in the cat's name, at most
HINT = 'Try "call mum at 5" or "focus for 50 min"'
WORDS = {"a": 1, "an": 1, "half a": .5, "half an": .5, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
         "ten": 10, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "ninety": 90}
UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
PARTS = {"morning": 9, "afternoon": 14, "evening": 18, "night": 20}  # when no hour is given

_AMOUNT = (r"(\d+(?:\.\d+)?|" + "|".join(sorted(WORDS, key=len, reverse=True)) + r")[\s-]*"
           r"(seconds?|secs?|s|minutes?|mins?|m|hours?|hrs?|h|days?|d|weeks?|w)(?![a-z])")
AMOUNT = re.compile(r"(?<![\w.])" + _AMOUNT, re.I)
AFTER = re.compile(r"\bin\s+" + _AMOUNT + r"(?:\s*(?:and|,)?\s*" + _AMOUNT + ")?", re.I)
CLOCK = re.compile(r"(?:(?<!\w)(?P<at>at|by|@)\s*)?(?<![\w.:])(?:(?P<h>\d{1,2})(?:[:.](?P<m>\d\d))?(?:\s*(?P<half>[ap])\.?m\b\.?)?"
                   r"(?:\s*o'?clock)?|(?P<word>noon|midnight))(?![\w:])", re.I)
DAY = re.compile(r"\b(?:(?P<near>today|tonight|tomorrow|tmrw)|(?:(?:on|next|this)\s+)?(?P<day>" + "|".join(DAYS) + r")|"
                 r"(?:on|next|this)\s+(?P<short>mon|tues?|wed|thu(?:rs?)?|fri|sat|sun)|"
                 r"(?:on\s+)?(?:the\s+)?(?P<d1>\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?(?P<m1>" + "|".join(MONTHS) + r")[a-z]*|"
                 r"(?:on\s+)?(?P<m2>" + "|".join(MONTHS) + r")[a-z]*\s+(?P<d2>\d{1,2})(?:st|nd|rd|th)?)\b(?!:)", re.I)
PART = re.compile(r"\b(?:(?:in\s+the|this|at)\s+|(?<=tomorrow )|(?<=day ))(morning|afternoon|evening|night)\b", re.I)


def _seconds(number, unit):
    n = WORDS.get(number.lower())
    return (float(number) if n is None else n) * UNITS[unit[0].lower()]


def _last(pattern, text, keep=lambda m: True):
    return next((m for m in reversed(list(pattern.finditer(text))) if keep(m)), None)


def _is_time(m):
    """A bare number is not a time, or "buy 6 eggs" would be one."""
    if m["word"]:
        return True
    hour = int(m["h"])
    return bool((m["at"] or m["m"] or m["half"]) and int(m["m"] or 0) < 60
                and (1 <= hour <= 12 if m["half"] else hour < 24))


def when(text, now):
    """(the datetime mentioned or None, the text without it)"""
    text = re.sub(r"\b(an|one|\d+) hours? and a half\b",
                  lambda m: f"{int(WORDS.get(m[1].lower(), 0) or m[1]) + .5} hours", text, flags=re.I)
    after, rest = _last(AFTER, text), text
    if after:
        rest = text[:after.start()] + " " + text[after.end():]
        seconds = _seconds(after[1], after[2]) + (_seconds(after[3], after[4]) if after[3] else 0)
        if after[2][0].lower() not in "dw":
            return now + timedelta(seconds=seconds), rest

    day = _last(DAY, rest)
    if day:
        rest = rest[:day.start()] + ("tomorrow " if day["near"] else "day ") + rest[day.end():].lstrip()  # for PART's sake
    part = _last(PART, rest)
    if part:
        rest = rest[:part.start()] + " " + rest[part.end():]
    if day:
        rest = rest[:day.start()] + rest[day.start():].replace("tomorrow " if day["near"] else "day ", " ", 1)
    clock = _last(CLOCK, rest, _is_time)
    if clock:
        rest = rest[:clock.start()] + " " + rest[clock.end():]
    if not (after or day or part or clock):
        return None, text

    near = (day and day["near"] or "").lower()
    span = "night" if near == "tonight" else part[1].lower() if part else None
    minute, sure = 0, True  # sure: whether it can only be that half of the day
    if not clock:
        hour = PARTS.get(span, 9)
        if after:
            hour, minute = now.hour, now.minute
    elif clock["word"]:
        hour = 12 if clock["word"].lower() == "noon" else 24
    else:
        hour, minute = int(clock["h"]), int(clock["m"] or 0)
        half = (clock["half"] or "").lower() or (span and ("a" if span == "morning" else "p"))
        if half and hour <= 12:
            hour = hour % 12 + (12 if half == "p" else 0)
        else:
            sure = hour > 12 or hour == 0

    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    at = lambda date, h=None: date + timedelta(hours=hour if h is None else h, minutes=minute)
    if after:
        date = start + timedelta(seconds=seconds)
    elif near in ("tomorrow", "tmrw"):
        date = start + timedelta(days=1)
    elif day and (name := (day["day"] or day["short"] or "").lower()):
        ahead = (next(i for i, d in enumerate(DAYS) if d.startswith(name[:3])) - now.weekday()) % 7
        date = start + timedelta(days=ahead)
        if at(date, hour if sure or hour > 6 else hour + 12) <= now:
            date += timedelta(days=7)
    elif day and not near:
        date = start.replace(month=MONTHS.index((day["m1"] or day["m2"])[:3].lower()) + 1, day=int(day["d1"] or day["d2"]))
        if date < start:
            date = date.replace(year=date.year + 1)
    else:  # today, or the next time the clock says so
        options = [at(start)] if sure else [at(start, h) for h in (hour, hour + 12) if h < 24]
        if not near:
            options += [o + timedelta(days=1) for o in options if sure or o.hour > 6]  # nobody means 5 in the morning
        return next((o for o in options if o > now), options[-1]), rest
    return at(date, hour if sure or hour > 6 else hour + 12), rest  # 5 on another day is in the afternoon


def clock(moment):
    return moment.strftime("%I:%M %p").lstrip("0")


def say(moment, now):
    days = (moment.date() - now.date()).days
    if days < 7:
        name = {0: "Today", 1: "Tomorrow", -1: "Yesterday"}.get(days) or moment.strftime("%A" if days > 0 else "%d %b").lstrip("0")
    else:
        name = f"{moment:%a} {moment.day} {moment:%b}" + (f" {moment.year}" if moment.year != now.year else "")
    return f"{name}, {clock(moment)}"


# --- skills --------------------------------------------------------------------------

def _end_focus(text, now):
    if re.match(r"(stop|end|cancel|finish|quit)\b.*\bfocus", text, re.I):
        return Ask("end_focus", "End the focus session")


def _focus(text, now):
    if (not re.match(r"(?:(?:please|start|begin|do|let'?s|another|new|an?|my|\d+|h|hours?|mins?|minutes?)[\s-]+)*focus\b", text, re.I)
            or AFTER.search(text) or _last(CLOCK, text, _is_time)):
        return None
    amounts = [_seconds(*m) for m in AMOUNT.findall(text)]
    bare = re.search(r"\bfocus\s+(?:for\s+)?(\d+)$", text, re.I)
    minutes = round(sum(amounts) / 60) if amounts else int(bare[1]) if bare else 25
    if not 1 <= minutes <= 240:
        return Ask(None, "Anything from 1 minute to 4 hours")
    return Ask("focus", f"Focus for {minutes} min, until {clock(now + timedelta(minutes=minutes))}", (minutes,))


def _remind(text, now):
    try:
        moment, rest = when(text, now)
    except (ValueError, OverflowError):  # 31 February, or in a billion days
        return Ask(None, "I don't know that day")
    rest = re.sub(r"^\W*(please\s+)?(can you\s+)?(set\s+)?(a\s+)?(remind(er)?\b)(\s+me\b)?(\s+(to|that|about|for)\b)?", "", rest, flags=re.I)
    rest = re.sub(r"\s+", " ", rest).strip(" ,.;-")
    rest = re.sub(r"^(to|that)\s+|(\s+(on|at|by|in))+$", "", rest, flags=re.I)
    if not rest or rest.lower() in ("on", "at", "by", "to"):
        return Ask(None, "Remind you of what?" if moment else HINT)
    if not moment:
        return Ask(None, "When? Say: at 5, in 20 min, tomorrow 9am")
    if moment <= now:
        return Ask(None, f"{say(moment, now)} has already gone")
    return Ask("remind", f"{say(moment, now)}: {rest}", (moment.timestamp(), rest[0].upper() + rest[1:]))


def _name(text, now):
    m = re.match(r"\W*(?:your (?:new )?name(?: is|'s)|(?:i(?:'ll| will)?|let me) call you|you(?:'re| are) called)\b\W*(.*)", text, re.I)
    if not m:
        return None
    name = m[1].strip(" .!\"'")
    if not name or name.endswith("?"):
        return Ask(None, "What would you like to call me?")
    if len(name) > NAME:
        return Ask(None, "That's a bit long for a cat")
    name = name[0].upper() + name[1:]
    return Ask("name", f"{name}? I like it", (name,))


SKILLS = [_name, _end_focus, _focus, _remind]  # the first to answer wins, and reminders take what is left


QUESTION = re.compile(r"(who|what|when|where|why|which|how)\b|.*\?$", re.I)


def understand(text, now=None, helper=None):
    """helper is the name of the AI that takes everything the skills don't, if the user has chosen one."""
    text, now = " ".join(text.split()), now or datetime.now()
    if not text:
        return Ask(None, HINT if not helper else 'Ask anything, or try "call mum at 5"')
    ask = next(ask for skill in SKILLS if (ask := skill(text, now)))
    if not helper or _name(text, now) or ask.does and (not QUESTION.match(text) or re.search(r"\bremind", text, re.I)):
        return ask
    wording = f"When? Or press Enter to ask {helper}" if re.match(r"\W*(please\s+)?remind", text, re.I) else f"Press Enter to ask {helper}"
    return Ask("question", wording, (text,))
