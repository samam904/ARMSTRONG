"""Stand-in tools for making training conversations. They answer in exactly the words ARMSTRONG's real tools use
(see armstrong/session.py), so the model learns to read real results, but with made-up data: no real accounts, devices,
inboxes or music libraries are touched. Web tools can run for real through ARMSTRONG's own search code."""
import random
import re
import time

from prompts import DEVICES, GAMES, PEOPLE, PLAYLISTS, SONGS


class Home:
    """A pretend home for one conversation."""

    def __init__(self, rng):
        self.rng = rng
        self.devices = rng.sample(DEVICES, rng.randint(3, 7))
        self.playlists = rng.sample(PLAYLISTS, rng.randint(3, 8))
        self.games = rng.sample(GAMES, rng.randint(4, 12))
        self.mail = [(rng.choice(["Steam", "Amazon", "GitHub", "Royal Mail", "Spotify", "The bank", "Netflix", "LinkedIn"] + PEOPLE),
                      rng.choice(["Your order has shipped", "Sunday dinner?", "Weekly summary", "Your wishlist item is on sale",
                                  "Invoice for December", "Security alert: new sign-in", "Are you free Friday?", "Photos from the weekend",
                                  "Your parcel is on its way", "Reminder: dentist at 3pm"])) for _ in range(rng.randint(0, 8))]


def _device(home, name):
    n = (name or "").lower().strip()
    for d in home.devices:
        if n and (n in d or d in n):
            return d
    if n.isdigit() and 1 <= int(n) <= len(home.devices):
        return home.devices[int(n) - 1]
    return None


def run(name, args, home, rng, real_web=None):
    a = args if isinstance(args, dict) else {}
    if name == "play_music":
        q = str(a.get("query", "")).lower()
        hit = next(((t, ar) for t, ar in SONGS if t.lower() in q or (ar.lower() in q and rng.random() < 0.6)), None)
        if not hit:
            if rng.random() < 0.12:
                return "No song found."
            words = str(a.get("query", "Unknown")).split(" by ")
            hit = (words[0].strip().title() or "Unknown", (words[1].strip().title() if len(words) > 1 else rng.choice(SONGS)[1]))
        return f"Now playing {hit[0]} by {hit[1]}."
    if name == "music_control":
        act = str(a.get("action", "")).lower()
        if act not in ("play", "pause", "next", "previous", "shuffle"):
            return "Done: " + (act or "play") + "."
        return f"Done: {act}."
    if name == "play_playlist":
        want = str(a.get("playlist", "")).lower()
        pl = next((p for p in home.playlists if want and (want in p.lower() or p.lower() in want)), None)
        if want.isdigit() and 1 <= int(want) <= len(home.playlists):
            pl = home.playlists[int(want) - 1]
        return f"Shuffling {pl}." if pl else "No playlist called that. Type 'playlist' to see yours."
    if name == "add_to_playlist":
        want = str(a.get("playlist", "")).lower()
        pl = next((p for p in home.playlists if want and (want in p.lower() or p.lower() in want)), None)
        song = a.get("song") or "{} by {}".format(*rng.choice(SONGS))
        return f"Added {song} to {pl}. " if pl else "No playlist called that. Type 'playlist' to see yours."
    if name == "home_control":
        dev, state = str(a.get("device", "")), str(a.get("state", "toggle")).lower()
        b = a.get("brightness")
        if dev.lower() in ("all", "everything", "all lights"):
            return "Turned everything off."
        d = _device(home, dev)
        if not d:
            return "I don't know that device. Your devices: " + ", ".join(x.title() for x in home.devices)
        on = state != "off"
        if state == "toggle":
            on = rng.random() < 0.5
        bb = b if isinstance(b, int) and 0 <= b <= 100 else None
        return f"{d.title()}: " + ("on" if on else "off") + (f" at {bb}%" if bb is not None and on else "") + "."
    if name == "check_email":
        return "\n".join(f"- {f}: {s}" for f, s in home.mail) or "Inbox is empty."
    if name == "launch_game":
        g = str(a.get("game", "")).lower()
        found = next((x for x in home.games if g and (g in x.lower() or x.lower() in g)), None)
        if found:
            return f"Launching {found}."
        other = next((x for x in GAMES if g and g in x.lower()), None)
        if other:
            return f"{other} isn't installed. Tell the user, and ask if they want to install it: they answer Y or N."
        return "That game isn't installed, and it wasn't found on the Steam store."
    if name == "make_widget":
        desc = str(a.get("description", "widget"))
        kind = next((k for k in ("countdown", "calendar", "clock", "quote", "progress", "animation", "ascii") if k in desc.lower()), "note")
        title = re.sub(r"[^\w\s']", "", desc).strip().title()[:24] or "Widget"
        return (f"Made a {kind} widget titled '{title}' on the main screen. The user can change it in Settings > Customisation.")
    if name == "system_status":
        return (f"Uptime: {rng.randint(0, 9)} days, {rng.randint(0, 23)} hours\nMemory: {rng.randint(25, 88)}% of 32.0 GB in use\n"
                f"Disk: {rng.randint(200, 1800)} of 1863 GB used ({rng.randint(12, 96)}%)\nGPU: NVIDIA GeForce RTX 5060 Ti, 16 GB VRAM, {rng.randint(0, 99)}% busy")
    if name == "open_target":
        t = str(a.get("target", ""))
        return f"Opened {t} in the page viewer." if t.startswith(("http://", "https://")) else \
            "Not allowed: the assistant can only open web pages. Use the 'open' command to open a file yourself."
    if name == "generate_image":
        slug = re.sub(r"\W+", "-", str(a.get("prompt", "picture")).lower())[:30].strip("-") or "picture"
        return f"Saved and opened C:\\Users\\you\\Pictures\\ARMSTRONG\\{slug}-{rng.randint(1000, 9999)}.png"
    if name == "remember":
        return rng.choice(["Saved.", "Saved.", "Saved.", "Already remembered.", "Updated the old memory."]) if a.get("fact") else "Nothing to remember."
    if name == "forget_memory":
        return "Forgotten." if rng.random() < 0.8 else "No memory matched. Ask the user which one (they can type 'memories' to see the list)."
    if name in ("web_search", "read_webpage", "find_sources"):
        if real_web:
            return real_web(name, a)
        return None                                   # no pretend web results: these examples need real ones
    return f"Unknown tool {name}."


class RealWeb:
    """Web tools through ARMSTRONG's own code (the same searches it does for you), gently rate-limited."""

    def __init__(self, gap=1.5, limit=8000):
        from armstrong.services import web
        from armstrong.commands import format_sources
        self.web, self.format_sources = web, format_sources
        self.gap, self.left, self.last = gap, limit, 0.0
        import threading
        self.lock = threading.Lock()

    empties = 0

    def __call__(self, name, a):
        with self.lock:
            if self.left <= 0:
                return None
            self.left -= 1
            if name != "read_webpage":                # pages come from all over; only the search engine is paced
                wait = self.gap - (time.time() - self.last)
                if wait > 0:
                    time.sleep(wait)
                self.last = time.time()
        try:
            if name == "web_search":
                res = self.web.search(str(a.get("query", "")), 6)
                with self.lock:
                    self.empties = 0 if res else self.empties + 1
                    if self.empties >= 6:               # the search engine may be pushing back: pause for a couple of minutes
                        time.sleep(150)
                        self.empties = 0
                if not res:
                    return None                         # don't teach from an empty search caused by rate limiting
                return "\n".join(f"{i}. {r['title']} ({r['url']})\n   {r['snippet']}" for i, r in enumerate(res, 1))
            if name == "read_webpage":
                return self.web.page_text(str(a.get("url", "")))[:4000]
            if name == "find_sources":
                try:
                    n = max(1, min(10, int(a.get("count") or 3)))
                except (TypeError, ValueError):
                    n = 3
                y1, y2 = str(a.get("from_year") or ""), str(a.get("to_year") or "")
                inside, others = self.web.research(str(a.get("topic", "")), n, int(y1) if y1.isdigit() else None,
                                                   int(y2) if y2.isdigit() else None)
                return self.format_sources(inside, others, y1 or None, y2 or None)
        except Exception as e:
            return f"Tool error: {e}"
        return None
