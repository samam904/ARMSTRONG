"""Special days: on New Year, Christmas, Halloween and so on, the greeting banner changes and ARMSTRONG says it once.

Built-in days are below. Users can add their own (and their birthday) in Settings > Customisation > Special days.
Dates can be typed the way people write them: '21 Mar', 'March 21', '21/03', '2027-03-21' or '03-21'.
"""
import datetime
import re

from armstrong.core import store

MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def easter(year):
    """Easter Sunday (Western), by the anonymous Gregorian algorithm."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = (h + l - 7 * m + 114) % 31 + 1
    return datetime.date(year, month, day)


# (month, day) or a function of the year -> (banner, what ARMSTRONG says)
BUILTIN = [
    ((1, 1), "HAPPY NEW YEAR", "Happy New Year! Here's to a good one."),
    ((2, 14), "HAPPY VALENTINE'S", "Happy Valentine's Day!"),
    (lambda y: easter(y), "HAPPY EASTER", "Happy Easter! Hope there's chocolate involved."),
    ((10, 31), "HAPPY HALLOWEEN", "Happy Halloween! Boo."),
    ((12, 24), "CHRISTMAS EVE", "It's Christmas Eve! Santa's on his way."),
    ((12, 25), "MERRY CHRISTMAS", "Merry Christmas!"),
    ((12, 31), "NEW YEAR'S EVE", "It's New Year's Eve! Have a great night."),
]
UK = [
    ((3, 1), "ST DAVID'S DAY", "Happy St David's Day! Dydd Gŵyl Dewi Hapus!"),
    ((11, 5), "BONFIRE NIGHT", "Remember, remember the fifth of November! Happy Bonfire Night."),
    ((12, 26), "BOXING DAY", "Happy Boxing Day! Leftovers for breakfast, then."),
]


def parse_day(text):
    """'21 Mar', 'March 21', '21/03', '2027-03-21', '03-21' -> (month, day, year or None, rest of the line), or None."""
    s = text.strip()
    m = re.match(r"(\d{4})-(\d{1,2})-(\d{1,2})\b\s*(.*)", s)
    if m:
        return int(m.group(2)), int(m.group(3)), int(m.group(1)), m.group(4).strip()
    m = re.match(r"(\d{1,2})(?:st|nd|rd|th)?\s+([a-z]{3})[a-z]*\.?\b\s*(.*)", s, re.I)            # 21 Mar / 21st March
    if m and m.group(2).lower() in MONTHS:
        return MONTHS[m.group(2).lower()], int(m.group(1)), None, m.group(3).strip()
    m = re.match(r"([a-z]{3})[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b\s*(.*)", s, re.I)            # March 21
    if m and m.group(1).lower() in MONTHS:
        return MONTHS[m.group(1).lower()], int(m.group(2)), None, m.group(3).strip()
    m = re.match(r"(\d{1,2})/(\d{1,2})\b\s*(.*)", s)                                              # 21/03 (day first, UK style)
    if m:
        return int(m.group(2)), int(m.group(1)), None, m.group(3).strip()
    m = re.match(r"(\d{1,2})-(\d{1,2})\b\s*(.*)", s)                                              # 03-21 (month first, like the ISO form)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        if a > 12 >= b:                                                                           # 21-03 can only be day-month
            a, b = b, a
        return a, b, None, m.group(3).strip()
    return None


def _on(d, when):
    if callable(when):
        return when(d.year) == d
    return (d.month, d.day) == when


def today(d=None, settings=None):
    """(banner text, message) for a special day, or None on an ordinary day."""
    s = settings or store.settings()
    ev = s.get("events", {}) or {}
    if not ev.get("enabled", True):
        return None
    d = d or datetime.date.today()
    name = (s.get("user_name") or "").strip()
    bday = parse_day(ev.get("birthday", "") or "")
    if bday and (bday[0], bday[1]) == (d.month, d.day):
        return "HAPPY BIRTHDAY", f"Happy birthday{', ' + name if name else ''}! Hope it's a great one."
    for line in (ev.get("custom", "") or "").splitlines():
        p = parse_day(line)
        if p and (p[0], p[1]) == (d.month, d.day) and (p[2] in (None, d.year)):
            msg = p[3] or "Today's a special day!"
            short = msg.rstrip("!. ").upper()
            return (short if len(short) <= 18 else None), msg
    days = BUILTIN + (UK if ev.get("uk", True) else [])
    for when, banner, msg in days:
        if _on(d, when):
            return banner, msg
    return None


def banner_text(d=None):
    """What the greeting banner should say today: the special day, or good morning / afternoon / evening / night."""
    from armstrong.core import art
    t = today(d)
    return (t[0] if t and t[0] else None) or art.greeting_text()


def say_once(d=None):
    """The special-day message, the first time ARMSTRONG opens on that day (None otherwise)."""
    d = d or datetime.date.today()
    t = today(d)
    if not t:
        return None
    if (store.get("events", {}) or {}).get("said") == d.isoformat():
        return None
    store.save({"events": {"said": d.isoformat()}})
    return t[1]
