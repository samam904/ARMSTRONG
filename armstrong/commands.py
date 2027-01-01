"""Typed commands. Only the first word counts, and capitals don't matter. Anything that isn't a command goes to the AI.
After a numbered list, typing just the number picks that item."""
import re
import time

from armstrong.core import platform as P
from armstrong.core import store

HELP = [
    ("MUSIC", [
        ("song <words>", "search for a song, e.g. 'song beat it'. Results 1-10; type a number to play it"),
        ("play [song]", "resume playback, or play a song straight away"),
        ("pause", "pause"),
        ("skip / back", "next / previous song"),
        ("shuffle", "turn shuffle on or off"),
        ("queue", "show what's coming up; type a number to jump to it (the rest keeps playing after)"),
        ("playlist", "list your playlists, numbered"),
        ("playlist <number|name>", "shuffle-play that playlist"),
        ("playlist <number> songs", "list its songs; type a number to start from that song (the rest shuffles after)"),
        ("add to playlist <n>", "add the song that's playing to playlist n"),
        ("add song <words> to playlist <n>", "add a specific song"),
        ("remove <words> from playlist <n>", "remove a song from playlist n"),
        ("recent", "recently played songs"),
        ("vol <0-100> / vol up / vol down", "volume"),
    ]),
    ("WEB, MAIL, GAMES", [
        ("search <words>", "AI overview + top 5 results. Arrow keys + Enter open a page; [< BACK] or Esc returns ('web' works too)"),
        ("open <address>", "open a web page in the page viewer (or a file in its app)"),
        ("sources <n> <topic> [2008-2012]", "find n articles on a topic and check when each was published, e.g. 'sources 3 how to make pizza 2008-2012'. Type a number to open one"),
        ("mailbox", "all your email accounts: arrow keys + Enter to read, / to search, Esc to leave"),
        ("mail", "your newest emails from every account; type a number to read one"),
        ("unread", "only the emails you haven't read"),
        ("mail search <words>", "find emails containing those words"),
        ("read <number>", "read an email from the last list"),
        ("games", "your installed Steam games; type a number to launch"),
        ("play game <name> / launch <name>", "start a Steam game: full name or short (mw2, gta5, cs2)"),
        ("game nick <short> <game>", "give a game your own short name (game nicks lists them)"),
        ("patch notes", "what changed in each version"),
        ("widget <description>", "ARMSTRONG makes a widget for your main screen, e.g. 'widget a calendar'"),
        ("widgets", "list the widgets you've made"),
        ("music show / music hide", "bring the music app's window back, or tuck it away (it keeps playing)"),
        ("model / model fast", "which AI you're using / switch to its faster version"),
        ("remember <something>", "save a memory, e.g. remember my sister is called Amy"),
        ("memories", "everything ARMSTRONG remembers about you"),
        ("forget <words or number>", "delete one memory ('forget everything' wipes them all)"),
        ("image <description>", "draw a picture (needs a Stable Diffusion server)"),
    ]),
    ("HOME", [
        ("home", "the HOME panel: every device by room. Arrow keys, Enter = on/off, left/right = dimmer, W/C = warmer/cooler"),
        ("devices", "list your devices, numbered (type a number to switch one)"),
        ("on <device|room> / off <device|room>", "e.g. 'on lamp', 'off bedroom', 'on lamp 40%'; 'off all' for everything"),
        ("dim <device> <0-100>", "set the brightness, e.g. 'dim lamp 30'"),
        ("warm <device> / cool <device>", "warmer or cooler white (lights that support it)"),
        ("scene <name> / scenes", "start a scene from your hub / list them"),
    ]),
    ("TOOLS", [
        ("timer <time> [label]", "e.g. 'timer 10m tea' or 'timer 90s'; you get an alert when it's done"),
        ("note <text> / notes", "save a private note / list your notes"),
        ("note delete <number>", "delete a note"),
        ("calc <sum>", "e.g. 'calc 15% of 240' or 'calc (3+4)*2.5'"),
        ("time / weather", "the time and date / the weather"),
    ]),
    ("APP", [
        ("settings", "open settings (also the [SETTINGS] button)"),
        ("arrange", "move the widgets at the top of the screen (drag them; ENTER when done)"),
        ("widgets", "show/hide widgets or make your own"),
        ("theme <name> / themes", "switch colour theme / list themes"),
        ("viz on / viz off", "switch the audio visualizer on or off"),
        ("name <new name>", "rename your assistant"),
        ("status", "memory, disk, GPU and uptime"),
        ("update", "install the newest version from GitHub and restart ('update check' only checks)"),
        ("desktop", "get the desktop app (a proper window, same settings and memories), or open it if you have it"),
        ("engine / engine setup", "ARMSTRONG's own AI engine: no Ollama, a small model for instant replies plus the 9B ('engine ollama' switches back)"),
        ("engine folder <folder>", "keep the engine's files (about 7 GB) somewhere else, e.g. engine folder D:\\ARMSTRONG"),
        ("clear", "clear the chat"),
        ("(click a code block)", "copies it; select text and press Ctrl+C to copy, Ctrl+V to paste"),
        ("help", "this list"),
        ("quit", "close ARMSTRONG"),
    ]),
]


def _safe_eval(expr):
    import ast
    import operator as op
    ops = {ast.Add: op.add, ast.Sub: op.sub, ast.Mult: op.mul, ast.Div: op.truediv, ast.FloorDiv: op.floordiv, ast.Mod: op.mod,
           ast.Pow: op.pow, ast.USub: op.neg, ast.UAdd: op.pos}

    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in ops:
            a, b = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Pow) and (abs(b) > 100 or abs(a) > 1e6):
                raise ValueError("too big")
            return ops[type(n.op)](a, b)
        if isinstance(n, ast.UnaryOp) and type(n.op) in ops:
            return ops[type(n.op)](ev(n.operand))
        raise ValueError("not allowed")

    return ev(ast.parse(expr.strip(), mode="eval"))


class Reply:
    def __init__(self, text="", items=None, title="", action=None, arg=None, grid=False):
        self.text, self.items, self.title, self.action, self.arg = text, items, title, action, arg
        self.grid = grid            # show the items as a grid of columns (playlists, games) instead of one long list

    def __repr__(self):
        return f"Reply({self.title or self.text[:40]!r}, items={len(self.items or [])}, action={self.action})"


def format_sources(inside, others, y1=None, y2=None):
    """Text for the AI (and the 'sources' command): only real, checked sources."""
    span = f" from {y1}-{y2}" if y1 and y2 and y1 != y2 else (f" from {y1}" if y1 else "")
    out = []
    if inside:
        out.append(f"Sources found{span} (publication dates checked on each page):")
        out += [f"{i}. {s['title']} ({s['date'] or 'date not shown'}) {s['url']}\n   {s['excerpt']}" for i, s in enumerate(inside, 1)]
    elif y1:
        out.append(f"No pages with a checked date{span} turned up. Say so honestly.")
    if others and y1:
        out.append("Other relevant pages (outside those years or undated):")
        out += [f"- {s['title']} ({s['date'] or 'no date'}) {s['url']}" for s in others]
    return "\n".join(out) or "Nothing found."


def help_table():
    """The command list as two clean columns: commands on the left, descriptions wrapping on the right."""
    from rich.console import Group
    from rich.table import Table
    from rich.text import Text
    from armstrong.core import themes
    t = themes.current()
    width = min(30, max(len(cmd) for _, rows in HELP for cmd, _ in rows))   # long commands wrap in their own column
    parts = []
    for i, (section, rows) in enumerate(HELP):
        parts.append(Text(("\n" if i else "") + section, style=f"bold {t['secondary']}"))
        tab = Table(box=None, show_header=False, show_edge=False, padding=(0, 1, 0, 2), expand=True)
        tab.add_column(width=width, overflow="fold", style=t["secondary"])
        tab.add_column(width=1, style=t["dim"])
        tab.add_column(ratio=1, overflow="fold", style=t["primary"])
        for cmd, desc in rows:
            left = Text(cmd)                        # Text: square brackets like [song] stay as typed
            if len(cmd) < width - 1:                # dotted leader so the eye follows the row across
                left.append(" " + "." * (width - len(cmd) - 1), style=t["dim"])
            tab.add_row(left, Text("-"), Text(desc))   # wrapped lines stay lined up under the description
        parts.append(tab)
    return Group(*parts)


def help_text():
    out = []
    for section, rows in HELP:
        out.append(section)
        out += [f"  {cmd:<34} {desc}" for cmd, desc in rows]
        out.append("")
    return "\n".join(out).rstrip()


ADD_RE = re.compile(r"^add(?:\s+song)?(?:\s+(?P<song>.+?))?\s+to\s+(?:the\s+)?playlist\s+(?P<pl>.+)$", re.I)
REMOVE_RE = re.compile(r"^remove(?:\s+song)?\s+(?P<song>.+?)\s+from\s+(?:the\s+)?playlist\s+(?P<pl>.+)$", re.I)
WORDS = {"sources", "articles", "dim", "warm", "cool", "cold", "scene", "scenes", "search", "google", "mailbox", "inbox", "unread", "read", "launch", "timer", "note", "notes", "calc", "time", "weather", "arrange", "layout", "widgets", "theme", "themes", "viz", "help", "settings", "song", "songs", "web", "play", "pause", "stop", "skip", "next", "back", "previous", "prev", "shuffle", "queue",
         "playlist", "playlists", "add", "remove", "recent", "vol", "volume", "open", "mail", "email", "games", "game", "steam", "image",
         "home", "devices", "on", "off", "toggle", "name", "status", "update", "clear", "cls", "quit", "exit", "remember", "memories", "memory", "forget", "patch", "patchnotes", "changelog", "changes", "model", "y", "n", "yes", "no", "music", "widget", "widgets", "desktop", "engine"}


class Commands:
    """`music` is a music provider (see services.music). The other services are imported lazily to keep start-up light."""

    def __init__(self, music_fn):
        self.music = music_fn
        self.pending = None  # {"kind", "items", ...}

    @staticmethod
    def is_command(text):
        t = text.strip()
        if not t:
            return False
        first = t.split()[0].lower()
        return first in WORDS or t.isdigit()

    # ------------------------------------------------------------ helpers
    def _list(self, kind, items, title, fmt, extra=None, empty="Nothing to show.", grid=False):
        if not items:
            self.pending = None
            return Reply(empty)
        self.pending = {"kind": kind, "items": items, **(extra or {})}
        return Reply(title=title, items=[fmt(x) for x in items], grid=grid)

    @staticmethod
    def _track(t):
        return f"{t['title']} - {t['artist']}"

    def _playlist(self, ref):
        from armstrong.services.music import last_order
        pls = last_order(self.music())          # the same numbers as the list you were shown
        ref = str(ref).strip()
        if ref.isdigit():
            i = int(ref)
            if 1 <= i <= len(pls):
                return pls[i - 1]
            raise RuntimeError(f"There's no playlist {i}. Type 'playlist' to see the numbers.")
        low = ref.lower()
        hit = next((p for p in pls if p["name"].lower() == low), None) or next((p for p in pls if low in p["name"].lower()), None)
        if not hit:
            raise RuntimeError("I can't find that playlist. Type 'playlist' to see them numbered.")
        return hit

    # ------------------------------------------------------------ entry point
    def handle(self, text):
        t = text.strip()
        try:
            if t.isdigit():
                return self._pick(int(t))
            first, _, rest = t.partition(" ")
            first, rest = first.lower(), rest.strip()
            fn = getattr(self, "c_" + {"songs": "song", "next": "skip", "previous": "back", "prev": "back", "stop": "pause", "playlists": "playlist",
                                        "volume": "vol", "email": "mail", "steam": "game", "launch": "game", "cold": "cool", "scenes": "scene", "articles": "sources", "exit": "quit", "cls": "clear",
                                        "layout": "arrange", "search": "web", "google": "web", "inbox": "mailbox", "memory": "memories"}.get(first, first), None)
            if fn is None:
                return None
            return fn(rest, t)
        except RuntimeError as e:
            return Reply(str(e))
        except Exception as e:  # network trouble and the like: say so, never crash
            return Reply(f"That didn't work: {e}")

    def _pick(self, n):
        p = self.pending
        if not p:
            return Reply("Nothing to pick from. Search first, e.g. 'song beat it'.")
        items = p["items"]
        if not 1 <= n <= len(items):
            return Reply(f"Pick a number from 1 to {len(items)}.")
        x, kind, m = items[n - 1], p["kind"], self.music()
        if kind == "songs":
            ok = m.play_track(x)
            return Reply(f"Now playing {self._track(x)}." if ok else "The music app didn't start that song.")
        if kind == "plsongs":
            ok = m.play_from_playlist(p["playlist"], x)
            return Reply(f"Playing {self._track(x)}, then the rest of {p['playlist']['name']} shuffled." if ok else "The music app didn't start that song.")
        if kind == "queue":
            m.jump_queue(n - 1)
            return Reply(f"Jumped to {self._track(x)}. The rest of the queue plays after it.")
        if kind == "playlists":
            ok = m.play_playlist(x)
            return Reply(f"Shuffling {x['name']}." if ok else "The music app didn't start the playlist.")
        if kind == "web":
            return Reply(f"Opening {x['title']}", action="open_url", arg=x["url"])
        if kind == "games":
            from armstrong.services import steam
            return Reply(steam.launch(x))
        if kind == "memories":
            return Reply(f"Memory {n}: {x['text']}  (type 'forget {n}' to delete it)")
        if kind == "mail":
            from armstrong.services import mail
            e = mail.read(x.get("key") or x["uid"])
            return Reply(title=e["subject"] or "(no subject)", text=f"From: {e['from']}\nDate: {e['date']}\n\n{e['body']}")
        if kind == "devices":
            from armstrong.services import home
            return Reply(home.control("id:" + x["id"], "on" if x["type"] == "scene" else "toggle"))
        return Reply("Can't pick that.")

    # ------------------------------------------------------------ music
    def c_song(self, rest, _):
        q = re.sub(r"^(search(\s+for)?|find|for)\s+", "", rest, flags=re.I).strip()
        if not q:
            return Reply("Say what to search for, e.g. 'song beat it'.")
        res = self.music().search(q, 10)
        return self._list("songs", res, f"Songs for '{q}' - type a number to play", self._track, empty=f"No songs found for '{q}'.")

    def c_play(self, rest, _):
        if rest.lower().startswith("game "):
            return self.c_game(rest[5:].strip(), _)
        m = self.music()
        if not rest:
            m.transport("play")
            return Reply("Playing.")
        res = m.search(rest, 10)
        if not res:
            return Reply(f"No songs found for '{rest}'.")
        ok = m.play_track(res[0])
        self.pending = {"kind": "songs", "items": res}
        return Reply(f"Now playing {self._track(res[0])}. (Type 2-{len(res)} for another match.)" if ok else "The music app didn't start that song.")

    def c_pause(self, rest, _):
        self.music().transport("pause")
        return Reply("Paused.")

    def c_skip(self, rest, _):
        self.music().transport("next")
        return Reply("Skipped.")

    def c_back(self, rest, _):
        self.music().transport("previous")
        return Reply("Back one song.")

    def c_shuffle(self, rest, _):
        self.music().transport("shuffle")
        return Reply("Shuffle toggled.")

    def c_queue(self, rest, _):
        return self._list("queue", self.music().queue()[:50], "Up next - type a number to jump to it", self._track, empty="The queue is empty.")

    def c_playlist(self, rest, _):
        m = self.music()
        if not rest or rest.lower() in ("refresh", "list"):
            from armstrong.services.music import ordered_playlists
            pls = ordered_playlists(m, refresh=rest.lower() == "refresh")
            return self._list("playlists", pls, "Playlists, most recent first - type a number to play",
                              lambda p: p["name"], empty="No playlists found. Check Settings > Music.", grid=True)
        mm = re.match(r"^(.*?)\s+(songs|tracks|list)$", rest, re.I)
        if mm:
            pl = self._playlist(mm.group(1))
            return self._list("plsongs", m.playlist_tracks(pl), f"{pl['name']} - type a number to start from that song", self._track,
                              extra={"playlist": pl}, empty="That playlist looks empty.")
        pl = self._playlist(rest)
        ok = m.play_playlist(pl)
        return Reply(f"Shuffling {pl['name']}." if ok else "The music app didn't start the playlist.")

    def c_add(self, rest, full):
        mm = ADD_RE.match(full)
        if not mm:
            return Reply("Try 'add to playlist 1' (adds what's playing) or 'add song beat it to playlist 1'.")
        m, pl = self.music(), self._playlist(mm.group("pl"))
        if mm.group("song"):
            res = m.search(mm.group("song"), 1)
            if not res:
                return Reply(f"No song found for '{mm.group('song')}'.")
            t = res[0]
        else:
            t = m.now_playing()
            if not t:
                return Reply("Nothing is playing. Say which song: 'add song beat it to playlist 1'.")
        if any(str(x["id"]) == str(t["id"]) for x in m.playlist_tracks(pl)):
            return Reply(f"{self._track(t)} is already in {pl['name']}.")
        note = m.add_to_playlist(pl, t)
        return Reply(f"Added {self._track(t)} to {pl['name']}. {note}")

    def c_remove(self, rest, full):
        mm = REMOVE_RE.match(full)
        if not mm:
            return Reply("Try 'remove beat it from playlist 1'.")
        m, pl = self.music(), self._playlist(mm.group("pl"))
        tracks, q = m.playlist_tracks(pl), mm.group("song").strip()
        if q.isdigit() and self.pending and self.pending.get("kind") == "plsongs" and 1 <= int(q) <= len(self.pending["items"]):
            hit = self.pending["items"][int(q) - 1]
        else:
            low = q.lower()
            hit = next((x for x in tracks if x["title"].lower() == low), None) or next((x for x in tracks if low in self._track(x).lower()), None)
        if not hit:
            return Reply(f"'{q}' isn't in {pl['name']}.")
        note = m.remove_from_playlist(pl, hit)
        return Reply(f"Removed {self._track(hit)} from {pl['name']}. {note}")

    def c_recent(self, rest, _):
        return self._list("songs", self.music().recent()[:20], "Recently played - type a number to play", self._track, empty="Nothing played yet.")

    def c_vol(self, rest, _):
        m = self.music()
        cur = m.volume()
        if not rest:
            return Reply(f"Volume is {cur}%." if cur is not None else "I can't read the volume right now.")
        if rest.lower() in ("up", "+"):
            new = (cur or 50) + 10
        elif rest.lower() in ("down", "-"):
            new = (cur or 50) - 10
        elif rest.rstrip("%").isdigit():
            new = int(rest.rstrip("%"))
        else:
            return Reply("Use 'vol 40', 'vol up' or 'vol down'.")
        return Reply(f"Volume {m.set_volume(new)}%.")

    # ------------------------------------------------------------ web, mail, games, image
    def c_web(self, rest, _):
        if not rest:
            return Reply("Say what to search for, e.g. 'search how to make a pizza'.")
        return Reply("", action="web_search", arg=rest)

    def c_sources(self, rest, _):
        mm = re.match(r"^(?:(\d{1,2})\s+)?(.*?)(?:\s+(?:from\s+|between\s+|in\s+)?((?:19|20)\d{2})(?:\s*(?:-|to|and|until)\s*((?:19|20)\d{2}))?)?\s*$", rest, re.I)
        if not rest or not mm or not mm.group(2).strip():
            return Reply("Say what to find, e.g. 'sources 3 how to make pizza 2008-2012'.")
        from armstrong.services import web
        n, topic, y1, y2 = int(mm.group(1) or 3), mm.group(2).strip(), mm.group(3), mm.group(4) or mm.group(3)
        inside, others = web.research(topic, max(1, min(10, n)), y1, y2)
        found = inside + (others if not inside else [])
        span = f" from {y1}-{y2}" if y1 and y1 != y2 else (f" from {y1}" if y1 else "")
        title = (f"{len(inside)} sources{span} on '{topic}' (dates checked) - type a number to open" if inside or not y1 else
                 f"No pages{span} with a checked date on '{topic}'. Closest matches - type a number to open")
        return self._list("web", found, title, lambda s: f"{s['title'][:70]}  ({s['date'] or 'no date'})\n      {s['url']}",
                          empty="Nothing found.")

    def c_open(self, rest, _):
        if not rest:
            return Reply("Say what to open: a web address or a file.")
        if re.match(r"^(https?://|www\.)|^[\w-]+(\.[\w-]+)+(/.*)?$", rest) and " " not in rest:
            from armstrong.services import web
            return Reply("Opening " + rest, action="open_url", arg=web.normalize_url(rest))
        return Reply("Opened." if P.open_external(rest) else "Couldn't open that.")

    def c_mail(self, rest, _):
        from armstrong.services import mail
        if rest.isdigit() and self.pending and self.pending["kind"] == "mail":
            return self._pick(int(rest))
        if rest.lower().startswith("search "):
            q = rest[7:].strip()
            return self._list("mail", mail.inbox(10, search=q), f"Emails mentioning '{q}' - type a number to read",
                              lambda e: f"{'*' if e['unread'] else ' '} {e['from'][:24]:<24}  {e['subject'][:70]}", empty=f"No emails mention '{q}'.")
        msgs = mail.inbox(10)
        return self._list("mail", msgs, "Inbox - type a number to read",
                          lambda e: f"{'*' if e['unread'] else ' '} {e['from'][:24]:<24}  {e['subject'][:70]}", empty="Your inbox is empty.")

    def c_mailbox(self, rest, _):
        from armstrong.services import mail
        if not mail.configured():
            return Reply("No email account is set up yet. Add one in Settings > Mail & games.")
        return Reply("", action="mailbox")

    def c_unread(self, rest, _):
        from armstrong.services import mail
        return self._list("mail", mail.inbox(15, unread_only=True), "Unread emails - type a number to read",
                          lambda e: f"* {e['from'][:24]:<24}  {e['subject'][:70]}", empty="No unread emails.")

    def c_read(self, rest, _):
        if rest.isdigit() and self.pending and self.pending["kind"] == "mail":
            return self._pick(int(rest))
        return Reply("Type 'mail' (or 'unread') first, then 'read 2'.")

    # ------------------------------------------------------------ tools
    def c_timer(self, rest, _):
        mm = re.match(r"^(\d+(?:\.\d+)?)\s*(s|sec|secs|seconds?|m|min|mins|minutes?|h|hr|hrs|hours?|d|days?)?\s*(.*)$", rest, re.I)
        if not mm:
            return Reply("Try 'timer 10m tea', 'timer 90s' or 'timer 1h'.")
        n, unit, label = float(mm.group(1)), (mm.group(2) or "m").lower()[0], mm.group(3).strip()
        secs = int(n * {"s": 1, "m": 60, "h": 3600, "d": 86400}[unit]) + (1 if unit == "d" else 0)
        if not 1 <= secs <= 86400:
            return Reply("Timers can be from 1 second to 24 hours.")
        nice = f"{secs // 3600}h {secs % 3600 // 60}m" if secs >= 3600 else (f"{secs // 60}m {secs % 60}s" if secs >= 60 else f"{secs}s")
        return Reply(f"Timer set for {nice}" + (f" ({label})." if label else "."), action="timer", arg=(secs, label or "Timer"))

    def c_note(self, rest, _):
        notes = store.read_json("notes.json", []) or []
        mm = re.match(r"^(delete|remove|del)\s+(\d+)$", rest, re.I)
        if mm:
            i = int(mm.group(2))
            if not 1 <= i <= len(notes):
                return Reply(f"There's no note {i}.")
            gone = notes.pop(i - 1)
            store.write_json("notes.json", notes)
            return Reply(f"Deleted: {gone['text'][:60]}")
        if not rest:
            return self.c_notes(rest, _)
        import datetime
        notes.append({"text": rest[:2000], "when": datetime.datetime.now().strftime("%d %b %H:%M")})
        store.write_json("notes.json", notes)
        return Reply(f"Saved note {len(notes)}.")

    def c_notes(self, rest, _):
        notes = store.read_json("notes.json", []) or []
        self.pending = None
        if not notes:
            return Reply("No notes yet. Save one with 'note buy milk'.")
        return Reply(title="Your notes", items=[f"{n['text']}   ({n['when']})" for n in notes])

    def c_calc(self, rest, _):
        expr = rest.lower().replace("x", "*").replace("^", "**").replace(",", "")
        expr = re.sub(r"(\d+(?:\.\d+)?)\s*%\s*of\s*", r"(\1/100)*", expr)
        try:
            val = _safe_eval(expr)
        except Exception:
            return Reply("I can only do plain sums here, e.g. 'calc 15% of 240' or 'calc (3+4)*2.5'.")
        out = int(val) if isinstance(val, float) and val.is_integer() and abs(val) < 1e15 else round(val, 10)
        return Reply(f"{rest} = {out}")

    def c_time(self, rest, _):
        import datetime
        return Reply(datetime.datetime.now().strftime("%H:%M, %A %d %B %Y"))

    def c_weather(self, rest, _):
        import urllib.parse, urllib.request
        loc = urllib.parse.quote(rest or store.get("weather_location", ""))
        raw = urllib.request.urlopen(urllib.request.Request(f"https://wttr.in/{loc}?format=%l:+%C,+%t+(feels+%f),+wind+%w,+humidity+%h",
                                                            headers={"User-Agent": "curl"}), timeout=6).read().decode().strip()
        return Reply(raw)

    def c_arrange(self, rest, _):
        return Reply(action="arrange")

    def c_widgets(self, rest, _):
        return Reply(action="settings", arg="widgets")

    def c_themes(self, rest, _):
        from armstrong.core import themes
        self.pending = None
        return Reply(title="Themes - say 'theme <name>'", items=list(themes.all_themes()))

    def c_theme(self, rest, _):
        from armstrong.core import themes
        if not rest:
            return self.c_themes(rest, _)
        names = list(themes.all_themes())
        hit = next((n for n in names if n.lower() == rest.lower()), None) or next((n for n in names if rest.lower() in n.lower()), None)
        if not hit:
            return Reply("No theme by that name. Say 'themes' to see them.")
        store.save({"theme": hit})
        return Reply(f"Theme: {hit}.", action="theme")

    def c_viz(self, rest, _):
        on = rest.lower() in ("on", "show", "yes", "1")
        if rest.lower() not in ("on", "off", "show", "hide", "yes", "no", "1", "0"):
            return Reply("Say 'viz on' or 'viz off'.")
        store.save({"visualizer": {"enabled": on}})
        return Reply("Visualizer " + ("on." if on else "off."), action="refresh")

    def c_model(self, rest, _):
        from armstrong.core import store
        from armstrong.services import models
        cur = store.get("model") or ""
        low = rest.lower().strip()
        if low == "fast":
            alt = models.fast_alternative(cur)
            if not alt:
                return Reply(f"{cur or 'Your model'} already answers without thinking first." if cur else "No AI model is chosen yet. Open Settings > AI model.")
            return Reply(f"Switching to {alt}...", action="model_switch", arg=alt)
        if low in ("delete old", "remove old"):
            old = store.get("previous_model")
            if not old:
                return Reply("There's no old model to delete.")
            try:
                models.delete(old)
            except Exception as e:
                return Reply(f"Couldn't delete {old}: {e}")
            store.save({"previous_model": ""})
            return Reply(f"Deleted {old}. Its space on your drive is free again.")
        if low:
            return None
        shown = models.display_name(cur) + (f" ({cur})" if cur and models.display_name(cur) != cur else "")
        return Reply(f"You're using {shown or 'no model yet'}. Change or rename it in Settings > AI model."
                     + (f" A faster version is available: type 'model fast'." if models.fast_alternative(cur) else ""))

    def c_widgets(self, rest, _):
        from armstrong.services import widgets as WG
        from armstrong.ui import dash as D
        ws = D.custom_widgets()
        if not ws:
            return Reply("You haven't made any widgets yet. Try 'widget a tiny rocket animation', or open Settings > Customisation.")
        return Reply(title="Your widgets (change them in Settings > Customisation)",
                     items=[f"{w.get('title') or '(untitled)'} - {WG.label(w['kind'])}" for w in ws], grid=len(ws) > 6)

    def c_widget(self, rest, _):
        """'widget <what you want>': ARMSTRONG designs it and puts it on the main screen."""
        from armstrong.services import widgets as WG
        from armstrong.ui import dash as D
        if not rest or rest.lower() in ("maker", "new", "make", "add", "create"):
            return Reply("Opening the widget maker.", action="settings", arg="maker")
        if rest.lower() in ("list", "mine"):
            return self.c_widgets("", _)
        if not store.get("model"):
            return Reply("Making a widget from a description needs an AI model (Settings > AI model). "
                         "You can still make one by hand in Settings > Customisation.")
        desc = re.sub(r"(?i)^(make|create|add)\s+(me\s+)?(a|an)?\s*", "", rest).strip() or rest
        w = WG.ai_design(desc)
        w = D.add_custom(w)
        return Reply(f"Made '{w.get('title') or WG.label(w['kind'])}' ({WG.label(w['kind']).lower()}) and put it on your main screen. "
                     "Move it with 'arrange', or change it in Settings > Customisation.", action="widgets_changed")

    def c_music(self, rest, _):
        from armstrong.core import platform as P
        m = self.music()
        low = rest.lower().strip()
        image = {"cider": "Cider.exe", "spotify": "Spotify.exe"}.get(m.name)
        if not image:
            return Reply("No music app is set up. Open Settings > Music.")
        if low in ("show", "open", "window"):
            if not P.process_running(image):
                m.start_hidden()
                time.sleep(3)
            return Reply(f"Showing {m.label}." if P.show_windows(image) else f"{m.label} isn't showing a window yet. Try again in a moment.")
        if low in ("hide", "background"):
            import threading
            threading.Thread(target=P.hide_windows, args=(image, 3), daemon=True).start()
            return Reply(f"{m.label} keeps playing in the background, out of sight. 'music show' brings it back.")
        if low in ("start", "on"):
            return Reply(f"{m.label} is running in the background." if m.start_hidden() else f"Couldn't start {m.label}. Is it installed?")
        return None

    def c_patch(self, rest, _):
        return Reply(action="patch_notes") if rest.lower().strip() in ("", "notes", "note") else None

    def c_patchnotes(self, rest, _):
        return Reply(action="patch_notes")

    c_changelog = c_patchnotes

    def c_changes(self, rest, _):
        return Reply(action="patch_notes") if not rest else None

    # ------------------------------------------------------------ memory
    _ASKING = re.compile(r"^(what|when|who|where|why|how|which|do you|did|me\b|when we|that time|the time)", re.I)

    def c_remember(self, rest, _):
        from armstrong.services import memory
        # "remember what I said?" is a question for the AI, not something to save
        if not rest or rest.endswith("?") or self._ASKING.match(rest):
            return None
        if not memory.enabled():
            return Reply("Memory is switched off. Turn it on in Settings > Memory.")
        it, how = memory.add(rest, source="you")
        if not it:
            return Reply("Tell me what to remember, e.g. 'remember my sister is called Amy'.")
        return Reply({"added": f"Got it, I'll remember: {it['text']}", "updated": f"Updated that memory: {it['text']}",
                      "same": f"I already remember that: {it['text']}"}[how])

    def c_memories(self, rest, _):
        from armstrong.services import memory
        items = memory.all_items()
        if not items:
            return Reply("I don't remember anything yet. Tell me something with 'remember ...'"
                         + (", or just mention it while we talk." if memory.auto_allowed() else "."))
        self.pending = {"kind": "memories", "items": items}
        n, size = memory.stats()
        return Reply(title=f"What I remember ({n}, {max(1, size // 1024)} KB) - 'forget <number>' deletes one",
                     items=[it["text"] + ("" if it.get("source") == "you" else "  (I noted this)") for it in items])

    def c_forget(self, rest, _):
        from armstrong.services import memory
        low = rest.lower().strip()
        if not low:
            return Reply("Say what to forget: 'forget 3' (from the 'memories' list) or 'forget my sister'.")
        if low in ("everything", "all", "it all", "everything about me"):
            return Reply("That deletes every memory and can't be undone. Type 'forget everything confirm' to go ahead.")
        if low in ("everything confirm", "all confirm"):
            memory.clear()
            return Reply("Done. I've forgotten everything I remembered about you.")
        it = memory.forget(low)
        return Reply(f"Forgotten: {it['text']}" if it else "I couldn't tell which memory you mean. Type 'memories' to see the list, then 'forget <number>'.")

    def _answer(self, yes):
        p = self.pending
        if not p or p.get("kind") != "confirm":
            return None                     # not answering anything: let the AI have it
        self.pending = None
        if p["action"] == "install_game":
            from armstrong.services import steam
            return Reply(steam.install(p["game"]) if yes else f"OK, not installing {p['game']['name']}.")
        return None

    def c_y(self, rest, _):
        return self._answer(True) if not rest else None

    def c_n(self, rest, _):
        return self._answer(False) if not rest else None

    c_yes, c_yeah, c_yep, c_sure = c_y, c_y, c_y, c_y
    c_no, c_nah, c_nope = c_n, c_n, c_n

    def c_games(self, rest, _):
        from armstrong.services import steam
        gl = steam.games()
        short = steam.short_names_for(gl)
        nick = {}
        for k, v in steam.nicknames().items():
            nick.setdefault(v["appid"], []).append(k)
        def fmt(g):
            names = nick.get(g["appid"], []) + [x for x in short.get(g["appid"], []) if x not in nick.get(g["appid"], [])]
            return g["name"] + (f"   ({', '.join(names[:3])})" if names else "")
        return self._list("games", gl, "Steam games - type a number to play", fmt,
                          empty="I couldn't find any installed Steam games.", grid=True)

    def c_game(self, rest, _):
        from armstrong.services import steam
        if not rest:
            return self.c_games(rest, _)
        low = rest.lower()
        if low in ("nicks", "nicknames", "nick", "nickname"):
            nn = steam.nicknames()
            if not nn:
                return Reply("No game nicknames yet. Add one: 'game nick mw2 call of duty modern warfare 2'. "
                             "Common short names like gta5, cs2 or rdr2 already work without one.")
            return Reply(title="Game nicknames", items=[f"{k}  ->  {v['name']}" for k, v in sorted(nn.items())])
        if low.startswith(("nick ", "nickname ")):
            parts = rest.split(None, 2)
            if len(parts) < 3:
                return Reply("Use: game nick <short name> <game>, e.g. 'game nick mw2 call of duty modern warfare 2'.")
            g = steam.find(parts[2])
            if not g:
                return Reply(f"I can't find a Steam game called '{parts[2]}'. Type 'games' for the list.")
            k = steam.set_nickname(parts[1], g)
            return Reply(f"Done: 'play game {k}' now starts {g['name']}.")
        if low.startswith(("unnick ", "forget ")):
            k = rest.split(None, 1)[1]
            return Reply(f"Removed the nickname '{k}'." if steam.remove_nickname(k) else f"There's no nickname called '{k}'.")
        found = steam.matches(rest)
        g = steam.find(rest)
        if g:
            return Reply(steam.launch(g))
        if found:
            best = [x[1] for x in found if x[0] == found[0][0]][:9]
            return self._list("games", best, f"More than one game fits '{rest}' - type a number to launch", lambda g: g["name"])
        found = steam.store_lookup(rest)
        if found:
            self.pending = {"kind": "confirm", "action": "install_game", "game": found, "items": []}
            return Reply(f"{found['name']} isn't installed. Install it with Steam? (Y/N)")
        return Reply(f"You don't have a game called '{rest}' installed in Steam, and I couldn't find it on the Steam store. "
                     "Type 'games' to see what you have.")

    def c_image(self, rest, _):
        if not rest:
            return Reply("Describe the picture, e.g. 'image a lighthouse at dusk, oil painting'.")
        from armstrong.services import imagegen
        return Reply(imagegen.generate(rest))

    # ------------------------------------------------------------ home
    def c_home(self, rest, _):
        from armstrong.services import home
        if not home.enabled():
            return Reply("HOME access is off. Turn it on in Settings > Home.")
        if not home.devices():
            return Reply("No devices yet. Connect your hub in Settings > Home devices.")
        return Reply("", action="home")

    def c_devices(self, rest, _):
        from armstrong.services import home
        if not home.enabled():
            return Reply("HOME access is off. Turn it on in Settings > Home.")
        devs = [d for d in home.devices() if d["type"] != "scene"]
        return self._list("devices", devs, "Your devices - type a number to switch it on/off",
                          lambda d: f"{d['name']}" + (f"  ({d['room']})" if d.get("room") else ""), empty="No devices yet. Add them in Settings > Home.")

    def c_dim(self, rest, _):
        from armstrong.services import home
        mm = re.match(r"^(.*?)\s+(\d{1,3})%?$", rest)
        if not mm:
            return Reply("Say a device and a level, e.g. 'dim lamp 30'.")
        return Reply(home.control(mm.group(1), "on", max(1, min(100, int(mm.group(2))))))

    def c_warm(self, rest, _):
        from armstrong.services import home
        return Reply(home.control(rest, "temp", temp=home.WARM) if rest else "Say which light, e.g. 'warm lamp'.")

    def c_cool(self, rest, _):
        from armstrong.services import home
        return Reply(home.control(rest, "temp", temp=home.COOL) if rest else "Say which light, e.g. 'cool lamp'.")

    def c_scene(self, rest, _):
        from armstrong.services import home
        if not home.enabled():
            return Reply("HOME access is off. Turn it on in Settings > Home.")
        scenes = [d for d in home.devices() if d["type"] == "scene"]
        if not rest:
            return self._list("devices", scenes, "Your scenes - type a number to start one", lambda d: d["name"],
                              empty="Your hub has no scenes (or it isn't connected).")
        d = home.find(rest, scenes)
        return Reply(home.control(d["name"], "on") if d else f"No scene called '{rest}'.")

    def _switch(self, state, rest):
        from armstrong.services import home
        if not rest:
            return Reply(f"Say which device, e.g. '{state} lamp' (or '{state} 2').")
        bright = None
        mm = re.match(r"^(.*?)\s+(\d{1,3})%?$", rest)
        if mm and state == "on":
            rest, bright = mm.group(1), int(mm.group(2))
        return Reply(home.control(rest, state, bright))

    def c_on(self, rest, _):
        return self._switch("on", rest)

    def c_off(self, rest, _):
        return self._switch("off", rest)

    def c_toggle(self, rest, _):
        return self._switch("toggle", rest)

    # ------------------------------------------------------------ app
    def c_help(self, rest, _):
        return Reply(title="Commands", action="help")

    def c_settings(self, rest, _):
        return Reply(action="settings", arg=rest.lower() or None)

    def c_name(self, rest, _):
        if not rest:
            return Reply(f"My name is {store.get('bot_name')}. Say 'name <new name>' to change it.")
        new = rest.strip()[:24]
        store.save({"bot_name": new})
        return Reply(f"From now on I'm {new}.", action="renamed")

    def c_status(self, rest, _):
        return Reply(title="System", text=P.system_status_text())

    def c_engine(self, rest, _):
        """'engine': ARMSTRONG's own AI engine (llama.cpp, no Ollama). setup / update / native / ollama / quick on|off /
        speedup on|off / unload."""
        from armstrong.services import brain
        low = rest.lower().strip()
        if low in ("", "status", "info"):
            return Reply(brain.status_text())
        m = re.match(r"(folder|dir|drive|move)\s+(.+)$", rest.strip(), re.I)
        if m:
            where = m.group(2).strip().strip('"')
            if re.fullmatch(r"[A-Za-z]:?\\?", where):           # just a drive letter: D or D: or D:\
                where = where[0].upper() + ":\\ARMSTRONG"
            if brain.runtime() or brain.model("main") or brain.model("quick"):
                return Reply(f"Moving the engine's files to {brain.target_for(where)}...", action="brain_move", arg=where)
            return Reply(brain.move_to(where))
        m = re.match(r"(setup|set up|install)\s+(.+)$", rest.strip(), re.I)
        if m and not brain.runtime():
            where = m.group(2).strip().strip('"')
            if re.fullmatch(r"[A-Za-z]:?\\?", where):
                where = where[0].upper() + ":\\ARMSTRONG"
            msg = brain.move_to(where)
            return Reply(msg + " Setting up ARMSTRONG's own engine there now (about 7 GB)...", action="brain_setup", arg="")
        if low in ("setup", "set up", "install", "get"):
            return Reply("Setting up ARMSTRONG's own engine: llama.cpp, a small model for quick replies and the 9B main model. "
                         "This downloads about 7 GB (less if Ollama already has the models); you can keep chatting meanwhile.",
                         action="brain_setup", arg="")
        if low in ("update", "upgrade"):
            return Reply("Getting the newest llama.cpp...", action="brain_setup", arg="update")
        if low in ("native", "own", "on", "use", "armstrong", "llama", "llama.cpp"):
            return Reply(brain.use("native"))
        if low in ("ollama", "off"):
            return Reply(brain.use("ollama"))
        m = re.match(r"(quick|speedup|speed)\s+(on|off)$", low)
        if m:
            key = "quick_replies" if m.group(1) == "quick" else "speedup"
            brain.set_option(key, m.group(2) == "on")
            what = "Quick replies from the small model" if key == "quick_replies" else "The speed boost (guessing ahead)"
            return Reply(f"{what}: {m.group(2)}.")
        if low in ("unload", "stop", "free", "restart"):
            brain.stop()
            return Reply("Both models are unloaded, so the graphics memory is free. They load again with your next message.")
        return Reply("Try: engine, engine setup, engine folder D:\\ARMSTRONG, engine update, engine native, engine ollama, "
                     "engine quick on|off, engine speedup on|off, engine unload.")

    def c_desktop(self, rest, _):
        """'desktop': get the desktop app (or open it if it's already here). 'desktop update' gets the newest one."""
        from armstrong.services import updater
        low = rest.lower().strip()
        if low in ("open", "start") or (low == "" and updater.desktop_installed()):
            return Reply(updater.desktop_open())
        if low in ("", "get", "install", "update", "upgrade"):
            return Reply("Getting the desktop app from the update channel...", action="desktop_install")
        return Reply("Type 'desktop' to get (or open) the desktop app, or 'desktop update' for its newest version.")

    def c_update(self, rest, _):
        return Reply(action="update" if rest.lower().strip() == "check" else "update_install")

    def c_clear(self, rest, _):
        self.pending = None
        return Reply(action="clear")

    def c_quit(self, rest, _):
        return Reply(action="quit")
