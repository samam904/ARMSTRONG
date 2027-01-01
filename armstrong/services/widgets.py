"""Your own widgets: what each kind shows, drawn as rich Text lines.

Used by the main screen (dash.CustomTile), the live preview in Settings > Customisation and the
'make widget' chat command, so a widget looks the same everywhere.

A widget is a small dict saved in widgets.json in the user's own data folder:
  {"id", "kind", "title", "content", "every", "frame", "color", "size", ...kind extras}
Nothing here is ever shipped with ARMSTRONG; share codes leave out file paths and anything private.
"""
import base64
import calendar as _cal
import datetime
import json
import re
import shutil
import zlib

from rich.cells import cell_len, set_cell_size
from rich.text import Text

from armstrong.core import art, store, themes
from armstrong.core import platform as P

# kind: (label in the maker, short help, how often it redraws in seconds or None)
KINDS = {
    "text": ("Note", "Type your note below.", None),
    "bigtext": ("Big text", "A word or two, drawn in big banner letters. Pick a letter style below.", None),
    "art": ("ASCII art", "Paste a small piece of ASCII art below.", None),
    "picture": ("Picture", "Pick a picture file (PNG, JPG...) with BROWSE, or type its path. It's turned into text art.", None),
    "animation": ("Animated art", "Paste the frames of an animation, with a line of --- between frames. "
                                  "'Refresh every' is the seconds per frame (0.2 or more).", "every"),
    "calendar": ("Calendar", "Shows this month with today marked. Optional: add dates below, one per line, "
                             "e.g. '2027-01-14 Dentist' or '03-21 Mum's birthday' (every year).", 600),
    "clock": ("Clock", "Time format below, e.g. %H:%M:%S or %a %d %b %H:%M (empty = HH:MM:SS).", 1),
    "worldclock": ("World clock", "One place per line: a city (Tokyo, New York, Sydney...) or a time zone "
                                  "like Asia/Tokyo or UTC+5:30.", 20),
    "countdown": ("Countdown", "The date below: YYYY-MM-DD or YYYY-MM-DD HH:MM. Title = what it's counting to.", 30),
    "progress": ("Progress bar", "Type day, week, month or year, or two dates like 2027-01-05 to 2027-03-28 "
                                 "(how far through a term, a project...).", 60),
    "quotes": ("Rotating lines", "Quotes, tips or reminders, one per line. Shows one at a time, changing every "
                                 "'Refresh every' seconds.", "every"),
    "system": ("Computer stats", "Shows memory, disk and uptime. Nothing to fill in.", 5),
    "command": ("Command output", "A command to run (its output is shown), e.g. 'ping -n 1 1.1.1.1'. Refresh every 10+ seconds.", "slow"),
    "web": ("Web page text", "A web address; shows the page's text. Refresh every 300+ seconds.", "slow"),
    "ai": ("Ask ARMSTRONG", "What ARMSTRONG should write, e.g. 'a short motivational quote' or 'a fun fact about space'. "
                            "Refreshes every 30+ minutes (uses your AI model).", "slow"),
}
NEEDS_CONTENT = {"text", "bigtext", "art", "picture", "animation", "countdown", "worldclock", "progress", "quotes", "command", "web", "ai"}
BIG_FONTS = [("small", "Small"), ("standard", "Standard"), ("mini", "Mini"), ("slant", "Slant"), ("big", "Big")]
FRAMES = ["none", "single", "rounded", "double", "heavy", "ascii", "terminal"]
MAX_ROWS = 14            # tallest widget, so a widget can't swallow the chat
SHARE_PREFIX = "ARMW1:"


def label(kind):
    return KINDS.get(kind, (kind,))[0]


def refresh_every(w):
    """Seconds between redraws for this widget, or None if it never changes."""
    k = w.get("kind")
    r = KINDS.get(k, ("", "", None))[2]
    if r == "every":
        try:
            return max(0.2 if k == "animation" else 3, float(w.get("every") or (1 if k == "animation" else 30)))
        except (TypeError, ValueError):
            return 1 if k == "animation" else 30
    if r == "slow":
        return None                                # command / web / ai: fetched in a thread by the tile
    return r


def slow_every(w):
    k = w.get("kind")
    try:
        e = int(float(w.get("every") or 0))
    except (TypeError, ValueError):
        e = 0
    return {"command": max(10, e or 60), "web": max(300, e or 600), "ai": max(1800, e or 3600)}.get(k, 60)


# ------------------------------------------------------------------ pieces
def _parse_date(s):
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d", "%d/%m/%Y %H:%M", "%d/%m/%Y"):
        try:
            return datetime.datetime.strptime(s.strip(), fmt)
        except ValueError:
            continue
    return None


def _countdown(target, now):
    t = _parse_date(target)
    if t is None:
        return "date? use YYYY-MM-DD"
    d = t - now
    if d.total_seconds() <= 0:
        return "now!"
    days, rem = d.days, d.seconds
    return f"{days}d {rem // 3600}h {rem % 3600 // 60}m"


def calendar_events(text, today):
    """Your dates, one per line, written any usual way ('21 Mar Dentist', '2027-01-14 Dentist', '03-21 Birthday').
    Without a year it repeats every year. Returns {date: [notes]} for this year and next."""
    from armstrong.core import events
    out = {}
    for line in (text or "").splitlines():
        p = events.parse_day(line)
        if not p:
            continue
        mo, d, y, note = p
        for yy in ([y] if y else [today.year, today.year + 1]):
            try:
                out.setdefault(datetime.date(yy, mo, d), []).append(note or "event")
            except ValueError:
                pass
    return out


def _calendar(w, t, today):
    ev = calendar_events(w.get("content", ""), today)
    cal = _cal.Calendar(firstweekday=0)
    lines = [Text(today.strftime("%B %Y").center(20), style=f"bold {t['secondary']}"), Text("Mo Tu We Th Fr Sa Su", style=t["dim"])]
    for week in cal.monthdatescalendar(today.year, today.month):
        ln = Text()
        for i, d in enumerate(week):
            if i:
                ln.append(" ")
            s = f"{d.day:>2}"
            if d.month != today.month:
                ln.append("  ")
            elif d == today:
                ln.append(s, style=f"reverse bold {t['primary']}")
            elif d in ev:
                ln.append(s, style=f"bold underline {t['secondary']}")
            else:
                ln.append(s, style=t["primary"])
        lines.append(ln)
    soon = sorted((d, n) for d, notes in ev.items() for n in notes if today <= d <= today + datetime.timedelta(days=60))[:3]
    for d, n in soon:
        when = "today" if d == today else ("tomorrow" if d == today + datetime.timedelta(days=1) else d.strftime("%a %d %b"))
        lines.append(Text(f"{when}: {n}"[:28], style=t["secondary"]))
    return lines


# a small built-in table so world clocks work on any PC without extra downloads (zone, standard offset in hours, DST rule)
CITIES = {
    "london": (0, "eu"), "dublin": (0, "eu"), "lisbon": (0, "eu"), "reykjavik": (0, None), "uk": (0, "eu"),
    "paris": (1, "eu"), "berlin": (1, "eu"), "madrid": (1, "eu"), "rome": (1, "eu"), "amsterdam": (1, "eu"),
    "brussels": (1, "eu"), "stockholm": (1, "eu"), "oslo": (1, "eu"), "warsaw": (1, "eu"), "prague": (1, "eu"),
    "vienna": (1, "eu"), "zurich": (1, "eu"), "copenhagen": (1, "eu"), "athens": (2, "eu"), "helsinki": (2, "eu"),
    "kyiv": (2, "eu"), "cairo": (2, None), "johannesburg": (2, None), "istanbul": (3, None), "moscow": (3, None),
    "dubai": (4, None), "karachi": (5, None), "delhi": (5.5, None), "mumbai": (5.5, None), "india": (5.5, None),
    "dhaka": (6, None), "bangkok": (7, None), "jakarta": (7, None), "beijing": (8, None), "shanghai": (8, None),
    "hong kong": (8, None), "singapore": (8, None), "perth": (8, None), "manila": (8, None), "tokyo": (9, None),
    "seoul": (9, None), "sydney": (10, "au"), "melbourne": (10, "au"), "brisbane": (10, None), "auckland": (12, "nz"),
    "honolulu": (-10, None), "anchorage": (-9, "us"), "los angeles": (-8, "us"), "vancouver": (-8, "us"),
    "seattle": (-8, "us"), "san francisco": (-8, "us"), "denver": (-7, "us"), "phoenix": (-7, None),
    "chicago": (-6, "us"), "dallas": (-6, "us"), "mexico city": (-6, None), "new york": (-5, "us"),
    "toronto": (-5, "us"), "miami": (-5, "us"), "boston": (-5, "us"), "washington": (-5, "us"), "montreal": (-5, "us"),
    "sao paulo": (-3, None), "são paulo": (-3, None), "buenos aires": (-3, None), "utc": (0, None), "gmt": (0, None),
}


def _nth_sunday(y, m, n):
    """n-th Sunday of a month (n = -1 for the last one)."""
    days = [d for d in _cal.Calendar().itermonthdates(y, m) if d.month == m and d.weekday() == 6]
    return days[n] if n < 0 else days[n - 1]


def _dst(rule, utc):
    y = utc.year
    if rule == "eu":           # last Sunday of March 01:00 UTC to last Sunday of October 01:00 UTC
        a = datetime.datetime.combine(_nth_sunday(y, 3, -1), datetime.time(1))
        b = datetime.datetime.combine(_nth_sunday(y, 10, -1), datetime.time(1))
        return a <= utc < b
    if rule == "us":           # 2nd Sunday of March to 1st Sunday of November (about 2am local; close enough for a clock)
        return _nth_sunday(y, 3, 2) <= utc.date() < _nth_sunday(y, 11, 1)
    if rule == "au":           # southern summer: 1st Sunday of October to 1st Sunday of April
        return not (_nth_sunday(y, 4, 1) <= utc.date() < _nth_sunday(y, 10, 1))
    if rule == "nz":           # last Sunday of September to 1st Sunday of April
        return not (_nth_sunday(y, 4, 1) <= utc.date() < _nth_sunday(y, 9, -1))
    return False


def place_time(place, utc):
    """(name, datetime) for a city, an IANA time zone or 'UTC+5:30', or None if it isn't understood."""
    p = place.strip()
    if not p:
        return None
    m = re.fullmatch(r"(?i)(?:utc|gmt)\s*([+-])\s*(\d{1,2})(?::?(\d{2}))?", p)
    if m:
        sign = 1 if m.group(1) == "+" else -1
        off = sign * (int(m.group(2)) + int(m.group(3) or 0) / 60)
        return p.upper().replace(" ", ""), utc + datetime.timedelta(hours=off)
    c = CITIES.get(p.lower())
    if c:
        off = c[0] + (1 if c[1] and _dst(c[1], utc) else 0)
        return p.title(), utc + datetime.timedelta(hours=off)
    if "/" in p:
        try:
            from zoneinfo import ZoneInfo
            z = ZoneInfo(p)
            return p.split("/")[-1].replace("_", " "), utc.replace(tzinfo=datetime.timezone.utc).astimezone(z).replace(tzinfo=None)
        except Exception:
            return None
    return None


def _progress(spec, now, t):
    s = (spec or "year").strip().lower()
    if s in ("day", "today"):
        a = now.replace(hour=0, minute=0, second=0, microsecond=0)
        b, name = a + datetime.timedelta(days=1), "Today"
    elif s == "week":
        a = (now - datetime.timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
        b, name = a + datetime.timedelta(days=7), "This week"
    elif s == "month":
        a = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        b = (a + datetime.timedelta(days=32)).replace(day=1)
        name = now.strftime("%B")
    elif s == "year":
        a = now.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
        b, name = a.replace(year=a.year + 1), str(now.year)
    else:
        parts = re.split(r"\s+(?:to|-|until)\s+", spec.strip(), maxsplit=1)
        a, b = (_parse_date(parts[0]), _parse_date(parts[1])) if len(parts) == 2 else (None, None)
        if not a or not b or b <= a:
            return [Text("type: day, week, month, year", style=t["dim"]), Text("or 2027-01-05 to 2027-03-28", style=t["dim"])]
        name = ""
    f = max(0.0, min(1.0, (now - a).total_seconds() / (b - a).total_seconds()))
    n = 20
    full = round(f * n)
    bar = Text()
    bar.append("█" * full, style=t["primary"])
    bar.append("░" * (n - full), style=t["dim"])
    bar.append(f" {f * 100:4.1f}%", style=t["secondary"])
    return ([Text(name, style=t["secondary"])] if name else []) + [bar]


def big_text(text, font="small", width=60):
    try:
        import pyfiglet
        out = pyfiglet.figlet_format(text or " ", font=font or "small", width=max(20, width)).rstrip("\n").splitlines()
        while out and not out[-1].strip():
            out.pop()
        return out or [text]
    except Exception:
        return [text]


def make_picture(path_or_bytes, cols=30, rows=10, mode="ascii"):
    """Turn a picture into text art once, when the widget is made, so the widget doesn't need the file afterwards.
    Returns rich markup (keeps colours) or raises ValueError with a friendly reason."""
    from armstrong.services import picture
    if not picture.available():
        raise ValueError("Pictures need the Pillow library (it comes with ARMSTRONG; try reinstalling).")
    data = path_or_bytes
    if isinstance(path_or_bytes, str):
        p = path_or_bytes.strip().strip('"')
        try:
            with open(p, "rb") as f:
                data = f.read()
        except OSError:
            raise ValueError("I couldn't open that file. Check the path, or use BROWSE.")
    t = themes.current()
    txt = picture.to_text(data, int(cols), mode, t["primary"], t["background"], max_rows=min(MAX_ROWS, int(rows)))
    if txt is None:
        raise ValueError("That doesn't look like a picture I can use (it needs to be at least 40 x 40 pixels).")
    return txt.markup


# ------------------------------------------------------------------ drawing
def body(w, now=None, tick=0):
    """The widget's content as a list of rich Text lines (no title or frame)."""
    t = themes.current()
    col = w.get("color") or t["primary"]
    now = now or datetime.datetime.now()
    k, c = w.get("kind"), w.get("content", "") or ""

    def plain(s):
        return [Text(l, style=col) for l in str(s).split("\n")]

    if k == "text":
        return plain(c)
    if k == "art":
        return [Text(l, style=col) for l in art.clean(c)]
    if k == "bigtext":
        return [Text(l, style=col) for l in big_text(c, w.get("font", "small"), int(w.get("size") or 60))]
    if k == "picture":
        try:
            pic = Text.from_markup(w.get("picture", ""))
        except Exception:
            pic = Text("(picture damaged: make it again)")
        lines = pic.split("\n")
        if not w.get("picture_color"):            # ascii pictures follow the widget colour / theme
            for ln in lines:
                ln.stylize(col)
        return list(lines) or [Text("(no picture yet)", style=t["dim"])]
    if k == "animation":
        frames = [f.strip("\n") for f in re.split(r"(?m)^\s*-{3,}\s*$", c) if f.strip()]
        if not frames:
            return plain("(no frames)")
        return [Text(l, style=col) for l in frames[tick % len(frames)].split("\n")]
    if k == "quotes":
        lines = [l.strip() for l in c.splitlines() if l.strip()]
        if not lines:
            return plain("(add some lines)")
        return wrap_text(lines[tick % len(lines)], int(w.get("size") or 36), col)
    if k == "calendar":
        return _calendar(w, t, now.date())
    if k == "clock":
        try:
            return plain(now.strftime(c.strip() or "%H:%M:%S"))
        except Exception:
            return plain("bad format")
    if k == "worldclock":
        utc = datetime.datetime.utcnow()
        out = []
        places = [l for l in c.splitlines() if l.strip()] or ["London", "New York", "Tokyo"]
        found = [place_time(p, utc) or (p.strip(), None) for p in places[:8]]
        wid = max(cell_len(n) for n, _ in found)
        for name, tm in found:
            ln = Text(name.ljust(wid) + "  ", style=t["secondary"])
            ln.append(tm.strftime("%H:%M %a") if tm else "?  (unknown place)", style=col if tm else t["dim"])
            out.append(ln)
        return out
    if k == "countdown":
        return plain(_countdown(c, now))
    if k == "progress":
        return _progress(c, now, t)
    if k == "system":
        pct, total = P.memory()
        du = shutil.disk_usage("/" if not P.WIN else "C:\\")
        return plain(f"RAM {pct}% of {total:.0f} GB\nDisk {round(100 * du.used / du.total)}% used\nUp {P.uptime_text()}")
    return plain(w.get("_last", "..."))


def wrap_text(s, width, style):
    import textwrap
    return [Text(l, style=style) for l in textwrap.wrap(s, max(12, width)) or [""]]


def frame_text(lines, style, color, pad=1):
    """Draw one of the frames round rich Text lines (keeps their colours)."""
    chars = art.FRAMES.get(style)
    if not chars or not lines:
        return list(lines)
    tl, top, tr, left, bl, bot, br, right = chars
    w = max(l.cell_len for l in lines) + pad * 2
    out = [Text(tl + top * w + tr, style=color)]
    for l in lines:
        ln = Text(left + " " * pad, style=color)
        ln.append_text(l)
        ln.append(" " * (w - pad - l.cell_len) + right, style=color)
        out.append(ln)
    out.append(Text(bl + bot * w + br, style=color))
    return out


def render(w, now=None, tick=0, max_width=None):
    """Everything the widget shows (title, content, frame) as one rich Text."""
    t = themes.current()
    col = w.get("color") or t["primary"]
    lines = body(w, now, tick)
    if w.get("title"):
        lines = [Text(w["title"].upper(), style=f"bold {t['secondary']}")] + lines
    lines = lines[:MAX_ROWS]
    if max_width:
        room = max(8, max_width - (4 if w.get("frame", "none") != "none" else 0))
        lines = [l if l.cell_len <= room else Text(set_cell_size(l.plain, room - 1) + "…", style=col) for l in lines]
    lines = frame_text(lines, w.get("frame", "none"), w.get("frame_color") or col)
    return Text("\n").join(lines) if lines else Text("")


def refresh_slow(w):
    """Command, web and AI widgets: fetch new text (called in a thread)."""
    k, c = w.get("kind"), w.get("content", "")
    try:
        if k == "command":
            r = P.run_hidden(c, shell=True, capture_output=True, text=True, timeout=20)
            out = (r.stdout or r.stderr or "").strip()
        elif k == "web":
            from armstrong.services import web
            out = web.page_text(c, 600).strip()
        elif k == "ai":
            out = ai_text(c)
        else:
            return
    except Exception as e:
        out = f"error: {e}"
    width = int(w.get("size") or w.get("width") or 40)
    lines = []
    for l in out.splitlines():
        lines += [x.plain for x in wrap_text(l, width, "")] if k == "ai" else [l[:width]]
    w["_last"] = "\n".join(lines[: int(w.get("lines", 6))]) or "(no output)"


def _ask(prompt, num_predict=200, temperature=0.8):
    from armstrong.services import ai
    from armstrong.services import brain
    model = store.get("model")
    if not model and not brain.active():
        raise RuntimeError("no AI model chosen (Settings > AI model)")
    parts = []
    ai.stream_chat(model, [{"role": "user", "content": prompt}], parts.append,
                   options={"temperature": temperature, "num_predict": num_predict})
    return "".join(parts).strip()


def ai_text(what):
    return _ask(f"Write {what}. Reply with only the text itself, at most 3 short lines, no quotes around it, no preamble.")


def ai_design(description):
    """Ask the AI to design a widget from a plain description. Returns a widget dict (not yet saved)."""
    kinds = {k: v[1] for k, v in KINDS.items() if k not in ("command", "picture")}
    prompt = ("Design a small widget for a retro terminal dashboard. The user asked for: " + json.dumps(description) + "\n"
              "Choose ONE kind from this list (kind: what goes in content):\n" +
              "\n".join(f"- {k}: {h}" for k, h in kinds.items()) +
              "\nFor art or animation, draw the ASCII art yourself in content (max 12 lines, max 30 characters wide). "
              "For a calendar with no dates given, leave content empty. For quotes, write 5-8 lines yourself.\n"
              'Reply with ONLY JSON like {"kind": "...", "title": "...", "content": "...", "frame": "rounded"}. '
              "frame is one of: " + ", ".join(FRAMES) + ".")
    raw = _ask(prompt, num_predict=700, temperature=0.5)
    m = re.search(r"\{.*\}", raw, re.S)
    if not m:
        raise RuntimeError("the AI didn't send a widget back; try describing it differently")
    try:
        d = json.loads(m.group(0))
    except ValueError:
        raise RuntimeError("the AI's answer wasn't readable; try again")
    kind = d.get("kind") if d.get("kind") in kinds else "text"
    w = {"kind": kind, "title": str(d.get("title", ""))[:40], "content": str(d.get("content", ""))[:4000],
         "frame": d.get("frame") if d.get("frame") in FRAMES else "rounded", "every": 30 if kind == "quotes" else (1 if kind == "animation" else 60)}
    return w


# ------------------------------------------------------------------ sharing
PRIVATE_KEYS = ("id", "_last", "source")


def share_code(w):
    """A code someone else can paste into their ARMSTRONG to get the same widget. File paths are left out."""
    d = {k: v for k, v in w.items() if k not in PRIVATE_KEYS}
    raw = zlib.compress(json.dumps(d, separators=(",", ":")).encode(), 9)
    return SHARE_PREFIX + base64.urlsafe_b64encode(raw).decode().rstrip("=")


def from_code(code):
    """Read a share code. Returns the widget dict (not yet saved) or raises ValueError."""
    s = "".join((code or "").split())
    if not s.startswith(SHARE_PREFIX):
        raise ValueError("That isn't a widget code (they start with ARMW1:).")
    b = s[len(SHARE_PREFIX):]
    try:
        d = json.loads(zlib.decompress(base64.urlsafe_b64decode(b + "=" * (-len(b) % 4)), bufsize=1 << 16)[: 1 << 20])
    except Exception:
        raise ValueError("That code is damaged or incomplete. Copy it again.")
    if not isinstance(d, dict) or d.get("kind") not in KINDS:
        raise ValueError("That code is for a widget this version doesn't know.")
    clean = {k: v for k, v in d.items() if k not in PRIVATE_KEYS and isinstance(v, (str, int, float, bool))}
    for k in ("title", "content", "picture"):
        if k in clean:
            clean[k] = str(clean[k])[: 40 if k == "title" else 20000]
    return clean


def risky(w):
    """Widgets that run something on this PC: ask before adding one from someone else."""
    return w.get("kind") == "command"
