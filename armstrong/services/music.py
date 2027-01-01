"""Music: Apple Music (through the Cider app) or Spotify (official Web API). One small, common interface.

Track = {"id", "title", "artist"}.  Playlist = {"id", "name"}.  Nothing personal is built in: each user
connects their own account in the setup wizard or Settings > Music.
"""
import base64
import hashlib
import json
import random
import secrets as _secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

from armstrong.core import platform as P
from armstrong.core import store

UA = {"User-Agent": "Mozilla/5.0 ARMSTRONG"}


def country():
    """Two-letter store country: the user's setting, else their computer's region, else US."""
    c = store.get("country", "")
    if not c:
        c = _system_region()
    return (c or "US").upper()


def _system_region():
    import os
    import re
    try:
        if P.WIN:
            import ctypes
            buf = ctypes.create_unicode_buffer(85)
            k32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
            if k32.GetUserDefaultGeoName(buf, 85) and re.fullmatch(r"[A-Za-z]{2}", buf.value or ""):
                return buf.value  # Windows' Region setting, e.g. 'GB'
            if k32.GetUserDefaultLocaleName(buf, 85):
                m = re.search(r"-([A-Za-z]{2})$", buf.value or "")  # e.g. 'en-GB'
                if m:
                    return m.group(1)
            return ""
        import locale
        loc = os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or (locale.getlocale()[0] or "")
        m = re.search(r"[_-]([A-Za-z]{2})(?:\b|\.|@|$)", loc)
        return m.group(1) if m else ""
    except Exception:
        return ""


def log_play(t):
    try:
        hist = store.read_json("history.json", []) or []
        hist.append({"id": str(t.get("id", "")), "title": t.get("title", ""), "artist": t.get("artist", ""), "ts": int(time.time())})
        store.write_json("history.json", hist[-200:])
    except Exception:
        pass


def hub_history(limit=30):
    out, seen = [], set()
    for h in reversed(store.read_json("history.json", []) or []):
        if h.get("id") and h["id"] not in seen:
            seen.add(h["id"]); out.append({"id": h["id"], "title": h.get("title", ""), "artist": h.get("artist", "")})
    return out[:limit]


class Provider:
    name = "none"
    label = "No music service"

    def ready(self):
        return False, "No music service is set up. Open Settings > Music."

    def _no(self, *a, **k):
        raise RuntimeError(self.ready()[1])

    search = play_track = transport = queue = playlist_tracks = add_to_playlist = remove_from_playlist = _no

    def now_playing(self):
        return None

    def playlists(self, refresh=False):
        return []

    def volume(self):
        return None

    def set_volume(self, pct):
        return None

    def recent(self):
        return hub_history()

    def recent_playlist_times(self):
        """{playlist id: when it was last played (epoch seconds)} from the music service itself."""
        return {}

    def start_hidden(self):
        """Start the music app out of sight if it isn't running. True if it's running afterwards."""
        return False

    def play_playlist(self, pl):
        note_played(pl)
        tracks = list(self.playlist_tracks(pl))
        if not tracks:
            raise RuntimeError("That playlist looks empty.")
        random.shuffle(tracks)
        return self.start_queue(tracks[0], tracks[1:])

    def play_from_playlist(self, pl, track):
        note_played(pl)
        others = [t for t in self.playlist_tracks(pl) if str(t["id"]) != str(track["id"])]
        random.shuffle(others)
        return self.start_queue(track, others)

    def jump_queue(self, index):
        q = self.queue()
        if not (0 <= index < len(q)):
            raise RuntimeError("There's no song with that number in the queue.")
        return self.start_queue(q[index], q[index + 1:])


# ======================================================================= playlists in recently played order
def note_played(pl):
    """ARMSTRONG's own record of when you played each playlist (private, on this PC)."""
    try:
        store.save({"playlist_history": {str(pl["id"]): time.time()}})
    except Exception:
        pass


_LAST_ORDER = {}       # provider name -> playlist ids in the order last shown, so 'playlist 3' means what you saw


def ordered_playlists(m, refresh=False):
    """Your playlists, most recently played first (from ARMSTRONG and from the music service), then the rest
    newest-changed first. Not alphabetical: with lots of playlists, the ones you use are at the top."""
    pls = list(m.playlists(refresh=refresh))
    local = {str(k): v for k, v in (store.get("playlist_history", {}) or {}).items()}
    try:
        svc = m.recent_playlist_times()
    except Exception:
        svc = {}
    index = {p["id"]: i for i, p in enumerate(pls)}

    def key(p):
        played = max(local.get(str(p["id"]), 0), svc.get(str(p["id"]), 0))
        return (-played, -(p.get("modified") or 0), index[p["id"]])
    out = sorted(pls, key=key)
    _LAST_ORDER[m.name] = [p["id"] for p in out]
    return out


def last_order(m):
    """The order last shown (or worked out now if nothing was shown yet)."""
    ids = _LAST_ORDER.get(m.name)
    pls = m.playlists()
    if not ids:
        return ordered_playlists(m)
    by = {p["id"]: p for p in pls}
    return [by[i] for i in ids if i in by] + [p for p in pls if p["id"] not in ids]


def _iso(s):
    import datetime
    try:
        return datetime.datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except Exception:
        return 0


def _find_app(names, guesses, uninstall_name):
    """A music app's program: known places, PATH, then where Windows says it was installed."""
    import os
    for g in guesses:
        if g and os.path.exists(g):
            return g
    exe = P.find_exe(names)
    if exe:
        return exe
    if P.WIN:
        try:
            import winreg
            for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
                try:
                    with winreg.OpenKey(hive, r"Software\Microsoft\Windows\CurrentVersion\Uninstall") as k:
                        for i in range(winreg.QueryInfoKey(k)[0]):
                            try:
                                with winreg.OpenKey(k, winreg.EnumKey(k, i)) as e:
                                    if uninstall_name.lower() in str(winreg.QueryValueEx(e, "DisplayName")[0]).lower():
                                        for val in ("DisplayIcon", "InstallLocation"):
                                            try:
                                                v = str(winreg.QueryValueEx(e, val)[0]).strip('"').split(",")[0]
                                                cand = v if v.lower().endswith(".exe") else os.path.join(v, names[0] + ".exe")
                                                if os.path.exists(cand):
                                                    return cand
                                            except OSError:
                                                pass
                            except OSError:
                                continue
                except OSError:
                    continue
        except ImportError:
            pass
    return None


def _launch_hidden(word, image, exe, args):
    """Start a music app with no window on screen: its own program if we know where it is, otherwise the way the
    Start menu would (this finds Microsoft Store installs too). Remembers what worked for next time."""
    import os
    import threading
    started = False
    if exe:
        try:
            P.spawn([exe] + list(args))
            started = True
        except Exception:
            started = False
    if not started and P.WIN:
        saved = (store.get("app_launch", {}) or {}).get(word)
        entry = tuple(saved) if saved else None
        for attempt in (entry, "search"):
            if attempt == "search":
                entry = P.find_start_app(word)
                if entry:
                    store.save({"app_launch": {word: list(entry)}})
            if entry:
                try:
                    P.start_app(entry)
                    started = True
                    break
                except Exception:
                    continue
    if started:
        stop = _HIDERS.setdefault(image.lower(), threading.Event())
        stop.clear()
        threading.Thread(target=P.hide_windows, args=(image, 40, stop), daemon=True).start()
    return started


_HIDERS = {}      # program file name -> Event that stops the start-up window hiding (set when we have to show it)


def _bring_up(image):
    """Show a music app's window after all (and stop the start-up hiding, so it stays up)."""
    ev = _HIDERS.get(image.lower())
    if ev:
        ev.set()
    time.sleep(0.5)
    return P.show_windows(image)


def music_log(line):
    """A short private log of music problems (data folder, music.log, newest last), for troubleshooting."""
    try:
        f = store.path("music.log")
        old = f.read_text(encoding="utf-8").splitlines()[-99:] if f.exists() else []
        store.write_private(f, "\n".join(old + [time.strftime("%Y-%m-%d %H:%M:%S ") + str(line)[:300]]) + "\n")
    except Exception:
        pass


# ======================================================================= Apple Music via Cider
class Cider(Provider):
    name = "cider"
    label = "Apple Music (Cider)"

    def __init__(self):
        self._gen = 0
        self._skip = {}

    @property
    def base(self):
        return f"http://127.0.0.1:{int(store.get('cider_port', 10767))}/api/v1/"

    @property
    def token(self):
        return store.get_secret("cider_token", "") or ""

    def _req(self, endpoint, payload=None, method="POST", timeout=3, root="playback/"):
        data = json.dumps(payload if payload is not None else {}).encode() if method == "POST" else None
        req = urllib.request.Request(self.base + root + endpoint, data=data, method=method,
                                     headers={"Content-Type": "application/json", "apptoken": self.token})
        raw = P.open_url(req, timeout=timeout).read().decode()          # Cider runs on this computer: never via a proxy
        return json.loads(raw) if raw.strip() else {}

    def _up(self):
        try:
            self._req("is-playing", method="GET", timeout=1)
            return True
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise RuntimeError("Cider rejected the token. Re-enter it in Settings > Music.")
            return True
        except Exception:
            return False

    def ready(self):
        if not self.token:
            return False, "Apple Music isn't connected. Open Settings > Music and paste your Cider token."
        try:
            if self._up():
                return True, "Cider is running."
        except RuntimeError as e:
            return False, str(e)
        return False, "Cider isn't running. Start Cider (or say 'play' and I'll try to start it)."

    def exe(self):
        import os
        la = os.environ.get("LOCALAPPDATA", "")
        return _find_app(["Cider", "cider"], [store.get("cider_exe", ""), os.path.join(la, "Programs", "cider", "Cider.exe"),
                                              os.path.join(la, "Programs", "Cider", "Cider.exe"), os.path.join(la, "Programs", "cider-2", "Cider.exe")], "Cider")

    def start_hidden(self):
        """Start Cider out of sight (no window), so music works without a big window open."""
        if self._up():
            return True
        if not _launch_hidden("Cider", "Cider.exe", self.exe(), ["--start-minimized", "--hidden"]):
            return False
        for _ in range(60):                      # Cider takes a while to sign in to Apple Music on a cold start
            time.sleep(0.5)
            if self._up():
                return True
        return False

    def ensure(self):
        if self._up():
            return True
        if self.start_hidden():
            return True
        if not P.process_running("Cider.exe"):
            raise RuntimeError("I couldn't find Cider on this PC to start it. Is it installed? (Get it from cider.sh or the Microsoft Store.)")
        raise RuntimeError("Cider is starting up in the background but isn't answering yet. Check its WebSockets/RPC "
                           "setting is on (Cider Settings > Connectivity), then try again in a few seconds.")

    def recent_playlist_times(self):
        """Apple Music's own 'recently played' list (newest first) turned into times, so it can be merged with ARMSTRONG's."""
        _, items = self._items(self._amapi("/v1/me/recent/played?limit=30"))
        now, out = time.time(), {}
        for i, it in enumerate(items):
            if "playlist" in str(it.get("type", "")) and it.get("id"):
                out.setdefault(str(it["id"]), now - 86400 - i * 3600)      # a day ago and older: your own plays here count first
        return out

    def _amapi(self, path_, timeout=8):
        return self._req("run-v3", {"path": path_}, timeout=timeout, root="amapi/")

    @staticmethod
    def _song(it):
        if not isinstance(it, dict) or "video" in str(it.get("type", "")):
            return None
        a = it.get("attributes") or {}
        pp = a.get("playParams") or {}
        tid = str(pp.get("catalogId") or pp.get("id") or it.get("id") or "")
        return {"id": tid, "title": a["name"], "artist": a.get("artistName", "")} if tid.isdigit() and a.get("name") else None

    @staticmethod
    def _items(resp):
        payload = resp.get("data", resp) if isinstance(resp, dict) else resp
        items = payload.get("data", []) if isinstance(payload, dict) else payload
        return payload, (items if isinstance(items, list) else [])

    # -- search uses Apple's public catalogue search: no login needed, nothing installed
    def search(self, q, n=10):
        if not q.strip():
            return []
        url = "https://itunes.apple.com/search?" + urllib.parse.urlencode({"term": q, "entity": "song", "country": country(), "limit": n})
        data = json.loads(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=6).read().decode())
        return [{"id": str(i["trackId"]), "title": i.get("trackName", ""), "artist": i.get("artistName", "")}
                for i in data.get("results", []) if i.get("trackId")][:n]

    def _now(self):
        try:
            return self._req("now-playing", method="GET", timeout=1.5).get("info") or {}
        except Exception:
            return {}

    def _is_current(self, t):
        info = self._now()
        pp = info.get("playParams") or {}
        if str(t["id"]) in (str(pp.get("id", "")), str(pp.get("catalogId", ""))):
            return True
        return bool(t.get("title")) and t["title"].strip().lower() == str(info.get("name", "")).strip().lower()

    def _play_exact(self, t):
        for i in range(3):
            if i == 0:
                try:
                    self._req("queue/clear-queue")
                except Exception:
                    pass
            try:
                self._req("play-item", {"type": "songs", "id": str(t["id"])})
            except Exception:
                continue
            end = time.time() + 3
            while time.time() < end:
                time.sleep(0.25)
                if self._is_current(t):
                    return True
        return False

    def _playing(self):
        """True/False from Cider's own 'is anything playing' answer; None if this Cider can't say."""
        try:
            r = self._req("is-playing", method="GET", timeout=1.5)
        except Exception:
            return None
        v = r.get("is_playing", r.get("isPlaying")) if isinstance(r, dict) else None
        return bool(v) if v is not None else None

    def _wait_playing(self, secs):
        end = time.time() + secs
        while True:
            p = self._playing()
            if p is None or p:
                return True if p is None else p
            if time.time() >= end:
                return False
            time.sleep(0.25)

    def _make_audible(self, t):
        """Cider can switch to the song and then sit there paused, with no sound: this happens most when it was
        started out of sight and hasn't played anything since. Check it's really playing; if not, press play;
        if it still won't, bring its window up (a hidden window can stop it starting) and press play again."""
        if self._wait_playing(2.5):
            return True
        music_log(f"cider: switched to '{t.get('title', '')}' but it isn't playing - pressing play")
        for step in ("play", "show"):
            if step == "show":
                shown = _bring_up("Cider.exe")
                music_log(f"cider: still silent - {'brought its window up' if shown else 'no window to bring up'}")
            try:
                self._req("play")             # never a play/pause toggle: that would pause a song that was just slow to load
            except Exception as e:
                music_log(f"cider: play failed: {e}")
                continue
            if self._wait_playing(3.0):
                return True
        return False

    def start_queue(self, first, rest=()):
        self.ensure()
        self._gen += 1
        gen = self._gen
        try:
            if self._req("shuffle-mode", method="GET").get("value"):
                self._req("toggle-shuffle")
        except Exception:
            pass
        if not self._play_exact(first):
            music_log(f"cider: didn't switch to '{first.get('title', '')}'")
            return False
        if not self._make_audible(first):
            music_log("cider: never started playing")
            raise RuntimeError("Cider picked the song but won't start playing it. I've brought Cider's window up: check it's "
                               "signed in to Apple Music and press play there once. After that, ARMSTRONG can start songs again.")
        log_play(first)
        rest = list(rest)

        def fill():
            time.sleep(0.3)
            for t in rest:
                if self._gen != gen:
                    return
                try:
                    self._req("play-later", {"type": "songs", "id": str(t["id"])})
                except Exception:
                    pass

        if rest:
            threading.Thread(target=fill, daemon=True).start()
        return True

    def play_track(self, t):
        return self.start_queue(t, [])

    def transport(self, action):
        self.ensure()
        self._req({"toggle": "playpause", "shuffle": "toggle-shuffle", "repeat": "toggle-repeat"}.get(action, action))

    def now_playing(self):
        info = self._now()
        if not info.get("name"):
            return None
        dur = float(info.get("durationInMillis", 0)) / 1000
        cur = float(info.get("currentPlaybackTime", 0) or 0)
        if cur > dur * 5 and dur:
            cur /= 1000
        pp = info.get("playParams") or {}
        return {"id": str(pp.get("catalogId") or pp.get("id") or ""), "title": info["name"], "artist": info.get("artistName", ""),
                "remaining": max(0, int(dur - cur))}

    def queue(self):
        self.ensure()
        try:
            data = self._req("queue", method="GET")
        except Exception:
            return []
        items = data if isinstance(data, list) else data.get("queue", data.get("items", []))
        out = []
        for it in items if isinstance(items, list) else []:
            s = self._song(it) if isinstance(it, dict) and "attributes" in it else None
            if s:
                out.append(s)
        now = self.now_playing()
        if now and out and out[0]["id"] == now["id"]:
            out = out[1:]
        return out

    def volume(self):
        try:
            v = float(self._req("volume", method="GET", timeout=0.8).get("volume", 0.5))
            return int(round(v * 100)) if v <= 1 else int(v)
        except Exception:
            return None

    def set_volume(self, pct):
        pct = max(0, min(100, int(pct)))
        self._req("volume", {"volume": round(pct / 100, 2)})
        return pct

    # -- playlists: your Apple Music library, plus any public playlist links you add in Settings
    def playlists(self, refresh=False):
        cache = store.read_json("cider_playlists.json")
        if cache is not None and not refresh:
            return cache
        out = []
        try:
            offset = 0
            for _ in range(10):
                _, items = self._items(self._amapi(f"/v1/me/library/playlists?limit=100&offset={offset}"))
                if not items:
                    break
                out += [{"id": it["id"], "name": (it.get("attributes") or {}).get("name", "Playlist"),
                         "modified": _iso((it.get("attributes") or {}).get("lastModifiedDate"))} for it in items if it.get("id")]
                if len(items) < 100:
                    break
                offset += 100
        except Exception:
            pass
        for extra in store.get("cider_extra_playlists", []) or []:
            if extra.get("id") and not any(p["id"] == extra["id"] for p in out):
                out.append({"id": extra["id"], "name": extra.get("name", extra["id"])})
        if out:
            store.write_json("cider_playlists.json", out)
        return out or (cache or [])

    def playlist_tracks(self, pl):
        key = "cider_tracks.json"
        cache = store.read_json(key, {}) or {}
        hit = cache.get(pl["id"])
        if hit and time.time() - hit.get("ts", 0) < 6 * 3600:
            tracks = hit["tracks"]
        else:
            tracks, seen, offset = [], set(), 0
            lib = str(pl["id"]).startswith("p.")
            base = f"/v1/me/library/playlists/{pl['id']}/tracks" if lib else f"/v1/catalog/{country().lower()}/playlists/{pl['id']}/tracks"
            try:
                for _ in range(30):
                    payload, items = self._items(self._amapi(f"{base}?limit=100&offset={offset}"))
                    if not items:
                        break
                    for it in items:
                        s = self._song(it)
                        if s and s["id"] not in seen:
                            seen.add(s["id"]); tracks.append(s)
                    if len(items) < 100:
                        break
                    offset += len(items)
            except Exception:
                pass
            if tracks:
                cache[pl["id"]] = {"ts": time.time(), "tracks": tracks}
                store.write_json(key, cache)
        e = (store.read_json("playlist_edits.json", {}) or {}).get(pl["id"], {})
        removed = {str(x) for x in e.get("removed", [])}
        out = [t for t in tracks if str(t["id"]) not in removed]
        have = {str(t["id"]) for t in out}
        out += [t for t in e.get("added", []) if str(t["id"]) not in have and str(t["id"]) not in removed]
        return out

    def _edit(self, pl_id, fn):
        edits = store.read_json("playlist_edits.json", {}) or {}
        p = edits.setdefault(pl_id, {"added": [], "removed": []})
        fn(p)
        store.write_json("playlist_edits.json", edits)

    def add_to_playlist(self, pl, t):
        def f(p):
            tid = str(t["id"])
            p["removed"] = [x for x in p["removed"] if str(x) != tid]
            if not any(str(x["id"]) == tid for x in p["added"]):
                p["added"].append({"id": tid, "title": t.get("title", ""), "artist": t.get("artist", "")})
        self._edit(pl["id"], f)
        return "Saved in ARMSTRONG (Cider can't edit your Apple Music library, so Apple Music itself is unchanged)."

    def remove_from_playlist(self, pl, t):
        def f(p):
            tid = str(t["id"])
            p["added"] = [x for x in p["added"] if str(x["id"]) != tid]
            if tid not in [str(x) for x in p["removed"]]:
                p["removed"].append(tid)
        self._edit(pl["id"], f)
        return "Removed in ARMSTRONG (Apple Music itself is unchanged)."

    def recent(self):
        out = hub_history()
        try:
            _, items = self._items(self._amapi("/v1/me/recent/played/tracks?limit=30"))
            seen = {t["id"] for t in out}
            out += [s for s in (self._song(i) for i in items) if s and s["id"] not in seen]
        except Exception:
            pass
        return out[:30]


# ======================================================================= Spotify (Web API, PKCE login)
SCOPES = ("user-read-playback-state user-modify-playback-state user-read-currently-playing user-read-recently-played "
          "playlist-read-private playlist-read-collaborative playlist-modify-private playlist-modify-public")


class NoDevice(Exception):
    pass


class Spotify(Provider):
    name = "spotify"
    label = "Spotify"
    API = "https://api.spotify.com/v1"
    AUTH = "https://accounts.spotify.com"

    def __init__(self):
        self._gen = 0
        self._cache = {}

    def _tokens(self):
        return store.get_secret("spotify_tokens", {}) or {}

    def ready(self):
        if not store.get("spotify_client_id") or not self._tokens().get("refresh_token"):
            return False, "Spotify isn't connected. Open Settings > Music and press Connect."
        return True, "Spotify is connected."

    def _post_form(self, url, data):
        req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(), method="POST",
                                     headers={"Content-Type": "application/x-www-form-urlencoded"})
        return json.loads(urllib.request.urlopen(req, timeout=15).read().decode())

    def _access(self, force=False):
        tok = self._tokens()
        if not tok.get("refresh_token"):
            raise RuntimeError(self.ready()[1])
        if force or tok.get("expires_at", 0) - 60 < time.time():
            r = self._post_form(self.AUTH + "/api/token", {"grant_type": "refresh_token", "refresh_token": tok["refresh_token"],
                                                            "client_id": store.get("spotify_client_id")})
            tok.update(access_token=r["access_token"], expires_at=time.time() + int(r.get("expires_in", 3600)))
            if r.get("refresh_token"):
                tok["refresh_token"] = r["refresh_token"]
            store.set_secret("spotify_tokens", tok)
        return tok["access_token"]

    def _api(self, method, path_, params=None, body=None, timeout=10):
        url = self.API + path_ + ("?" + urllib.parse.urlencode(params) if params else "")
        for attempt in range(3):
            req = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body is not None else None,
                                         headers={"Authorization": "Bearer " + self._access(force=attempt == 1), "Content-Type": "application/json"})
            try:
                raw = urllib.request.urlopen(req, timeout=timeout).read().decode()
                return json.loads(raw) if raw.strip() else {}
            except urllib.error.HTTPError as e:
                text = e.read().decode(errors="replace")
                if e.code == 401 and attempt == 0:
                    continue
                if e.code == 404 and "NO_ACTIVE_DEVICE" in text:
                    raise NoDevice()
                if e.code == 429:
                    time.sleep(min(int(e.headers.get("Retry-After", "1")), 5))
                    continue
                if e.code == 403 and "PREMIUM" in text.upper():
                    raise RuntimeError("Controlling playback needs Spotify Premium.")
                raise RuntimeError(f"Spotify said {e.code}: {text[:140]}")
        raise RuntimeError("Spotify didn't accept the request. Try Connect again in Settings > Music.")

    def login(self, client_id, port=8888, timeout=180):
        verifier = _secrets.token_urlsafe(64)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        state, result = _secrets.token_urlsafe(12), {}
        redirect = f"http://127.0.0.1:{port}/callback"

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                ok = q.get("state", [""])[0] == state and q.get("code")
                if ok:
                    result["code"] = q["code"][0]
                else:
                    result["error"] = q.get("error", ["not completed"])[0]
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                msg = f"{store.get('bot_name') or 'ARMSTRONG'} is connected to Spotify. You can close this tab." if ok else "Spotify did not connect. Close this tab and try again."
                self.wfile.write(f"<body style='background:#000;color:#33ff66;font-family:monospace;padding:2em'><h3>{msg}</h3></body>".encode())

        try:
            server = HTTPServer(("127.0.0.1", port), H)
        except OSError:
            return False, f"Port {port} is busy. Change the port in Settings > Music."
        server.timeout = 1
        P.open_external(self.AUTH + "/authorize?" + urllib.parse.urlencode({
            "response_type": "code", "client_id": client_id, "redirect_uri": redirect, "scope": SCOPES,
            "code_challenge_method": "S256", "code_challenge": challenge, "state": state}))
        end = time.time() + timeout
        while time.time() < end and not result:
            server.handle_request()
        server.server_close()
        if "code" not in result:
            return False, "Login wasn't completed (" + result.get("error", "timed out") + ")."
        try:
            r = self._post_form(self.AUTH + "/api/token", {"grant_type": "authorization_code", "code": result["code"], "redirect_uri": redirect,
                                                            "client_id": client_id, "code_verifier": verifier})
        except Exception as e:
            return False, f"Spotify refused the login: {e}"
        store.set_secret("spotify_tokens", {"access_token": r["access_token"], "refresh_token": r["refresh_token"],
                                            "expires_at": time.time() + int(r.get("expires_in", 3600))})
        store.save({"spotify_client_id": client_id, "spotify_port": port})
        return True, "Connected to Spotify."

    @staticmethod
    def _t(t):
        return {"id": t["id"], "title": t["name"], "artist": ", ".join(a["name"] for a in t.get("artists", [])[:2])} if t and t.get("id") else None

    def search(self, q, n=10):
        if not q.strip():
            return []
        r = self._api("GET", "/search", {"q": q, "type": "track", "limit": n})
        return [x for x in (self._t(t) for t in r.get("tracks", {}).get("items", [])) if x]

    def _device(self):
        devs = self._api("GET", "/me/player/devices").get("devices", [])
        pick = next((d for d in devs if d.get("is_active")), None) or (devs[0] if devs else None)
        return pick["id"] if pick else None

    def _play(self, body):
        try:
            self._api("PUT", "/me/player/play", body=body)
            return True
        except NoDevice:
            pass
        if not self.start_hidden():
            P.open_external("spotify:")
        for _ in range(15):
            time.sleep(1)
            dev = self._device()
            if dev:
                self._api("PUT", "/me/player/play", {"device_id": dev}, body)
                return True
        raise RuntimeError("No Spotify device is open. Start the Spotify app and try again.")

    def start_queue(self, first, rest=()):
        self._gen += 1
        gen = self._gen
        uris = ["spotify:track:" + str(t["id"]) for t in [first] + list(rest)]
        self._play({"uris": uris[:100]})
        log_play(first)

        def fill():
            time.sleep(1)
            for u in uris[100:]:
                if self._gen != gen:
                    return
                try:
                    self._api("POST", "/me/player/queue", {"uri": u})
                except Exception:
                    return

        if len(uris) > 100:
            threading.Thread(target=fill, daemon=True).start()
        return True

    def play_track(self, t):
        return self.start_queue(t, [])

    def _state(self):
        try:
            return self._api("GET", "/me/player", timeout=4) or {}
        except Exception:
            return {}

    def transport(self, action):
        st = self._state()
        if action == "toggle":
            action = "pause" if st.get("is_playing") else "play"
        if action in ("next", "previous"):
            self._api("POST", "/me/player/" + action)
        elif action == "pause":
            self._api("PUT", "/me/player/pause")
        elif action == "play":
            try:
                self._api("PUT", "/me/player/play", body={})
            except NoDevice:
                self._play({})
        elif action == "shuffle":
            self._api("PUT", "/me/player/shuffle", {"state": str(not st.get("shuffle_state", False)).lower()})
        elif action == "repeat":
            self._api("PUT", "/me/player/repeat", {"state": {"off": "context", "context": "track", "track": "off"}[st.get("repeat_state", "off")]})

    def now_playing(self):
        st = self._state()
        it = st.get("item")
        if not it:
            return None
        t = self._t(it)
        t["remaining"] = max(0, int((it.get("duration_ms", 0) - st.get("progress_ms", 0)) / 1000))
        return t

    def queue(self):
        r = self._api("GET", "/me/player/queue")
        return [x for x in (self._t(t) for t in r.get("queue", [])) if x]

    def volume(self):
        v = (self._state().get("device") or {}).get("volume_percent")
        return int(v) if v is not None else None

    def set_volume(self, pct):
        pct = max(0, min(100, int(pct)))
        self._api("PUT", "/me/player/volume", {"volume_percent": pct})
        return pct

    def playlists(self, refresh=False):
        cache = store.read_json("spotify_playlists.json")
        if cache is not None and not refresh:
            return cache
        out, path_, params = [], "/me/playlists", {"limit": 50}
        while path_ and len(out) < 300:
            r = self._api("GET", path_, params)
            out += [{"id": p["id"], "name": p["name"]} for p in r.get("items", []) if p]
            nxt = r.get("next")
            path_, params = (nxt.replace(self.API, "") if nxt else None), None
        store.write_json("spotify_playlists.json", out)
        return out

    def playlist_tracks(self, pl):
        hit = self._cache.get(pl["id"])
        if hit and time.time() - hit[0] < 600:
            return hit[1]
        out, path_, params = [], f"/playlists/{pl['id']}/tracks", {"limit": 100, "fields": "items(track(id,name,artists(name))),next"}
        while path_ and len(out) < 3000:
            r = self._api("GET", path_, params)
            out += [x for x in (self._t(i.get("track")) for i in r.get("items", [])) if x]
            nxt = r.get("next")
            path_, params = (nxt.replace(self.API, "") if nxt else None), None
        self._cache[pl["id"]] = (time.time(), out)
        return out

    def add_to_playlist(self, pl, t):
        self._api("POST", f"/playlists/{pl['id']}/tracks", body={"uris": ["spotify:track:" + str(t["id"])]})
        self._cache.pop(pl["id"], None)
        return "Added in Spotify."

    def remove_from_playlist(self, pl, t):
        self._api("DELETE", f"/playlists/{pl['id']}/tracks", body={"tracks": [{"uri": "spotify:track:" + str(t["id"])}]})
        self._cache.pop(pl["id"], None)
        return "Removed in Spotify."

    def start_hidden(self):
        """Start the Spotify app out of sight (in the tray, no window), so music works without a big window open."""
        import os
        import threading
        if P.process_running("Spotify.exe" if P.WIN else "spotify"):
            return True
        exe = _find_app(["Spotify", "spotify"], [os.path.join(os.environ.get("APPDATA", ""), "Spotify", "Spotify.exe")], "Spotify")
        if _launch_hidden("Spotify", "Spotify.exe", exe, ["--autostart", "--minimized"]):   # Spotify's own 'start quietly' switches
            return True
        if P.WIN:                                                    # the Microsoft Store version's usual name
            try:
                P.spawn(["explorer.exe", r"shell:AppsFolder\SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify"])
                threading.Thread(target=P.hide_windows, args=("Spotify.exe", 40), daemon=True).start()
                return True
            except Exception:
                return False
        return False

    def recent_playlist_times(self):
        out = {}
        for it in self._api("GET", "/me/player/recently-played", {"limit": 50}).get("items", []):
            ctx = it.get("context") or {}
            if ctx.get("type") == "playlist" and ctx.get("uri"):
                pid = ctx["uri"].split(":")[-1]
                out[pid] = max(out.get(pid, 0), _iso(it.get("played_at")))
        return out

    def recent(self):
        out, seen = [], set()
        try:
            for it in self._api("GET", "/me/player/recently-played", {"limit": 50}).get("items", []):
                t = self._t(it.get("track"))
                if t and t["id"] not in seen:
                    seen.add(t["id"]); out.append(t)
        except Exception:
            return hub_history()
        return out[:30]


_PROVIDERS = {"cider": Cider(), "spotify": Spotify(), "none": Provider()}


def provider():
    return _PROVIDERS.get(store.get("music_provider", "none"), _PROVIDERS["none"])
