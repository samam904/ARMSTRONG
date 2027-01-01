"""ARMSTRONG main screen."""
import datetime
import threading
import sys
import os
import time
import urllib.parse
import urllib.request

from rich.text import Text
from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen, Screen
from textual.widgets import Input, Markdown, Static

from armstrong import VERSION
from armstrong.commands import Commands, Reply
from armstrong.core import art, store, themes
from armstrong.core import platform as P
from armstrong.services import music
from armstrong.ui.widgets import Btn, Viz

LAYOUT = """
#arrange-bar { height: auto; width: 100%; padding: 0 1; display: none; }
#controls, #transport { height: 1; width: auto; }
#stats { width: auto; height: 1; }
#np, #vol, #clock { height: 1; width: auto; }
#homerow { width: auto; height: 1; }
#banner { width: auto; height: auto; }
#divider { height: 1; width: 100%; margin: 0 1; }
#log { height: 1fr; padding: 0 1; margin: 0 0 0 0; }
#prompt-row { height: 2; margin: 0 1; }
#prompt-mark { width: 2; }
#controls > Static { width: auto; }
#prompt { width: 1fr; }
#keys { height: 1; padding: 0 1; }
.msg { height: auto; width: 100%; margin: 1 0 0 0; }
.msg.right { align-horizontal: right; }
.bubble { height: auto; width: auto; max-width: 90%; }
.who { height: 1; width: auto; }
.aitext { width: auto; max-width: 85%; height: auto; }
.aimark { width: 2; height: 1; }
.aicode { width: 1fr; height: auto; }
.listbody { height: auto; width: auto; max-width: 100%; }
.helpbox { width: 100%; max-width: 100%; }
.helptable { width: 100%; height: auto; }
"""


class Divider(Static):
    """A full-width line in the accent colour, fading towards the gradient colour."""

    def render(self):
        t = themes.current()
        return themes.fade(["━" * max(1, self.size.width)], t["accent"], t["gradient"] if t["gradient"] != t["primary"] else t["accent"], vertical=False)


class Splash(Screen):
    """The boot screen: your ASCII art, then INITIALIZING."""

    DEFAULT_CSS = ("Splash { align: center middle; } Splash Center { height: auto; } #sp-art { width: auto; height: auto; } "
                   "#sp-load { width: auto; height: 2; margin: 1 0 0 0; }")

    def compose(self):
        from textual.containers import Center
        yield Center(Static("", id="sp-art"))
        yield Center(Static("", id="sp-load"))

    def on_mount(self):
        s, t = store.get("splash", {}), themes.current()
        self.color = s.get("color") if (s.get("color") and not s.get("use_theme", True)) else t["primary"]
        self.lines, self.n, self.step = art.splash_lines(), 0, 0
        self.loader = s.get("show_loader", True)
        self.timer = self.set_interval(0.016, self._tick)

    def _tick(self):
        t = themes.current()
        if self.n < len(self.lines):
            self.n = min(len(self.lines), self.n + max(1, len(self.lines) // 25))
            self.query_one("#sp-art", Static).update(Text("\n".join(self.lines[: self.n]), style=self.color, no_wrap=True))
            return
        if not self.loader or self.step > 14:
            self.timer.stop()
            self.set_timer(0.25, self._close)
            return
        self.step += 1
        pct, filled = round(self.step / 14 * 100), round(self.step / 14 * 16)
        txt = Text(justify="center")
        spin = "|/-\\"[self.step % 4]
        txt.append("[ " + spin + " ] INITIALIZING\n", style=t["secondary"])
        txt.append("[", style=t["dim"])
        txt.append("█" * filled, style=t["primary"])
        txt.append("░" * (16 - filled) + "] ", style=t["dim"])
        txt.append(f"{min(pct, 100):3d}%", style=t["secondary"])
        self.query_one("#sp-load", Static).update(txt)

    def _close(self):
        if self.is_current:            # only ever close itself, once
            self.app.pop_screen()

    def on_key(self, e):
        self.timer.stop()
        self._close()


class SettingsMenu(ModalScreen):
    """The [SETTINGS ▼] drop-down."""

    DEFAULT_CSS = "SettingsMenu { align: right top; } #menu { width: 24; height: auto; margin: 1 2 0 0; } #menu .btn { width: 100%; margin: 0; }"
    ITEMS = [("custom", "Customisation"), ("maker", "Make a widget"), ("startup", "Start & window"), ("music", "Music"), ("home", "Home devices"),
             ("web", "Web & search"), ("model", "AI model"), ("memory", "Memory"), ("mail", "Mail & games"), ("updates", "Updates"), ("help", "Help & commands")]

    def compose(self):
        with Vertical(id="menu", classes="panel"):
            for key, label in self.ITEMS:
                yield Btn(label.upper(), on_press=lambda k=key: self.dismiss(k))

    def on_key(self, e):
        if e.key == "escape":
            self.dismiss(None)

    def on_click(self, e):
        if e.widget is self:
            self.dismiss(None)


class PatchNotes(ModalScreen):
    """Every version's changes, newest first. Scroll with the arrows, PgUp/PgDn or the mouse; Esc closes."""

    DEFAULT_CSS = ("PatchNotes { align: center middle; } #pn-box { width: 90%; max-width: 100; height: 85%; } "
                   "#pn-scroll { height: 1fr; } #pn-foot { height: 1; }")
    BINDINGS = [Binding("escape", "dismiss_notes", show=False), Binding("q", "dismiss_notes", show=False)]

    def compose(self):
        from armstrong import changelog
        with Vertical(id="pn-box", classes="panel"):
            yield Static(Text("PATCH NOTES", style=f"bold {themes.current()['primary']}"), id="pn-title")
            with VerticalScroll(id="pn-scroll"):
                yield Static(changelog.text(VERSION), id="pn-text")
            with Horizontal(id="pn-foot"):
                yield Btn("CLOSE  esc", on_press=self.action_dismiss_notes)
                yield Static("  up/down, PgUp/PgDn or the mouse to scroll", classes="dim")

    def on_mount(self):
        self.query_one("#pn-scroll").focus()

    def action_dismiss_notes(self):
        self.dismiss(None)

    def on_click(self, e):
        if e.widget is self:
            self.dismiss(None)


class ArmstrongApp(App):
    TITLE = "ARMSTRONG"
    CSS = LAYOUT
    BINDINGS = [
        Binding("ctrl+s", "settings", "settings", show=False),
        Binding("ctrl+g", "playlists", "playlists", show=False),
        Binding("f1", "help", "help", show=False),
        Binding("ctrl+q", "quit", "quit", show=False),
        Binding("escape", "stop_ai", "stop", show=False),
        Binding("pageup", "scroll_log(-1)", show=False), Binding("pagedown", "scroll_log(1)", show=False),
    ]

    def __init__(self, skip_splash=False):
        super().__init__()
        self.skip_splash = skip_splash
        self.cmd = Commands(music.provider)
        from armstrong.services.ai import Chat
        from armstrong.session import Session
        self.session = Session(self.cmd, say=self._say_any, open_url=lambda u: self._call_any(self.open_tab, u),
                               widgets_changed=lambda: self._call_any(self.settings_changed))
        self.chat = Chat(self.run_tool)
        self._busy = False
        self._tabs = 0
        self._ai_md = None
        self._ai_text = ""
        self._ai_dirty = False

    # ------------------------------------------------------------------ the shared session (AI tools, start-up jobs)
    def _call_any(self, fn, *a):
        """Run fn on the app's thread, whichever thread we're on now."""
        try:
            self.call_from_thread(fn, *a)
        except RuntimeError:
            fn(*a)

    def _say_any(self, text, kind="system"):
        self._call_any(self.say, text, kind)

    @property
    def _turn_read_mail(self):
        return self.session.turn_read_mail

    @_turn_read_mail.setter
    def _turn_read_mail(self, v):
        self.session.turn_read_mail = v

    @property
    def _turn_read_outside(self):
        return self.session.turn_read_outside

    @_turn_read_outside.setter
    def _turn_read_outside(self, v):
        self.session.turn_read_outside = v

    # ------------------------------------------------------------------ layout
    def compose(self) -> ComposeResult:
        from armstrong.ui import dash as D
        yield Static("", id="arrange-bar", markup=False)
        with D.Dash(id="dash"):
            yield D.Tile("controls", Horizontal(
                Btn("PLAYLISTS ^G", on_press=self.action_playlists, classes="music-only", id="pl-btn"),
                Btn("SETTINGS ▼", on_press=self.action_settings_menu, id="set-btn"),
                Btn("PATCH NOTES", on_press=self.action_patch_notes, id="pn-btn"),
                Btn("UPDATE", on_press=lambda: self._install_update(), id="up-btn", classes="alert"),
                Static("", id="stats", classes="dim"), id="controls"))
            # the music buttons sit on their own row, just under the RAM / GPU monitors
            yield D.Tile("transport", Horizontal(
                Btn("<<", on_press=lambda: self._transport("previous"), classes="music-only"),
                Btn(">||", on_press=lambda: self._transport("toggle"), classes="music-only"),
                Btn(">>", on_press=lambda: self._transport("next"), classes="music-only"),
                Btn("SHUF", on_press=lambda: self._transport("shuffle"), classes="music-only"), id="transport"))
            yield D.Tile("nowplaying", Static("", id="np", classes="accent", markup=False))
            yield D.Tile("volume", Static("", id="vol", markup=False))
            yield D.Tile("visualizer", Viz(id="viz"))
            yield D.Tile("greeting", Static("", id="banner", markup=False))
            yield D.Tile("clock", Static("", id="clock", markup=False))
            yield D.Tile("home", Horizontal(id="homerow"))
            for w in D.custom_widgets():
                yield D.CustomTile(w)
        yield Divider(id="divider")             # accent line between the dashboard and the chat
        yield VerticalScroll(id="log")
        with Horizontal(id="prompt-row"):
            yield Static(">", id="prompt-mark", classes="accent")
            yield Input(placeholder="type a command (try 'help') or just talk", id="prompt")
        yield Static("", id="keys", classes="dim", markup=False)

    def on_mount(self):
        self.arranging = False
        self._picked = None
        self._seen, self._ticks, self._t0, self._last_err = {}, 0, time.time(), ""
        self._diag_timer = self.set_interval(5, self._diag)          # heartbeat for the first minute
        self.set_timer(62, self._diag_timer.stop)
        self.apply_theme()
        self._banner()
        self._keys()
        self._home_buttons()
        safe = bool(os.environ.get("ARMSTRONG_SAFE"))    # 'ARMSTRONG.cmd --safe': nothing running in the background
        self.query_one("#viz", Viz).start(dict(store.get("visualizer", {}), enabled=False) if safe else store.get("visualizer", {}))
        self.refresh_tiles()
        self.set_interval(1.0, self._clock)
        if not safe:
            self.set_interval(2.0, self._poll_music)
            self.set_interval(5.0, self._stats)
            self.set_interval(60.0, P.trim_memory)
            self.set_interval(1800.0, self._weather)
            self._stats(); self._weather(); self._poll_music()
            threading.Thread(target=self._warm_up, daemon=True).start()   # first reply starts straight away
        self._clock()
        self.query_one("#prompt", Input).focus()
        if not store.get("model"):
            self.say("No AI model is chosen yet: commands work, and you can pick a model in Settings > AI model.", "alert")
        self.query_one("#up-btn").display = False          # appears only when an update is waiting
        self.say(f"{store.get('bot_name')} {VERSION} ready. Type 'help' for commands.", "dim")
        last = store.get("last_version")
        if last and last != VERSION:
            self.say(f"Updated from {last} to {VERSION}. Press PATCH NOTES (or type 'patch notes') to see what's new.", "accent")
        if last != VERSION:
            store.save({"last_version": VERSION})
            P.sync_apps_entry(VERSION)
        self._special_day()
        self.set_interval(60.0, self._greeting_check)          # good morning -> afternoon, and special days at midnight
        if safe:
            self.say("SAFE MODE: visualizer, stats, weather and music checks are off.", "alert")
        elif store.get("updates.check_on_start", True):
            self._check_updates(quiet=True)
            self.set_interval(6 * 3600, lambda: self._check_updates(quiet=True))     # long sessions hear about updates too
        if store.get("splash.enabled", True) and not self.skip_splash and not safe:
            self.push_screen(Splash())

    # ------------------------------------------------------------------ start-up check (no typed text is ever recorded)
    async def on_event(self, event):
        from textual import events as E
        if isinstance(event, (E.Key, E.MouseDown)):
            kind = "keys" if isinstance(event, E.Key) else "clicks"
            self._seen[kind] = self._seen.get(kind, 0) + 1
            if self._seen[kind] in (1, 20):
                self._diag()
        await super().on_event(event)

    def _diag(self):
        """Writes last-run.txt in the private folder: versions, what started, and HOW MANY keys/clicks arrived."""
        try:
            import platform as _pf
            import textual
            v = self.query_one("#viz", Viz)
            lines = [f"ARMSTRONG {VERSION}", f"Python {_pf.python_version()} ({sys.executable})", f"{_pf.platform()}", f"Textual {textual.__version__}",
                     f"terminal: WT_SESSION={'yes' if os.environ.get('WT_SESSION') else 'no'} TERM={os.environ.get('TERM', '')}",
                     f"visualizer: {getattr(v.capture, 'status', 'off') if getattr(v, 'capture', None) else 'off'}",
                     f"focused: {self.focused!r}", f"screens: {[type(s).__name__ for s in self.screen_stack]}",
                     f"keys received: {self._seen.get('keys', 0)}   clicks received: {self._seen.get('clicks', 0)}",
                     f"running {time.time() - self._t0:.0f} s, clock ticks {self._ticks}, safe mode {'on' if os.environ.get('ARMSTRONG_SAFE') else 'off'}",
                     f"data folder: {store.home()}"]
            store.write_private(store.path("last-run.txt"), "\n".join(lines) + "\n")
        except Exception:
            pass

    def on_app_blur(self, event):
        for v in self.query(Viz):
            v.paused = True
            if v.capture:
                v.capture.paused = True

    def on_app_focus(self, event):
        for v in self.query(Viz):
            v.paused = False
            if v.capture:
                v.capture.paused = False

    def apply_theme(self):
        self.stylesheet.add_source(themes.css(), read_from=("armstrong", "theme"), is_default_css=False)
        try:
            self.stylesheet.reparse()
        except Exception:
            pass
        self.refresh_css(animate=False)
        try:
            self._banner()
        except Exception:
            pass

    def _tile(self, tid):
        return self.query_one("#tile-" + tid)

    def refresh_tiles(self):
        """Show only what the user has set up (and not hidden). Music/home bits vanish when not set up."""
        from armstrong.services import home
        from armstrong.ui import dash as D
        hide = D.hidden()
        music_on = music.provider().name != "none"
        for b in self.query(".music-only"):
            b.display = music_on
        self._size_controls()
        np_live = music_on and bool(getattr(self, "_np_live", False))
        show = {
            "controls": True,
            "transport": music_on and "transport" not in hide,
            "nowplaying": np_live and "nowplaying" not in hide,
            "volume": np_live and "volume" not in hide,
            "visualizer": bool(store.get("visualizer.enabled", True)) and "visualizer" not in hide,
            "greeting": "greeting" not in hide,
            "clock": "clock" not in hide,
            "home": home.enabled() and bool(home.devices()) and "home" not in hide,
        }
        for tid, on in show.items():
            self._tile(tid).display = on or (self.arranging and tid not in ("home",) and (tid not in ("nowplaying", "volume") or music_on))
        for t in self.query(D.CustomTile):
            t.display = t.tid not in hide
        self.call_after_refresh(self.query_one("#dash").relayout)

    def _size_controls(self):
        """Set the controls row's width from its contents (auto-width can lag behind changing text)."""
        for ctl in (self.query_one("#controls"), self.query_one("#transport")):
            total = 0
            for w in ctl.children:
                if w.display:
                    total += len(w.label_text) + 3 if isinstance(w, Btn) else len(str(w.render()))
            ctl.styles.width = max(1, total)

    def _banner(self):
        t = themes.current()
        from armstrong.ui import dash as D
        if D.compact:        # small window: the same ASCII art in a smaller font, leaving the right side for music
            try:
                music_on = music.provider().name != "none" and "transport" not in D.hidden()     # same test as the music tiles
            except Exception:
                music_on = False
            reserve = min(34, self.size.width // 2) if music_on else 2
            room = max(24, self.size.width - 4 - reserve) if self.size.width else 60
        else:
            room = max(30, self.size.width - 28) if self.size.width else 200      # leave space for the visualizer
        lines = art.greeting(room, compact=D.compact).splitlines()
        D.banner_rows = len(lines)
        self.query_one("#banner", Static).update(themes.fade(lines, t["primary"], t["gradient"]))
        self.query_one("#divider").refresh()

    def on_resize(self, event):
        from armstrong.ui import dash as D
        was, D.compact = D.compact, D.is_compact(self.size.width, self.size.height)
        self._banner()
        self._control_labels()
        if was != D.compact:
            try:
                self.refresh_tiles()
            except Exception:
                pass

    def _special_day(self):
        from armstrong.core import events
        try:
            msg = events.say_once()
        except Exception:
            msg = None
        if msg:
            self.say(msg, "accent")

    def _greeting_check(self):
        from armstrong.core import events
        try:
            now = events.banner_text()
        except Exception:
            return
        if now != getattr(self, "_greeting_was", None):
            self._greeting_was = now
            self._banner()
            self.query_one("#dash").relayout()
        self._special_day()

    def _control_labels(self):
        """Shorter button labels in a small window, so the top row doesn't crowd the greeting."""
        from armstrong.ui import dash as D
        small = D.compact
        for bid, big, little in (("#pl-btn", "PLAYLISTS ^G", "PLAYLISTS"), ("#set-btn", "SETTINGS ▼", "SETTINGS▼"), ("#pn-btn", "PATCH NOTES", "NOTES")):
            try:
                b = self.query_one(bid, Btn)
                want = little if small else big
                if b.label_text != want:
                    b.set_label(want)
            except Exception:
                pass
        try:
            self._size_controls()
        except Exception:
            pass

    def _keys(self):
        self.query_one("#keys", Static).update("^S settings   ^G playlists   PgUp/PgDn scroll   F1 help   ^Q quit")

    def _home_buttons(self):
        from armstrong.services import home
        row = self.query_one("#homerow", Horizontal)
        row.remove_children()
        if home.enabled():
            devs = [d for d in home.devices() if d["type"] != "scene" and not d.get("hidden")][:5]
            row.mount_all(([Btn("HOME", on_press=self.open_home)] if home.devices() else [])
                          + [Btn(d["name"].upper()[:14], on_press=lambda i=d["id"]: self._bg(lambda: home.control("id:" + i, "toggle"), notify=True)) for d in devs]
                          + ([Btn("ALL OFF", on_press=lambda: self._bg(lambda: home.control("all", "off"), notify=True))] if devs else []))

    # ------------------------------------------------------------------ HUD updates
    def _clock(self):
        self._ticks = getattr(self, "_ticks", 0) + 1
        g = art.greeting_text()
        if g != getattr(self, "_greeting_now", g):      # morning -> afternoon -> evening -> night, live
            self._banner()
        self._greeting_now = g
        w = getattr(self, "_weather_txt", "")
        self.query_one("#clock", Static).update(datetime.datetime.now().strftime("%a %d %b  %H:%M") + (f"  |  {w}" if w else ""))

    def _stats(self):
        def get():
            pct, _ = P.memory()
            _, _, util = P.gpu() if not getattr(self, "_no_gpu", False) else (None, None, None)
            if util is None:
                self._no_gpu = True
            from armstrong.ui import dash as D
            sep = " " if D.compact else "  |  "
            return ("RAM " + (f"{pct}%" if pct is not None else "--")) + (f"{sep}GPU {util}%" if util is not None else "")
        def show(txt):
            self.query_one("#stats", Static).update(txt)
            self._size_controls()
            self.query_one("#dash").relayout()
        self._bg(get, show)

    @work(thread=True, exclusive=True, group="weather")
    def _weather(self):
        if not store.get("weather", True):
            return
        try:
            town = store.get("weather_location", "").strip()
            loc = urllib.parse.quote(town)
            raw = urllib.request.urlopen(urllib.request.Request(f"https://wttr.in/{loc}?format=%l|%C|%t", headers={"User-Agent": "curl"}), timeout=6).read().decode().strip()
            place, cond, temp = raw.split("|")
            c = cond.lower()
            sym = "*" if "snow" in c else "!" if "thunder" in c else "~" if ("rain" in c or "drizzle" in c or "shower" in c) else "=" if ("cloud" in c or "overcast" in c or "fog" in c or "mist" in c) else "o"
            where = ""
            if store.get("weather_show_place", False):
                where = (town or place).split(",")[0].strip().title()[:24]
            self._weather_txt = (f"{where}  " if where else "") + f"{sym} {temp.lstrip('+')}"
        except Exception:
            self._weather_txt = ""

    @work(thread=True, exclusive=True, group="np")
    def _poll_music(self):
        m = music.provider()
        if m.name == "none":
            self.call_from_thread(self._show_np, None, None)
            return
        try:
            np = m.now_playing()
            vol = m.volume() if np else None
        except Exception:
            np, vol = None, None
        self.call_from_thread(self._show_np, np, vol)

    def _show_np(self, np, vol):
        npw, volw = self.query_one("#np", Static), self.query_one("#vol", Static)
        live = bool(np)
        if live != getattr(self, "_np_live", None):
            self._np_live = live
            self.refresh_tiles()
        if not np:
            self._np_full = self._np_shown = None
            return
        r = int(np.get("remaining", 0))
        self._np_full = (f"♪ {np['title']} - {np['artist']}", f"  [-{r // 60:02d}:{r % 60:02d}]")
        self._fit_np()
        if vol is not None:
            t = themes.current()
            f = max(0, min(10, round(vol / 10)))
            txt = Text()
            txt.append("VOL [-] [", style=t["secondary"])
            txt.append("█" * f, style=t["primary"])
            txt.append("░" * (10 - f), style=t["dim"])
            txt.append(f"] [+] {vol:3d}%", style=t["secondary"])
            volw.update(txt)
        self.call_after_refresh(self.query_one("#dash").relayout)

    def _fit_home(self):
        """The home buttons fit the free space on their row (small windows): HOME always shows (it opens the full home
        panel), then ALL OFF, then as many devices as fit."""
        from armstrong.ui import dash as D
        try:
            dash, tile, row = self.query_one("#dash"), self.query_one("#tile-home"), self.query_one("#homerow", Horizontal)
        except Exception:
            return
        kids = [b for b in row.children if isinstance(b, Btn)]
        show = [True] * len(kids)
        wid = lambda: sum(len(b.label_text) + 3 for b, s in zip(kids, show) if s)
        if tile.display and len(kids) >= 2 and not getattr(self, "arranging", False):
            edge = dash.size.width or self.size.width
            for t in dash.query(D.Tile):
                if t is tile or not t.display or isinstance(t, D.CustomTile) or not t.outer_size.width:
                    continue
                if t.ox > tile.ox and t.oy <= tile.oy < t.oy + (t.outer_size.height or 1):
                    edge = min(edge, t.ox)
            room = edge - 1 - tile.ox
            i = len(kids) - 2
            while wid() > room and i >= 1:
                show[i] = False
                i -= 1
            if wid() > room:
                show[-1] = False
        for b, s in zip(kids, show):
            if b.display != s:
                b.display = s
        w = max(1, wid())
        if kids and getattr(self, "_home_w", None) != (id(row), w):
            self._home_w = (id(row), w)
            row.styles.width = w

    def _fit_np(self):
        """Keep the now-playing line inside the free space on its row, so a long song name never runs into the
        date, weather or greeting. The song name is shortened with '…'; the time left always stays."""
        from rich.cells import cell_len, set_cell_size
        from armstrong.ui import dash as D
        full = getattr(self, "_np_full", None)
        if not full:
            return
        song, left = full
        try:
            dash, tile = self.query_one("#dash"), self.query_one("#tile-nowplaying")
        except Exception:
            return
        width, edge = dash.size.width or self.size.width, 0
        for t in dash.query(D.Tile):
            if t is tile or not t.display or D.position(t.tid).get("anchor") != "left":
                continue
            h = t.outer_size.height or 1
            if t.oy <= tile.oy < t.oy + h:
                edge = max(edge, t.ox + (t.outer_size.width or 0))
        room = max(14, min(70, width - 1 - edge - 3)) - cell_len(left)
        if cell_len(song) > room:
            song = set_cell_size(song, max(1, room - 1)) + "…"
        shown = song + left
        if shown != getattr(self, "_np_shown", None):
            self._np_shown = shown
            self.query_one("#np", Static).update(shown)

    def on_click(self, e):
        if getattr(self, "arranging", False):
            return
        if e.widget is not None and e.widget.id == "vol":
            x = e.x
            m = music.provider()
            if 4 <= x <= 6:
                self._bg(lambda: m.set_volume((m.volume() or 50) - 10))
            elif 18 <= x <= 22:
                self._bg(lambda: m.set_volume((m.volume() or 50) + 10))
            elif 9 <= x <= 18:
                self._bg(lambda: m.set_volume((x - 9) * 11))

    def _transport(self, action):
        self._bg(lambda: music.provider().transport(action), notify=False)

    # ------------------------------------------------------------------ background helper
    def _bg(self, fn, then=None, notify=False):
        def back(f, *a, **k):
            try:
                self.call_from_thread(f, *a, **k)
            except Exception:
                pass                    # ARMSTRONG was closed while this was still running: nothing to show it on
        def run():
            try:
                res = fn()
            except Exception as ex:
                res = None
                back(self.notify, str(ex), severity="warning")
            if then:
                back(then, res)
            elif notify and isinstance(res, str):
                back(self.notify, res)
        threading.Thread(target=run, daemon=True).start()

    # ------------------------------------------------------------------ chat log
    def _align(self, who):
        return store.get("align_ai" if who == "ai" else "align_user", "left")

    def say(self, text, kind="system"):
        t = themes.current()
        style = {"system": t["secondary"], "dim": t["dim"], "alert": t["alert"], "user": t["secondary"]}.get(kind, t["primary"])
        right = self._align("user") == "right" if kind == "user" else False    # app notices stay on the left
        prefix = "> " if kind == "user" else ""
        body = Static(Text(prefix + text, style=style), classes="bubble")
        self._append(Horizontal(body, classes="msg" + (" right" if right else "")))
        return body

    def show_reply(self, r: Reply):
        t = themes.current()
        right = self._align("ai") == "right"
        parts = []
        if r.title or r.items:
            txt = Text()
            if r.title:
                txt.append(r.title + ("\n" if r.items else ""), style=f"bold {t['secondary']}")
            w = len(str(len(r.items or [])))
            items = list(r.items or [])
            width = max(30, (self.query_one("#log").size.width or self.size.width) - 8)
            cols = 1 if not getattr(r, "grid", False) or len(items) < 5 else max(1, min(4, width // 20))
            if cols > 1:
                # a grid, read left to right: the first row is the most recent
                cw = width // cols
                for i, it in enumerate(items, 1):
                    from rich.cells import cell_len, set_cell_size     # emoji take two columns: measure what's on screen
                    name = str(it)
                    room = cw - w - 4
                    if cell_len(name) > room:
                        name = set_cell_size(name, max(1, room - 1)) + "…"
                    txt.append(f" {i:>{w}}. ", style=t["secondary"])
                    txt.append(set_cell_size(name, room) if i % cols and i < len(items) else name, style=t["primary"])
                    if i % cols == 0 and i < len(items):
                        txt.append("\n")
            else:
                for i, it in enumerate(items, 1):
                    txt.append(f" {i:>{w}}. ", style=t["secondary"])
                    txt.append(str(it) + ("\n" if i < len(items) else ""), style=t["primary"])
            parts.append(Static(txt, classes="listbody"))
        if r.text:
            parts.append(Static(Text(r.text, style=t["primary"]), classes="listbody"))
        if parts:
            self._append(Horizontal(Vertical(*parts, classes="bubble"), classes="msg" + (" right" if right else "")))

    def _append(self, w):
        log = self.query_one("#log", VerticalScroll)
        log.mount(w)
        kids = list(log.children)
        if len(kids) > 150:  # keep memory flat in long sessions
            for k in kids[:len(kids) - 150]:
                k.remove()
        log.scroll_end(animate=False)

    # ------------------------------------------------------------------ input
    @on(Input.Submitted, "#prompt")
    def _submit(self, e):
        text = e.value.strip()
        e.input.value = ""
        if not text:
            return
        self.say(text, "user")
        if Commands.is_command(text):
            self._run_command(text)
        elif self._busy:
            self.say("Still thinking about the last message... (press Esc to stop it)", "dim")
        else:
            self._run_ai(text)

    @work(thread=True)
    def _run_command(self, text):
        r = self.cmd.handle(text)
        if r is None:
            self.call_from_thread(self._run_ai, text)
            return
        self.call_from_thread(self._after_command, r)

    def _after_command(self, r):
        if r.action == "open_url":
            self.open_tab(url=r.arg)
        elif r.action == "web_search":
            self.open_tab(query=r.arg)
        elif r.action == "mailbox":
            self.open_mailbox()
        elif r.action == "home":
            self.open_home()
        elif r.action == "settings":
            self.open_settings(r.arg)
        elif r.action == "widgets_changed":
            self.settings_changed()
        elif r.action == "model_switch":
            self._switch_model(r.arg)
        elif r.action == "patch_notes":
            self.action_patch_notes()
        elif r.action == "clear":
            self.query_one("#log").remove_children()
            self.chat.reset()
        elif r.action == "quit":
            self.exit()
        elif r.action == "update":
            self._check_updates()
        elif r.action == "restart":
            self.restart_app()
        elif r.action == "update_install":
            self._install_update()
        elif r.action == "desktop_install":
            self._desktop_install()
        elif r.action == "brain_setup":
            self._brain_setup(r.arg or "")
        elif r.action == "brain_move":
            self._brain_move(r.arg)
        elif r.action == "arrange":
            self.action_arrange()
        elif r.action == "timer":
            secs, label = r.arg
            self.set_timer(secs, lambda: (self.bell(), self.notify(f"{label}: time's up!", title="TIMER", timeout=30),
                                          self.say(f"TIMER: {label} - time's up!", "alert")))
        elif r.action in ("theme", "renamed", "refresh"):
            self.settings_changed()
        if r.action == "help":
            from armstrong.commands import help_table
            self._append(Horizontal(Vertical(Static(Text("COMMANDS", style=f"bold {themes.current()['secondary']}")),
                                             Static(help_table(), classes="helptable"), classes="bubble helpbox"), classes="msg"))
            return
        if r.text or r.items or r.title:
            self.show_reply(r)

    # ------------------------------------------------------------------ AI
    def _available(self):
        return self.session.available()

    def _run_ai(self, text):
        self._busy = True
        t = themes.current()
        right = self._align("ai") == "right"
        # the assistant's replies: no name label, a < marker pointing at them, and a slightly darker colour than yours
        self._ai_color = themes.mix(t["primary"], t["background"], 0.3)
        self._ai_md = Static(Text("...", style=self._ai_color), classes="aitext")
        mark = Static(Text(" <" if right else "< ", style=f"bold {t['secondary']}"), classes="aimark")
        self._ai_text, self._ai_dirty, self._ai_status, self._think_words = "", False, "*...*", 0
        self._ai_row = Horizontal(*([self._ai_md, mark] if right else [mark, self._ai_md]), classes="msg" + (" right" if right else ""))
        self._append(self._ai_row)
        self._ai_timer = self.set_interval(0.12, self._flush_ai)
        self._ai_worker(text)

    def _flush_ai(self):
        if self._ai_dirty and self._ai_md is not None:
            self._ai_dirty = False
            self._ai_md.update(Text(self._ai_text or self._ai_status.strip("*"), style=self._ai_color))
            self.query_one("#log").scroll_end(animate=False)

    @work(thread=True)
    def _ai_worker(self, text):
        def on_text(chunk):
            self._ai_text += chunk
            self._ai_dirty = True

        def on_think(chunk):
            self._think_words += len(chunk.split())
            self._ai_status = f"*thinking... ({self._think_words} words so far; Esc stops)*"
            self._ai_dirty = True

        self.chat.on_think = on_think
        self.session.new_turn()
        from armstrong.services import models as _m
        model = store.get("model")
        if model and _m.ollama_running() and not _m.loaded(model):
            self._ai_status = "*loading the AI into memory (the first reply after a break takes 10-30 seconds)...*"
            self._ai_dirty = True

        def on_tool(name, args):
            self._ai_text += f"\n\n`> {name}`\n\n" if not self._ai_text else ""
            self._ai_dirty = True

        started = time.time()
        try:
            msg = self.chat.turn(text, self._available(), on_text, on_tool)
            if msg:
                self._ai_text = msg
        except Exception as ex:
            self._ai_text = f"Something went wrong talking to the AI: {ex}"
        # a model that 'thinks' even when told not to: say why it was slow, once per session, and offer the fix
        if self._think_words > 60 and not store.get("think", False) and not getattr(self, "_told_thinking", False):
            self._told_thinking = True
            secs = int(time.time() - started)
            alt = _m.fast_alternative(model or "")
            note = (f"That took {secs} s because this model always writes about {self._think_words:,} words of hidden 'thinking' before answering. "
                    + (f"A version that answers straight away is available ({alt}): type 'model fast' to switch. Same abilities, a one-time download."
                       if alt else "Pick a model without thinking in Settings > AI model for faster replies."))
            self.call_from_thread(self.say, note, "alert")
        self._ai_dirty = True
        self.call_from_thread(self._ai_done)

    def action_scroll_log(self, pages):
        if self.screen is self.screen_stack[0]:
            log = self.query_one("#log")
            log.scroll_to(y=log.scroll_y + pages * max(3, log.size.height - 2), animate=False)

    def action_stop_ai(self):
        if self._busy:
            self.chat.cancelled = True
            self._ai_status = "*(stopped)*"
            self._ai_dirty = True

    def _music_background(self):
        """Keep Cider / Spotify running out of sight, so music commands work without their window open."""
        self.session.music_background()

    def _warm_up(self):
        self.session.warm_up(lambda tag, auto: self._call_any(self._switch_model, tag, auto))

    def _ai_done(self):
        self._flush_ai()
        self._ai_timer.stop()
        if not self._ai_text.strip():
            self._ai_md.update(Text("(no reply)", style=self._ai_color))
        elif "```" in self._ai_text:
            # code: show it properly formatted (and click-to-copy), full width
            md = Markdown(self._ai_text, classes="aicode")
            self._ai_row.mount(md, after=self._ai_md)
            self._ai_md.remove()
            self._ai_md = md
        self._busy = False

    def run_tool(self, name, a):
        """Runs in the AI worker thread. The tools and their privacy locks are shared with the desktop app (session.py)."""
        return self.session.run_tool(name, a)

    # ------------------------------------------------------------------ tabs, settings, updates
    def open_tab(self, url=None, query=None):
        from armstrong.ui.webview import WebScreen
        self.push_screen(WebScreen(query=query, url=url))

    def open_mailbox(self):
        from armstrong.services import mail
        if not mail.configured():
            return self.say("No email account is set up yet. Add one in Settings > Mail & games.", "alert")
        from armstrong.ui.mailbox import MailboxScreen
        self.push_screen(MailboxScreen())

    def open_home(self):
        from armstrong.services import home
        if not home.enabled():
            return self.say("HOME is switched off or not set up. Set it up in Settings > Home devices.", "alert")
        from armstrong.ui.homepanel import HomeScreen
        self.push_screen(HomeScreen())

    def action_arrange(self):
        from armstrong.ui import dash as D
        self.arranging = not self.arranging
        bar = self.query_one("#arrange-bar", Static)
        for t in self.query(D.Tile):
            t.set_class(self.arranging, "-arrange")
            t.remove_class("-picked")
        self._picked = None
        if self.arranging:
            th = themes.current()
            bar.update(Text("ARRANGE MODE  drag any widget with the mouse, or click one and use the arrow keys.  "
                            "ENTER or ESC = done.  R = reset to the default layout.", style=f"bold {th['background']} on {th['primary']}"))
        bar.display = self.arranging
        self.refresh_tiles()
        if not self.arranging:
            self.query_one("#prompt", Input).focus()
            self.notify("Layout saved.")

    def select_tile(self, tile):
        if self._picked is not None:
            self._picked.remove_class("-picked")
        self._picked = tile
        tile.add_class("-picked")

    def on_key(self, e):
        if not getattr(self, "arranging", False):
            return
        e.stop()
        e.prevent_default()
        if e.key in ("enter", "escape"):
            self.action_arrange()
        elif e.key == "r":
            from armstrong.ui import dash as D
            D.reset_layout()
            self.refresh_tiles()
        elif self._picked is not None and e.key in ("left", "right", "up", "down"):
            dx, dy = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}[e.key]
            self._picked.move_to(self._picked.ox + dx, self._picked.oy + dy)
            self._picked.save()

    def action_playlists(self):
        self.say("playlist", "user")
        self._run_command("playlist")

    def action_help(self):
        self._run_command("help")

    @work(thread=True, exclusive=True, group="model")
    def _switch_model(self, tag, auto=False):
        from armstrong.services import models as _m
        old = store.get("model") or ""
        if getattr(self, "_switching", False):
            return
        self._switching = True
        t = themes.current()
        line = {}
        state = {"t0": time.time(), "last": 0.0, "b0": 0}

        def show(text, kind="dim"):
            if "w" in line:
                line["w"].update(Text(text, style={"dim": t["dim"], "alert": t["alert"], "accent": t["accent"]}.get(kind, t["dim"])))
            else:
                line["w"] = self.say(text, kind)

        def prog(done, total, status):
            now = time.time()
            if now - state["last"] < 0.5 and done < total:
                return
            state["last"] = now
            if total and done:
                secs = max(0.5, now - state["t0"])
                speed = done / secs
                left = (total - done) / speed if speed else 0
                txt = (f"Downloading the fast version: {done / 1024 ** 3:.1f} of {total / 1024 ** 3:.1f} GB ({done * 100 // total}%), "
                       f"{speed / 1024 ** 2:.0f} MB/s, about {max(1, int(left // 60))} min left. You can keep chatting meanwhile.")
            else:
                txt = f"Downloading the fast version: {status or 'starting'}..."
            self.call_from_thread(show, txt)
        try:
            if not _m.ollama_running() and not _m.start_ollama():
                raise RuntimeError(_m.start_problem_text())
            if not any(m == tag for m in _m.installed()):
                self.call_from_thread(show, "Downloading the fast version: connecting...")
                _m.pull(tag, prog)
        except Exception as ex:
            self.call_from_thread(show, f"Couldn't download {tag}: {ex}" + (" ARMSTRONG will try again next time it starts." if auto else ""), "alert")
            self._switching = False
            return
        store.save({"model": tag, "previous_model": ""})
        self.chat.reset()
        # the old one is the same model in its slow 'thinking' form: remove it so it doesn't waste 6 GB
        removed = ""
        if old and _m.fast_alternative(old) == tag:
            try:
                _m.delete(old)
                removed = f" The slow version was removed to free its space."
            except Exception:
                store.save({"previous_model": old})
                removed = " Type 'model delete old' to free the slow version's space."
        self.call_from_thread(show, f"Done: now using the fast version ({tag}). Same abilities, much quicker replies.{removed}", "accent")
        self._switching = False
        from armstrong.services.ai import ctx_size
        try:
            _m.warm_up(tag, store.get("keep_alive", "30m"), ctx_size())
        except Exception:
            pass

    def action_patch_notes(self):
        self.push_screen(PatchNotes())

    def action_settings_menu(self):
        self.push_screen(SettingsMenu(), lambda k: k and self.open_settings(k))

    def action_settings(self):
        self.open_settings(None)

    def open_settings(self, section):
        from armstrong.ui.settings import SettingsScreen
        self.push_screen(SettingsScreen(section), lambda _: self.settings_changed())

    async def _remount_tile(self, tile, w):
        from armstrong.ui import dash as D
        await tile.remove()
        await self.query_one("#dash").mount(D.CustomTile(w))
        self.refresh_tiles()

    def settings_changed(self):
        from armstrong.ui import dash as D
        self.apply_theme()
        self._weather()
        self._banner()
        self._home_buttons()
        self.query_one("#viz", Viz).start(store.get("visualizer", {}))
        dash = self.query_one("#dash")
        have = {t.tid for t in self.query(D.CustomTile)}
        want = {w["id"]: w for w in D.custom_widgets()}
        strip = lambda w: {k: v for k, v in w.items() if k != "_last"}
        for t in list(self.query(D.CustomTile)):
            if t.tid not in want:                                            # deleted
                t.remove()
            elif strip(t.w) != strip(want[t.tid]):                           # changed in the maker
                nw = want[t.tid]
                if (nw.get("kind"), nw.get("every")) == (t.w.get("kind"), t.w.get("every")):
                    t.w, t.tick, t._shown = nw, 0, None                      # same timers: just redraw it
                    t.paint()
                else:
                    self.run_worker(self._remount_tile(t, nw))               # new timers: swap the tile
        new = [D.CustomTile(w) for wid, w in want.items() if wid not in have]
        if new:
            dash.mount_all(new)
        self.refresh_tiles()
        if getattr(self, "_arrange_after_settings", False):
            self._arrange_after_settings = False
            self.action_arrange()

    @work(thread=True, exclusive=True, group="update")
    def _check_updates(self, quiet=False):
        from armstrong.services import updater
        newer, m = updater.check()
        if newer:
            self.call_from_thread(self._update_waiting, m)
        elif not quiet:
            self.call_from_thread(self.say, m if isinstance(m, str) else f"You're on the latest version ({VERSION}).", "system")

    def _update_waiting(self, m):
        """Tell the user a new version is out: a line in the chat, a pop-up, and an UPDATE button in the top bar."""
        if getattr(self, "_announced_update", None) == m["version"]:
            return
        self._announced_update = m["version"]
        notes = f" {m['notes']}" if m.get("notes") else ""
        self.say(f"ARMSTRONG {m['version']} is out.{notes} Press UPDATE at the top (or type 'update') to install it; it restarts by itself.", "alert")
        self.notify(f"ARMSTRONG {m['version']} is available. Press UPDATE to install it.", title="Update available", severity="warning", timeout=12)
        try:
            b = self.query_one("#up-btn", Btn)
            b.update("[UPDATE] ")            # short, so the top bar still fits the medium window with music controls
            b.display = True
            self.refresh_tiles()
        except Exception:
            pass

    @work(thread=True, exclusive=True, group="update")
    def _install_update(self):
        """Check GitHub, download, install and restart, all in one go."""
        from armstrong.services import updater
        self.call_from_thread(self.say, "Checking for updates...", "dim")
        newer, m = updater.check()
        if not newer:
            self.call_from_thread(self.say, m if isinstance(m, str) else f"You're on the latest version ({VERSION}).", "system")
            return
        last = [-25]

        def prog(p):
            if p >= last[0] + 25 or p == 100:
                last[0] = p
                self.call_from_thread(self.say, f"Downloading ARMSTRONG {m['version']}... {p}%", "dim")
        try:
            updater.apply(m, prog)
        except Exception as ex:
            self.call_from_thread(self.say, f"Update failed, nothing was changed: {ex}", "alert")
            return
        self.call_from_thread(self.say, f"Updated to {m['version']}. Restarting...", "accent")
        time.sleep(1.5)
        self.call_from_thread(self.restart_app)

    @work(thread=True, exclusive=True, group="brain")
    def _brain_setup(self, arg=""):
        """ARMSTRONG's own engine: llama.cpp + the small and main models, tested, then switched over. One chat line
        shows the progress and is updated in place."""
        from armstrong.services import brain
        line = [None]
        last = {"text": "", "at": 0.0}

        def show(text, kind="dim"):
            t = themes.current()
            if line[0] is None:
                line[0] = self.say(text, kind)
            else:
                line[0].update(Text(text, style=t["dim"] if kind == "dim" else t["primary"]))

        def prog(text, pct=None):
            shown = text + (f"  {pct}%" if pct is not None else "")
            if shown != last["text"] and (time.time() - last["at"] > 0.5 or pct in (None, 100)):
                last.update(text=shown, at=time.time())
                self.call_from_thread(show, shown)
        ok, msg = brain.run_setup(prog, update_runtime=(arg == "update"))
        self.call_from_thread(self.say, msg, "accent" if ok else "alert")
        if ok:
            self.call_from_thread(self.settings_changed)

    @work(thread=True, exclusive=True, group="brain")
    def _brain_move(self, folder):
        from armstrong.services import brain
        try:
            msg = brain.move_to(folder)
        except Exception as ex:
            msg = f"Couldn't move the engine's files: {ex}"
        self.call_from_thread(self.say, msg, "accent")

    @work(thread=True, exclusive=True, group="desktop")
    def _desktop_install(self):
        """Terminal -> desktop app: download it, install it next to ARMSTRONG, make shortcuts, open it."""
        from armstrong.services import updater
        last = [-25]

        def prog(p):
            if p >= last[0] + 25 or p == 100:
                last[0] = p
                self.call_from_thread(self.say, f"Downloading the desktop app... {p}%", "dim")
        try:
            msg = updater.desktop_upgrade(prog)
        except Exception as ex:
            msg = f"The desktop app couldn't be installed, nothing was changed: {ex}"
        ok = updater.desktop_installed() and msg.startswith("Desktop app")
        self.call_from_thread(self.say, msg, "accent" if ok else "alert")
        if ok:
            self.call_from_thread(self.say, updater.desktop_open(), "dim")

    def restart_app(self):
        """Open a fresh ARMSTRONG (the same way its shortcut does), then close this one."""
        if P.WIN:
            start = os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs\ARMSTRONG.lnk")
            from armstrong.services.updater import APP
            target = start if os.path.exists(start) else str(APP / "ARMSTRONG.cmd")
            try:
                os.startfile(target)  # type: ignore[attr-defined]
            except OSError:
                self.say("Updated. Please open ARMSTRONG again to use the new version.", "alert")
                return
            self.exit()
        else:
            self.say("Updated. Close and reopen ARMSTRONG to use the new version.", "alert")


def _install_copy_on_click():
    """Click any code/command block in a reply to copy it (Ctrl+C also copies selected text)."""
    try:
        from textual.widgets._markdown import MarkdownFence

        def on_click(self, event):
            code = getattr(self, "code", "") or ""
            if code:
                self.app.copy_to_clipboard(code)
                self.app.notify("Copied to the clipboard.")
        MarkdownFence.on_click = on_click
    except Exception:
        pass


def run(skip_splash=False):
    from armstrong.core import window
    window.on_start(store.settings())
    _install_copy_on_click()
    ArmstrongApp(skip_splash=skip_splash).run()
