"""The settings menu."""
import os
import sys
import threading
from pathlib import Path

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Grid, Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Checkbox, Collapsible, ContentSwitcher, Input, Label, ListItem, ListView, ProgressBar, RadioButton, RadioSet, Static, TextArea

from armstrong import VERSION, setup_texts
from armstrong.commands import help_table
from armstrong.core import art, store, themes
from armstrong.services import audio, home, mail, memory, models, music, steam, updater
from armstrong.services import widgets as WG
from armstrong.core import platform as P
from armstrong.ui import dash as D
from armstrong.ui.widgets import Btn, KeyCapture, Swatch, TextSlider, Viz, XCheckbox, XRadio

# old section names (from older shortcuts and the setup wizard) -> the tab and the part of it to scroll to
ALIASES = {"main": "look", "widgets": "widgets", "visualizer": "viz", "splash": "splash", "maker": "maker"}
JUMPS = [("look", "THEME"), ("widgets", "WIDGETS"), ("maker", "MAKE A WIDGET"), ("mine", "YOUR WIDGETS"),
         ("splash", "START-UP SCREEN"), ("viz", "VISUALIZER"), ("names", "NAMES & WEATHER")]
SECTIONS = [("custom", "CUSTOMISATION"), ("startup", "START & WINDOW"), ("music", "MUSIC"),
            ("home", "HOME DEVICES"), ("web", "WEB & SEARCH"), ("model", "AI MODEL"), ("memory", "MEMORY"), ("mail", "MAIL & GAMES"), ("updates", "UPDATES"), ("help", "HELP & COMMANDS")]


def section_status():
    """[X] = on / set up, [-] = off / not set up. None = no status (help)."""
    s = store.settings()
    prov = s["music_provider"]
    if prov == "cider":
        music_ok = bool(store.get_secret("cider_token"))
    elif prov == "spotify":
        music_ok = bool((store.get_secret("spotify_tokens") or {}).get("refresh_token"))
    else:
        music_ok = prov != "none" and music.provider().ready()[0]
    return {"custom": True, "startup": None, "music": music_ok,
            "home": s["home_enabled"] and bool(home.devices()), "model": bool(s["model"]) or (s.get("engine") == "native" and bool((s.get("brain") or {}).get("models", {}).get("main"))), "mail": mail.configured(),
            "web": bool(s["web"]["overview"] and (s["model"] or s.get("engine") == "native")),
            "updates": bool(updater.channel_url()), "help": None, "memory": memory.enabled()}


def nav_label(key, label, st):
    mark = "   " if st.get(key) is None else ("[X]" if st[key] else "[-]")
    return f"{mark} {label}"


def H(text):
    return Static(text, classes="title")


def note(text):
    return Static(text, classes="dim", markup=False)


def row(*kids, **kw):
    r = Horizontal(*kids, **kw)
    r.styles.height = "auto"
    return r


def radios(id_, options, current):
    return RadioSet(*[XRadio(label, value=(key == current), id=f"{id_}--{key}") for key, label in options], id=id_)


def radio_key(event):
    return (event.pressed.id or "").split("--", 1)[-1]


class SettingsScreen(ModalScreen):
    # scroll the page on the right from the keyboard, whatever has the focus
    BINDINGS = [Binding("pageup", "scroll_body(-1)", show=False, priority=True), Binding("pagedown", "scroll_body(1)", show=False, priority=True),
                Binding("ctrl+up", "scroll_body(-0.2)", show=False, priority=True), Binding("ctrl+down", "scroll_body(0.2)", show=False, priority=True),
                Binding("ctrl+home", "scroll_end(0)", show=False, priority=True), Binding("ctrl+end", "scroll_end(1)", show=False, priority=True)]

    def action_scroll_body(self, pages):
        body = self.query_one("#set-body")
        body.scroll_to(y=body.scroll_y + pages * max(3, body.size.height - 2), animate=False)

    def action_scroll_end(self, bottom):
        body = self.query_one("#set-body")
        body.scroll_end(animate=False) if bottom else body.scroll_home(animate=False)
    DEFAULT_CSS = """
    SettingsScreen { align: center middle; }
    #set-box { width: 96%; height: 92%; }
    #set-nav { width: 26; height: 100%; }
    #nw-content { height: 6; }
    #ev-custom { height: 4; }
    .part { height: auto; }
    .jump { grid-size: 4; grid-gutter: 0 1; height: auto; grid-rows: 1; margin: 1 0; }
    #nw-kind, #nw-frame { layout: grid; grid-size: 3; height: auto; width: 100%; }
    #nw-picopts, #nw-fontopts { height: auto; }
    #nw-preview { height: auto; margin: 0 0 1 0; }
    SettingsScreen.compact .jump { grid-size: 2; }
    SettingsScreen.compact #nw-kind, SettingsScreen.compact #nw-frame { grid-size: 2; }
    #cw-list { height: auto; max-height: 8; margin: 1 0 0 0; }
    #set-body { width: 1fr; height: 100%; padding: 0 2; }
    #set-body Vertical { height: auto; }
    .sec { height: auto; }
    .field { height: 1; margin: 1 0 0 0; }
    .field Static { width: 27; }
    .field Input { width: 1fr; max-width: 60; }
    #art-paste { height: 8; }
    #art-preview { height: auto; margin: 1 0; }
    #theme-list, #dev-list, #hub-list, #model-list, #inst-list { height: auto; max-height: 10; margin: 1 0 0 0; }
    #mem-list { height: auto; max-height: 12; margin: 1 0 0 0; }
    #drive-list { height: auto; max-height: 8; margin: 1 0 0 0; }
    .wrap { width: 100%; height: auto; }
    .gap { height: 1; }
    #nav { height: 1fr; }
    /* small windows: use the whole window, a slimmer section list, no key legend */
    SettingsScreen.compact #set-box { width: 100%; height: 100%; }
    SettingsScreen.compact #set-nav { width: 22; }
    SettingsScreen.compact #nav-legend { display: none; }
    SettingsScreen.compact #set-body { padding: 0 1; }
    SettingsScreen.compact .field Static { width: 18; }
    """

    def __init__(self, section=None):
        super().__init__()
        self._jump_to = ALIASES.get(section)
        if self._jump_to:
            section = "custom"
        self.section = section if section in dict(SECTIONS) else "custom"
        s = store.settings()
        self.edit = dict(themes.current())
        self.theme_name = s["theme"]
        self.art_lines = art.clean(store.path("splash.txt").read_text(encoding="utf-8")) if store.path("splash.txt").exists() else art.clean(art.DEFAULT_ART)
        self.dev_kind = "dirigera"
        self.model_pick = None

    def on_resize(self, e):
        self.set_class(self.size.width < 100 or self.size.height < 26, "compact")

    # ================================================================ layout
    def compose(self) -> ComposeResult:
        s = store.settings()
        with Horizontal(id="set-box", classes="panel"):
            with Vertical(id="set-nav"):
                yield H("SETTINGS")
                st = section_status()
                yield ListView(*[ListItem(Label(nav_label(k, lbl, st), markup=False, id=f"navl-{k}"), id=f"nav-{k}") for k, lbl in SECTIONS], id="nav")
                yield Static("[X] = on / set up\n[-] = off / not set up\n\nup/down: sections\nleft/right: into the page\nshift+tab: back here\nPgUp/PgDn: scroll", classes="dim", markup=False, id="nav-legend")
                yield Btn("CLOSE  esc", on_press=self.close)
            with VerticalScroll(id="set-body"):
                with ContentSwitcher(initial=f"sec-{self.section}", id="switch"):
                    yield from self._custom(s)
                    yield from self._startup(s)
                    yield from self._music(s)
                    yield from self._home(s)
                    yield from self._web(s)
                    yield from self._model(s)
                    yield from self._memory(s)
                    yield from self._mail(s)
                    yield from self._updates(s)
                    yield from self._help()

    def _sec(self, key, *kids):
        v = Vertical(*kids, id=f"sec-{key}", classes="sec")
        yield v

    def _part(self, key, *kids):
        """One block of the CUSTOMISATION tab (the jump buttons scroll to it)."""
        yield Vertical(*kids, id=f"part-{key}", classes="part")

    def _custom(self, s):
        parts = [*self._main(s), *self._widgets(s), *self._maker(s), *self._mine(s), *self._splash(s), *self._viz(s), *self._names(s)]
        yield from self._sec("custom",
            H("CUSTOMISATION"),
            note("Everything about how ARMSTRONG looks, in one place. Jump to:"),
            Grid(*[Btn(lbl, on_press=lambda k=k: self._jump(k)) for k, lbl in JUMPS], classes="jump"),
            *parts)

    def _jump(self, key):
        try:
            part = self.query_one(f"#part-{key}")
        except Exception:
            return
        self.query_one("#switch", ContentSwitcher).current = "sec-custom"
        self.query_one("#set-body").scroll_to_widget(part, top=True, animate=False)

    def _splash(self, s):
        sp = s["splash"]
        yield from self._part("splash",
            Static(""), H("START-UP SCREEN"),
            XCheckbox("Show the start-up screen", sp["enabled"], id="sp-enabled"),
            XCheckbox("Show the INITIALIZING loader", sp.get("show_loader", True), id="sp-loader"),
            Static(""), H("ASCII ART"),
            note("Drag a .txt file onto this window (its path drops into the box), or type the path:"),
            row(Input(placeholder="C:\\Users\\you\\art.txt", id="art-path"), Btn("LOAD", on_press=self._art_load)),
            note("...or paste art here:"),
            TextArea("", id="art-paste"),
            row(Btn("USE PASTED ART", on_press=self._art_paste), Btn("DEFAULT ART", on_press=self._art_default)),
            Static(""), H("FRAME"),
            note("A border drawn around your art. Open the drop-down to see them all, or pick one and watch the PREVIEW below."),
            Collapsible(Static(art.frame_gallery(), markup=False, id="frame-gallery"), title="SHOW WHAT EACH FRAME LOOKS LIKE", collapsed=True),
            radios("sp-frame", [(k, art.frame_label(k)) for k in art.FRAMES], sp.get("frame", "none")),
            XCheckbox("Double width (makes small art bigger)", sp.get("double_width", False), id="sp-double"),
            Static(""), H("ART COLOUR"),
            radios("sp-colormode", [("theme", "Match the theme"), ("custom", "My own colour")], "theme" if sp.get("use_theme", True) else "custom"),
            Swatch("Art colour", sp.get("color") or themes.current()["primary"], id="sp-color"),
            Static(""), H("PREVIEW"),
            Static("", id="art-preview"),
            row(Btn("PLAY START-UP", on_press=self._art_play)))

    def _startup(self, s):
        yield from self._sec("startup",
            H("START & WINDOW"),
            note("How ARMSTRONG opens. (How the start-up screen looks is in CUSTOMISATION.)"),
            Static(""), H("OPEN-ANYWHERE HOTKEY"),
            note("Click the box and press a letter or number (used as Ctrl + Alt + that key) or a function key like F9 (used on its own). "
                 "It opens ARMSTRONG from anywhere in Windows, or brings it to the front if it's already open. A tiny helper waits for "
                 "the key (about 10-15 MB of RAM, no CPU) and starts when you sign in. A function key on its own stops working in "
                 "other apps, so pick one you don't use. F12 can't be used: Windows keeps it for its debugging tools."),
            row(Static("Key"), KeyCapture(s.get("hotkey", ""), id="hk-key"), classes="field"),
            row(Btn("SET HOTKEY", on_press=self._hotkey_set), Btn("REMOVE", on_press=self._hotkey_clear), Static("", id="hk-status", classes="accent", markup=False)),
            Static(""), H("WINDOW POSITION"),
            note("Where ARMSTRONG opens when you start it from its shortcut. The size is worked out from the screen "
                 "the mouse is on, so it stays comfortable on a laptop or a 4K monitor."),
            radios("win-pos", [("normal", "Normal (wherever it usually opens)"), ("top-left", "Top left"), ("top-right", "Top right"),
                               ("bottom-left", "Bottom left"), ("bottom-right", "Bottom right")], s["window"]["pos"]),
            note("Size:"),
            radios("win-size", [("small", "Small"), ("medium", "Medium"), ("large", "Large")], s["window"]["size"]),
            row(Btn("APPLY NOW", on_press=self._win_apply), Static("", id="win-status", classes="accent")))

    def _main(self, s):
        t = themes.all_themes()
        yield from self._part("look",
            Static(""), H("THEME"), note("Pick a theme, then click any colour below to change it with the colour wheel."),
            ListView(*[ListItem(Label(n + ("  (custom)" if n not in themes.PRESETS else "")), id=f"th-{i}") for i, n in enumerate(t)], id="theme-list"),
            *[Swatch(themes.LABELS[k], self.edit[k], id=f"col-{k}") for k in themes.KEYS],
            note("Accent colours the dividing line and outlines without changing your text colours. "
                 "Gradient makes the greeting banner and the dividing line fade into it; set it to the same colour as Primary for none."),
            Static(""), note("Text brightness: if you made the background very light or dark, slide this until the check says it's readable."),
            TextSlider(self.edit["primary"], self.edit["background"], id="text-slider"),
            row(Btn("FIX READABILITY", on_press=self._fix_contrast)),
            row(Input(placeholder="name for your theme", id="theme-name"), Btn("SAVE AS MY THEME", on_press=self._theme_save),
                Btn("DELETE", on_press=self._theme_delete)),
            Static(""), H("TEXT ALIGNMENT"),
            note("Assistant messages:"), radios("al-ai", [("left", "Left"), ("right", "Right")], s["align_ai"]),
            note("Your messages:"), radios("al-user", [("left", "Left"), ("right", "Right")], s["align_user"]))

    def _names(self, s):
        yield from self._part("names",
            Static(""), H("NAMES"),
            row(Static("Assistant's name"), Input(s["bot_name"], id="bot-name"), classes="field"),
            row(Static("Your name (optional)"), Input(s.get("user_name", ""), id="user-name"), classes="field"),
            Static(""), H("SPECIAL DAYS"),
            note("On New Year, Christmas, Halloween, Easter and other special days the greeting changes and ARMSTRONG says so."),
            XCheckbox("Special day greetings", (s.get("events") or {}).get("enabled", True), id="ev-on"),
            XCheckbox("Include UK days (St David's, Bonfire Night, Boxing Day)",
                      (s.get("events") or {}).get("uk", True), id="ev-uk"),
            row(Static("Your birthday"), Input((s.get("events") or {}).get("birthday", ""), placeholder="e.g. 21 Mar", id="ev-bday"), classes="field"),
            note("Your own special days, one per line: a date then the message, e.g. '14 Feb Anniversary!' or "
                 "'2027-06-20 Holiday starts!' (with a year = that year only). Short messages go in the big banner too."),
            TextArea((s.get("events") or {}).get("custom", ""), id="ev-custom"),
            Static("", id="ev-status", classes="accent", markup=False),
            Static(""), H("WEATHER"),
            XCheckbox("Show the weather", s.get("weather", True), id="weather"),
            XCheckbox("Allow location: show my town before the temperature", s.get("weather_show_place", False), id="weather-place"),
            note("With the town box empty, your town is worked out from your internet address by the weather service (wttr.in). "
                 "Type a town to use that instead; nothing else is shared."),
            row(Static("Town (blank = automatic)"), Input(s.get("weather_location", ""), id="weather-loc"), classes="field"))

    def _widgets(self, s):
        hide = D.hidden()
        built = [("greeting", "Greeting banner"), ("clock", "Date, time & weather"), ("transport", "Music buttons (when music is on)"),
                 ("nowplaying", "Now playing (when music is on)"), ("volume", "Volume (when music is on)")]
        yield from self._part("widgets",
            Static(""), H("WIDGETS ON THE MAIN SCREEN"),
            note("[X] shown  [-] hidden. Music, visualizer and home widgets only appear once they're set up."),
            *[XCheckbox(lbl, tid not in hide, id=f"tw-{tid}") for tid, lbl in built],
            *[XCheckbox((w.get("title") or WG.label(w["kind"])) + "  (yours)", w["id"] not in hide, id=f"tw-{w['id']}") for w in D.custom_widgets()],
            Static(""), row(Btn("ARRANGE ON SCREEN", on_press=self._arrange), Btn("RESET LAYOUT", on_press=self._reset_layout)),
            note("ARRANGE: drag widgets with the mouse (or click one and use the arrow keys); ENTER when done. "
                 "New widgets find a free space by themselves. Widgets get up to about half the window, so the chat always "
                 "has room: one that's too tall for a small window hides until the window is bigger."))

    def _maker(self, s):
        yield from self._part("maker",
            Static(""), H("MAKE YOUR OWN WIDGET"),
            note("Pick a kind, fill it in and watch the preview, then ADD WIDGET. Or just describe what you want "
                 "and let ARMSTRONG make it (you can still change it before adding)."),
            row(Input(placeholder="e.g. 'a little rocket animation' or 'days until summer'", id="nw-ask"),
                Btn("ASK ARMSTRONG", on_press=self._ai_widget)),
            Static(""), note("Kind:"),
            radios("nw-kind", [(k, v[0]) for k, v in WG.KINDS.items()], "text"),
            Static(WG.KINDS["text"][1], id="nw-help", classes="accent", markup=False),
            row(Static("Title (optional)"), Input(id="nw-title"), classes="field"),
            TextArea("", id="nw-content"),
            Vertical(
                row(Input(placeholder="picture file, e.g. C:\\Users\\you\\Pictures\\moon.png", id="nw-file"), Btn("BROWSE", on_press=self._pick_picture)),
                radios("nw-picmode", [("ascii", "Text characters (retro)"), ("color", "Real colours")], "ascii"),
                row(Static("Height (rows, 3-14)"), Input("10", id="nw-rows"), classes="field"),
                id="nw-picopts"),
            Vertical(note("Letter style:"), radios("nw-font", WG.BIG_FONTS, "small"), id="nw-fontopts"),
            row(Static("Refresh every (seconds)"), Input("60", id="nw-every"), classes="field", id="nw-everyrow"),
            row(Static("Width (characters)"), Input("30", id="nw-size"), classes="field", id="nw-sizerow"),
            note("Frame:"), radios("nw-frame", [(f, f.title()) for f in WG.FRAMES], "rounded"),
            XCheckbox("Use the theme's colour", True, id="nw-themecol"),
            Swatch("Widget colour", themes.current()["secondary"], id="nw-color"),
            Static(""), H("PREVIEW"),
            Static("", id="nw-preview"),
            row(Btn("ADD WIDGET", on_press=self._add_widget, id="nw-add"), Btn("CANCEL EDIT", on_press=self._cancel_edit, id="nw-cancel")),
            Static("", id="nw-status", classes="accent", markup=False))

    def _mine(self, s):
        yield from self._part("mine",
            Static(""), H("YOUR WIDGETS"),
            note("Pick one, then EDIT it, DELETE it, or COPY CODE to share it: a friend pastes the code below and presses IMPORT. "
                 "Codes never include your file paths."),
            ListView(id="cw-list"),
            Grid(Btn("EDIT", on_press=self._edit_widget), Btn("DELETE", on_press=self._del_widget),
                 Btn("COPY CODE", on_press=self._share_widget), classes="jump"),
            row(Input(placeholder="paste a widget code (ARMW1:...) here", id="cw-code"), Btn("IMPORT", on_press=self._import_widget)),
            Static("", id="cw-status", classes="accent", markup=False))

    # ---------------------------------------------------------------- widget maker
    def _nw_kind(self):
        return next((b.id.split("--")[1] for b in self.query("#nw-kind XRadio") if b.value), "text")

    def _nw_radio(self, rid, default):
        return next((b.id.split("--")[1] for b in self.query(f"#{rid} XRadio") if b.value), default)

    def _nw_kind_changed(self, kind, keep_every=False):
        self.query_one("#nw-help", Static).update(WG.KINDS[kind][1])
        self.query_one("#nw-picopts").display = kind == "picture"
        self.query_one("#nw-fontopts").display = kind == "bigtext"
        self.query_one("#nw-content").display = kind not in ("picture", "system")
        self.query_one("#nw-everyrow").display = WG.KINDS[kind][2] in ("every", "slow")
        self.query_one("#nw-sizerow").display = kind in ("picture", "quotes", "bigtext", "command", "web", "ai")
        if not keep_every:
            self.query_one("#nw-every", Input).value = {"animation": "1", "quotes": "30", "command": "60", "web": "600", "ai": "3600"}.get(kind, "60")
            self.query_one("#nw-size", Input).value = {"picture": "30", "bigtext": "60"}.get(kind, "36")
        self._nw_preview_soon()

    def _nw_num(self, wid, default, lo, hi, cast=int):
        try:
            return max(lo, min(hi, cast(self.query_one(wid, Input).value.strip())))
        except (ValueError, TypeError):
            return default

    def _nw_build(self):
        """The widget as it's set up in the maker right now (not saved)."""
        kind = self._nw_kind()
        w = {"kind": kind, "title": self.query_one("#nw-title", Input).value.strip()[:40],
             "content": self.query_one("#nw-content", TextArea).text[:6000],
             "frame": self._nw_radio("nw-frame", "none"),
             "color": "" if self.query_one("#nw-themecol", XCheckbox).value else self.query_one("#nw-color", Swatch).color}
        if WG.KINDS[kind][2] in ("every", "slow"):
            w["every"] = self._nw_num("#nw-every", 60, 0.2, 86400, float)
        if kind in ("picture", "quotes", "bigtext", "command", "web", "ai"):
            w["size"] = self._nw_num("#nw-size", 36, 10, 120)
        if kind == "bigtext":
            w["font"] = self._nw_radio("nw-font", "small")
        if kind == "picture":
            w.update(content="", picture=getattr(self, "_pic_markup", "") or "", picture_color=self._nw_radio("nw-picmode", "ascii") == "color",
                     source=self.query_one("#nw-file", Input).value.strip().strip('"'), rows=self._nw_num("#nw-rows", 10, 3, 14))
        if kind == "web" and w["content"].strip() and not w["content"].strip().startswith(("http://", "https://")):
            w["content"] = "https://" + w["content"].strip()
        return w

    def _nw_preview_soon(self):
        if getattr(self, "_nw_timer", None):
            self._nw_timer.stop()
        self._nw_timer = self.set_timer(0.25, self._nw_preview)

    def _nw_preview(self):
        try:
            w = self._nw_build()
        except Exception:
            return
        if w["kind"] in ("command", "web", "ai"):
            w["_last"] = {"command": "(the command's output shows here)", "web": "(the page's text shows here)",
                          "ai": "(ARMSTRONG's answer shows here)"}[w["kind"]]
        elif w["kind"] == "picture" and not w.get("picture"):
            w = dict(w, kind="text", content="(pick a picture to see it here)")
        self._nw_tick = getattr(self, "_nw_tick", 0) + 1
        try:
            txt = WG.render(w, tick=self._nw_tick, max_width=max(30, self.query_one("#set-body").size.width - 4))
        except Exception as e:
            txt = Text(f"(can't show this yet: {e})")
        self.query_one("#nw-preview", Static).update(txt)

    def _pick_picture(self):
        def go():
            path = P.pick_file("Choose a picture for your widget")
            if path:
                self.app.call_from_thread(lambda: setattr(self.query_one("#nw-file", Input), "value", path))
            else:
                self.app.call_from_thread(self._status, "#nw-status", "No picture chosen. You can also type or drop its path into the box.")
        threading.Thread(target=go, daemon=True).start()

    def _make_picture_soon(self):
        if getattr(self, "_pic_timer", None):
            self._pic_timer.stop()
        self._pic_timer = self.set_timer(0.5, self._make_picture)

    def _make_picture(self):
        path = self.query_one("#nw-file", Input).value.strip().strip('"').strip("'")
        if not path:
            return
        cols, rows, mode = self._nw_num("#nw-size", 30, 10, 120), self._nw_num("#nw-rows", 10, 3, 14), self._nw_radio("nw-picmode", "ascii")

        def go():
            try:
                mk = WG.make_picture(path, cols, rows, mode)
                msg = "Picture ready. It's stored inside the widget, so you can move or delete the file."
            except ValueError as e:
                mk, msg = "", str(e)
            def done():
                self._pic_markup = mk
                self._status("#nw-status", msg)
                self._nw_preview()
            self.app.call_from_thread(done)
        threading.Thread(target=go, daemon=True).start()

    def _nw_load(self, w, editing=None):
        """Put a widget into the maker (to edit it, or to look at one made by the AI or imported)."""
        kind = w.get("kind", "text") if w.get("kind") in WG.KINDS else "text"
        self.query_one(f"#nw-kind--{kind}", RadioButton).value = True
        self.query_one("#nw-title", Input).value = w.get("title", "")
        self.query_one("#nw-content", TextArea).text = w.get("content", "") if kind != "picture" else ""
        self.query_one("#nw-every", Input).value = str(w.get("every", 60)).removesuffix(".0")
        self.query_one("#nw-size", Input).value = str(w.get("size", 30 if kind == "picture" else 36))
        frame = w.get("frame", "none") if w.get("frame", "none") in WG.FRAMES else "none"
        self.query_one(f"#nw-frame--{frame}", RadioButton).value = True
        if w.get("font") in dict(WG.BIG_FONTS):
            self.query_one(f"#nw-font--{w['font']}", RadioButton).value = True
        self.query_one("#nw-themecol", XCheckbox).value = not w.get("color")
        if w.get("color"):
            self.query_one("#nw-color", Swatch).set_color(w["color"])
        if kind == "picture":
            self._pic_markup = w.get("picture", "")
            self.query_one(f"#nw-picmode--{'color' if w.get('picture_color') else 'ascii'}", RadioButton).value = True
            self.query_one("#nw-rows", Input).value = str(w.get("rows", 10))
            self._loading_pic = True
            self.query_one("#nw-file", Input).value = w.get("source", "")
        self._editing = editing
        self.query_one("#nw-add", Btn).set_label("SAVE CHANGES" if editing else "ADD WIDGET")
        self.query_one("#nw-cancel").display = bool(editing)
        self.call_after_refresh(lambda: self._nw_kind_changed(kind, keep_every=True))

    def _nw_clear(self):
        self._editing, self._pic_markup = None, ""
        self.query_one("#nw-content", TextArea).text = ""
        self.query_one("#nw-title", Input).value = ""
        self.query_one("#nw-file", Input).value = ""
        self.query_one("#nw-add", Btn).set_label("ADD WIDGET")
        self.query_one("#nw-cancel").display = False
        self._nw_preview_soon()

    def _cancel_edit(self):
        self._nw_clear()
        self._status("#nw-status", "Edit cancelled.")

    def _ai_widget(self):
        desc = self.query_one("#nw-ask", Input).value.strip()
        if not desc:
            return self._status("#nw-status", "Type what you'd like first, e.g. 'a tiny cat' or 'a countdown to Christmas'.")
        if not store.get("model"):
            return self._status("#nw-status", "Asking ARMSTRONG needs an AI model: pick one in Settings > AI model.")
        self._status("#nw-status", "ARMSTRONG is making it... (a few seconds)")

        def go():
            try:
                w = WG.ai_design(desc)
                self.app.call_from_thread(lambda: (self._nw_load(w), self._status("#nw-status",
                    "Here's what ARMSTRONG made. Change anything you like, then press ADD WIDGET.")))
            except Exception as e:
                self.app.call_from_thread(self._status, "#nw-status", f"Couldn't make it: {e}")
        threading.Thread(target=go, daemon=True).start()

    def _add_widget(self):
        w = self._nw_build()
        kind = w["kind"]
        if kind == "picture" and not w.get("picture"):
            return self._status("#nw-status", "Pick a picture first (BROWSE), and wait for the preview.")
        if kind in WG.NEEDS_CONTENT - {"picture"} and not w["content"].strip():
            return self._status("#nw-status", "Fill in the box first.")
        if kind == "ai" and not store.get("model"):
            return self._status("#nw-status", "An 'Ask ARMSTRONG' widget needs an AI model: pick one in Settings > AI model.")
        if getattr(self, "_editing", None):
            ws = D.custom_widgets()
            for i, old in enumerate(ws):
                if old["id"] == self._editing:
                    ws[i] = dict(w, id=old["id"])
            D.save_custom(ws)
            msg = "Saved. Close settings to see it."
        else:
            D.add_custom(w)
            msg = "Added. Close settings to see it, or press ARRANGE ON SCREEN to place it."
        self._nw_clear()
        self._refresh_custom_list()
        self._status("#nw-status", msg)

    def _selected_widget(self):
        idx = self.query_one("#cw-list", ListView).index
        ws = getattr(self, "_cws", [])
        return ws[idx] if idx is not None and idx < len(ws) else None

    def _edit_widget(self):
        w = self._selected_widget()
        if not w:
            return self._status("#cw-status", "Pick one of your widgets in the list first.")
        self._nw_load(w, editing=w["id"])
        self._status("#nw-status", f"Editing '{w.get('title') or WG.label(w['kind'])}'. Press SAVE CHANGES when you're done.")
        self._jump("maker")

    def _share_widget(self):
        w = self._selected_widget()
        if not w:
            return self._status("#cw-status", "Pick one of your widgets in the list first.")
        code = WG.share_code(w)
        self.query_one("#cw-code", Input).value = code
        try:
            self.app.copy_to_clipboard(code)
            self._status("#cw-status", "Code copied. Send it to a friend; they paste it here and press IMPORT.")
        except Exception:
            self._status("#cw-status", "Here's the code: select it in the box and copy it.")

    def _import_widget(self):
        try:
            w = WG.from_code(self.query_one("#cw-code", Input).value)
        except ValueError as e:
            return self._status("#cw-status", str(e))
        self._nw_load(w)
        self.query_one("#cw-code", Input).value = ""
        warn = ("\nCareful: this widget runs a command on your PC:\n  " + w.get("content", "")[:200] +
                "\nOnly add it if you trust whoever sent it.") if WG.risky(w) else ""
        self._status("#nw-status", "Imported into the maker below: check the preview, then press ADD WIDGET." + warn)
        self._status("#cw-status", "Imported. It's in MAKE A WIDGET, ready to add.")
        self._jump("maker")

    def _refresh_custom_list(self):
        lv = self.query_one("#cw-list", ListView)
        lv.clear()
        self._cws = D.custom_widgets()
        lv.extend([ListItem(Label(f"{w.get('title') or '(untitled)'}   {WG.label(w['kind'])}", markup=False)) for w in self._cws]
                  or [ListItem(Label("None yet.", markup=False))])

    def _del_widget(self):
        w = self._selected_widget()
        if not w:
            return self._status("#cw-status", "Pick one of your widgets in the list first.")
        D.delete_custom(w["id"])
        if getattr(self, "_editing", None) == w["id"]:
            self._nw_clear()
        self._refresh_custom_list()
        self._status("#cw-status", f"Deleted '{w.get('title') or WG.label(w['kind'])}'.")

    def _arrange(self):
        self.app._arrange_after_settings = True
        self.close()

    def _reset_layout(self):
        D.reset_layout()
        self.app.notify("Layout reset to the default.")

    def _music(self, s):
        p = s["music_provider"]
        yield from self._sec("music",
            H("MUSIC SERVICE"),
            note("Pick the one you use. Its step-by-step setup appears underneath."),
            radios("mu-prov", [("none", "None"), ("cider", "Apple Music (through the Cider app)"), ("spotify", "Spotify")], p),
            XCheckbox("Keep the music app running in the background, out of sight (no big window)", s.get("music_background", True), id="mu-bg"),
            note("ARMSTRONG starts Cider or Spotify hidden when it opens, so music commands just work. 'music show' brings the "
                 "window back if you want it, 'music hide' tucks it away again."),
            Vertical(
                Static(""), H("HOW TO SET UP APPLE MUSIC"),
                note("You need: an Apple Music subscription and the Cider app (cider.sh, a small one-off purchase). Cider plays "
                     "Apple Music on Windows and lets ARMSTRONG control it.\n\n"
                     "1. Install Cider from cider.sh, open it and sign in with your Apple ID.\n"
                     "2. In Cider open Settings (the cog) > Connectivity.\n"
                     "3. Make sure 'WebSockets API' (or 'RPC') is switched on.\n"
                     "4. Click 'Manage External Application Access to Cider', then 'Create new', name it ARMSTRONG and copy the token it shows.\n"
                     "5. Paste the token in the box below and press TEST. You should see 'Connected'.\n"
                     "6. Keep Cider open (it can be minimised) whenever you want ARMSTRONG to play music.\n\n"
                     "Leave the port as 10767 unless you changed it in Cider."),
                row(Static("Cider token"), Input(store.get_secret("cider_token", ""), password=True, id="cider-token"), classes="field"),
                row(Static("Cider port"), Input(str(s["cider_port"]), id="cider-port"), classes="field"),
                row(Btn("TEST", on_press=self._cider_test), Static("", id="cider-status", classes="accent")), id="mu-cider"),
            Vertical(
                Static(""), H("HOW TO SET UP SPOTIFY"),
                note("You need: Spotify Premium (Spotify only lets other apps control playback for Premium accounts) and about 3 minutes. "
                     "You create a free 'app' on Spotify's developer site; it's just a key that lets ARMSTRONG talk to your account.\n\n"
                     "1. Go to developer.spotify.com/dashboard and log in with your normal Spotify account.\n"
                     "2. Accept the developer terms if asked, then click 'Create app'.\n"
                     "3. App name: ARMSTRONG. Description: anything (e.g. 'my music').\n"
                     "4. Redirect URI: type exactly  http://127.0.0.1:8888/callback  and click 'Add'.\n"
                     "5. Under 'Which API/SDKs are you planning to use?' tick 'Web API'. Agree to the terms and click Save.\n"
                     "6. On the app's page click 'Settings' and copy the Client ID (a long code of letters and numbers).\n"
                     "7. Paste it below and press CONNECT. Your browser opens: click 'Agree'. You'll see 'Connected' here.\n"
                     "8. Keep the Spotify app open on any device (PC or phone) when you want ARMSTRONG to play."),
                row(Static("Client ID"), Input(s["spotify_client_id"], id="sp-client"), classes="field"),
                row(Btn("CONNECT", on_press=self._spotify_connect), Btn("DISCONNECT", on_press=self._spotify_disconnect), Static("", id="sp-status", classes="accent")),
                id="mu-spotify"),
            Vertical(Static(""), row(Btn("REFRESH PLAYLISTS", on_press=self._pl_refresh), Static("", id="pl-status", classes="accent")), id="mu-pl"))

    def _viz(self, s):
        v = s["visualizer"]
        src_opts = [("all", "Everything you hear")]
        if not audio.WIN:
            src_opts += [(n, n) for n, _ in audio.linux_apps()]
            if v.get("source", "all") != "all" and v["source"] not in [k for k, _ in src_opts]:
                src_opts.append((v["source"], v["source"] + " (not playing now)"))
        yield from self._part("viz",
            Static(""), H("AUDIO VISUALIZER"),
            XCheckbox("Show the visualizer", v["enabled"], id="vz-on"),
            Static(""), H("STYLE"), radios("vz-style", list(audio.STYLES.items()), v["style"]),
            row(Static("Width (characters)"), Input(str(v["width"]), id="vz-width"), classes="field"),
            row(Static("Height (rows, 1-6)"), Input(str(v.get("rows", 2)), id="vz-rows"), classes="field"),
            row(Static("Smoothness (frames/s)"), Input(str(v["fps"]), id="vz-fps"), classes="field"),
            Static(""), H("COLOURS"), note("Leave on 'theme' to follow your theme's colours."),
            Swatch("Bars", v.get("color") or themes.current()["primary"], id="vz-color"),
            Swatch("Peaks", v.get("peak_color") or themes.current()["secondary"], id="vz-peak"),
            Btn("USE THEME COLOURS", on_press=self._viz_theme),
            Static(""), H("LISTEN TO"),
            note("Windows can only listen to everything you hear." if audio.WIN else "Pick one app (e.g. Cider) so voices in Discord don't move the bars:"),
            radios("vz-src", src_opts, v.get("source", "all")),
            Static(""), H("PREVIEW"), Viz(id="vz-preview"))

    def _home(self, s):
        yield from self._sec("home",
            H("HOME DEVICES"),
            note("Your hub, devices and keys stay on this computer (keys encrypted). Nothing is shared."),
            XCheckbox("Enable HOME access", s["home_enabled"], id="home-on"),
            Static(""), H("CONNECTED"),
            ListView(id="hub-list"),
            row(Btn("SYNC DEVICES", on_press=self._hub_sync), Btn("DISCONNECT", on_press=self._hub_remove), Static("", id="hub-status", classes="accent")),
            Static(""), H("YOUR DEVICES"),
            note("Pick one to rename it, test it, or hide its dashboard button. Type 'home' for the full panel."),
            ListView(id="dev-list"),
            row(Input(placeholder="new name for the selected device", id="dev-rename"), Btn("RENAME", on_press=self._dev_rename),
                Btn("TEST", on_press=self._dev_test), Btn("HIDE/SHOW BUTTON", on_press=self._dev_hide), Btn("REMOVE", on_press=self._dev_remove)),
            Static("", id="dev-status", classes="accent", markup=False),
            Static(""), H("CONNECT YOUR HOME"),
            note("What runs your home?"),
            radios("dev-kind", list(home.KINDS.items()), self.dev_kind),
            Static("", id="dev-help", classes="dim", markup=False),
            row(Static("Address", id="lbl-a"), Input(id="dev-a"), classes="field", id="row-a"),
            row(Static("Code", id="lbl-b"), Input(id="dev-b", password=True), classes="field", id="row-b"),
            row(Static("Name", id="lbl-c"), Input(id="dev-c"), classes="field", id="row-c"),
            row(Btn("FIND IT FOR ME", on_press=self._dev_find, id="dev-findbtn"), Btn("CONNECT & IMPORT", on_press=self._dev_connect, id="dev-go"),
                Static("", id="dev-add-status", classes="accent", markup=False)))

    def _model(self, s):
        hw = models.hardware()
        gpu = f"{hw['gpu']} with {hw['vram']:.0f} GB" if hw["gpu"] else "no NVIDIA GPU found (models run on the CPU)"
        bc = s.get("brain", {}) or {}
        yield from self._sec("model",
            H("YOUR COMPUTER"), note(f"{hw['ram']:.0f} GB RAM, {hw['cpus']} CPU threads, {gpu}"),
            Static(""), H("ARMSTRONG'S OWN ENGINE (FASTEST, NO OLLAMA)"),
            note("Runs the AI with llama.cpp directly, like PewDiePie's Ajax: a small model answers greetings and small talk "
                 "almost instantly, and a 9B model does everything else (music, home, mail, the web, code). Both stay loaded, "
                 "so replies start straight away. The first SET UP downloads about 7 GB (less if Ollama already has the "
                 "models). Everything runs on this PC and only this PC can talk to it."),
            Static("", id="brain-status", classes="accent wrap", markup=False),
            ProgressBar(total=100, show_eta=False, id="brain-prog"),
            row(Btn("SET UP", on_press=self._brain_setup), Btn("USE IT", on_press=lambda: self._brain_use("native")),
                Btn("USE OLLAMA", on_press=lambda: self._brain_use("ollama")), Btn("UNLOAD", on_press=self._brain_unload),
                Btn("UPDATE THE ENGINE", on_press=lambda: self._brain_setup(True))),
            row(Static("Engine folder"), Input(placeholder=r"e.g. D:\ARMSTRONG  (where llama.cpp and the models go, about 7 GB)", id="brain-folder"), classes="field"),
            row(Btn("BROWSE...", on_press=self._brain_browse), Btn("KEEP THE ENGINE'S FILES HERE", on_press=self._brain_folder)),
            XCheckbox("Quick replies from the small model (greetings, thanks, small talk)", bc.get("quick_replies", True), id="brain-quick"),
            XCheckbox("Speed boost: the main model guesses ahead when its file supports it", bc.get("speedup", True), id="brain-speed"),
            note("UNLOAD frees the graphics memory (for a game); the models load again with your next message. The main model "
                 "also unloads by itself after the keep-alive time when you chose 'While gaming' in setup. Everything below "
                 "is for Ollama, which ARMSTRONG uses when its own engine is off."),
            Static(""), H("WHAT SHOULD YOUR ASSISTANT DO?"),
            *[XCheckbox(label, key in ("chat", "tools"), id=f"ft-{key}") for key, label in models.FEATURES.items()],
            Static("", id="ft-needs", classes="accent", markup=False),
            Static(""), H("(i) RECOMMENDED FOR HOW YOU'LL USE IT"),
            Static("", id="ft-rec", markup=False),
            Static(""), H("MODELS"), note("[+] runs well here   [~] runs, but slowly (on the CPU)   [x] too big for this computer"),
            ListView(id="model-list"),
            Btn("INSTALL & USE SELECTED", on_press=self._model_install),
            Static("", id="model-status", classes="accent wrap", markup=False),
            ProgressBar(total=100, show_eta=False, id="model-prog"),
            Static(""), H("ALREADY INSTALLED"), ListView(id="inst-list"),
            Btn("USE SELECTED", on_press=self._model_use_installed),
            Static("", id="inst-status", classes="accent wrap", markup=False),
            row(Static("Rename selected to"), Input(placeholder="e.g. Big brain (empty = its real name)", id="model-rename", max_length=30), classes="field"),
            Btn("RENAME", on_press=self._model_rename),
            Static(""), H("WHERE AI MODELS ARE KEPT"),
            Static("", id="models-where", classes="accent", markup=False),
            Static("", id="stray-note", classes="alert", markup=False),
            Btn("MOVE THEM HERE", on_press=self._stray_move, id="stray-btn"),
            note("Models are big (0.4-6 GB each). If a drive is getting full, pick another one: models you already have are moved "
                 "there too (one file at a time, so a nearly full drive is fine), and new downloads go there from now on."),
            ListView(id="drive-list"),
            row(Btn("KEEP AI MODELS ON THIS DRIVE", on_press=self._drive_move)),
            note("Or pick an exact spot on your PC (an 'AI models' folder is made inside it if it already has other files):"),
            row(Static("Folder"), Input(placeholder=r"e.g. E:\Games\AI   (or press BROWSE)", id="models-folder"), classes="field"),
            row(Btn("BROWSE...", on_press=self._folder_browse), Btn("KEEP AI MODELS IN THIS FOLDER", on_press=self._folder_move)),
            Static("", id="drive-status", classes="accent", markup=False),
            ProgressBar(total=100, show_eta=False, id="drive-prog"),
            Static(""), H("ANY OTHER MODEL"), note("Any name from ollama.com/library, or hf.co/<user>/<repo> for Hugging Face."),
            row(Input(placeholder="e.g. mistral-nemo", id="model-custom"), Btn("INSTALL & USE", on_press=self._model_custom)),
            note(f"Current model: {s['model'] or 'none'}"),
            Static(""), H("PERSONALITY"),
            radios("ai-tone", [("match", "Match my mood (formal when I'm formal, playful when I'm weird)"), ("formal", "Always calm and formal")],
                   s.get("tone", "match")),
            Static(""), H("SPEED"),
            XCheckbox("Load the AI when ARMSTRONG starts (the first reply doesn't wait)", s.get("warm_up", True), id="ai-warm"),
            XCheckbox("Think before answering (smarter on hard questions, but much slower)", s.get("think", False), id="ai-think"),
            note("Replies are fastest with a model marked [+] for this computer. The first message after a few idle minutes "
                 "reloads the AI, which takes a few seconds."))

    def _web(self, s):
        from armstrong.services import picture
        yield from self._sec("web",
            H("WEB & SEARCH"),
            note("'search <words>' shows an AI overview, then the top 5 results. Arrow keys + Enter open a page here; Esc goes back."),
            XCheckbox("AI overview at the top of searches (uses your AI model)", s["web"]["overview"], id="web-ai"),
            Static(""), H("PICTURES ON WEB PAGES"),
            radios("web-pics", [("ascii", "ASCII art in the theme colour"), ("color", "Full colour (blocks)"), ("off", "Off (just the description)")],
                   s["web"]["pictures"]),
            note("" if picture.available() else "Pictures need the Pillow package, which isn't installed; they show as their description."),
            note("Searches go to DuckDuckGo. Pages are fetched by ARMSTRONG directly; nothing about you is sent anywhere else."))

    def _mail(self, s):
        yield from self._sec("mail",
            H("EMAIL ACCOUNTS (READ-ONLY)"),
            note("Type 'mailbox' to read them all in one place. ARMSTRONG never changes, moves or deletes mail.\n"
                 "Gmail, iCloud and Yahoo need an 'app password' from your account's security page (not your normal password). "
                 "Outlook.com / Hotmail can't be added: Microsoft switched off app passwords for other apps."),
            XCheckbox("Enable mail", s.get("mail_enabled", False), id="mail-on"),
            ListView(id="acct-list"),
            row(Btn("TEST SELECTED", on_press=self._acct_test), Btn("REMOVE SELECTED", on_press=self._acct_remove), Static("", id="acct-status", classes="accent", markup=False)),
            Static(""), Static("", id="mail-help-title", classes="title"),
            Static("", id="mail-help", classes="dim", markup=False),
            row(Static("Email address"), Input(id="mail-addr"), classes="field"),
            row(Static("App password"), Input(password=True, id="mail-pass"), classes="field"),
            row(Static("IMAP server (auto)"), Input(placeholder="filled in for you", id="mail-server"), classes="field"),
            row(Btn("ADD & TEST", on_press=self._mail_test), Static("", id="mail-status", classes="accent", markup=False)),
            Static(""), H("STEAM GAMES"),
            note("Nothing to set up: if Steam is installed, press FIND GAMES. Games on other drives are found too. "
                 "Then type 'games' or 'play game <name>'. Only if nothing is found, type your Steam folder (e.g. C:\\Program Files (x86)\\Steam)."),
            row(Static("Steam folder (auto)"), Input(s.get("steam_path", ""), placeholder="found automatically", id="steam-path"), classes="field"),
            row(Btn("FIND GAMES", on_press=self._steam_find), Static("", id="steam-status", classes="accent")),
            note("Short names work automatically: initials and numbers, like mw2, gta5, cs2, rdr2, bg3. "
                 "For anything else, give a game your own nickname here or with 'game nick <short> <game>'."),
            row(Static("Nickname"), Input(placeholder="e.g. mw2", id="nick-short", max_length=20), classes="field"),
            row(Static("Game"), Input(placeholder="part of the game's name", id="nick-game"), classes="field"),
            row(Btn("ADD NICKNAME", on_press=self._nick_add), Static("", id="nick-status", classes="accent", markup=False)),
            Static("", id="nick-list", classes="dim", markup=False),
            Static(""), H("PICTURES"),
            note("Optional: a local Stable Diffusion web UI started with --api."),
            row(Static("Server address"), Input(s["imagegen"]["url"], id="img-url"), classes="field"))

    def _memory(self, s):
        ms = memory.settings()
        yield from self._sec("memory",
            H("MEMORY"),
            note("ARMSTRONG can remember things about you between chats: your preferences, people in your life, plans. "
                 "Memories stay on this computer only, in your private ARMSTRONG folder"
                 + (", encrypted with your Windows login." if store.WIN else ".") + " They're never uploaded or put in the app's files."),
            note("Tell him with 'remember ...' (works with every AI model). Bigger models can also notice things themselves and say "
                 "'(remembered: ...)' when they do. Type 'memories' to see the list and 'forget ...' to delete one."),
            XCheckbox("Use memory", ms["enabled"], id="mem-on"),
            XCheckbox("Let the AI save memories by itself", ms["auto"], id="mem-auto"),
            note("(Never on Featherweight: tiny models save junk. 'remember ...' still works there.)"),
            XCheckbox("Smart recall: find memories by meaning", ms["smart"], id="mem-smart"),
            note("Smart recall needs a small helper model (nomic-embed-text, about 270 MB, downloaded once). Without it, memory still works by "
                 "matching words. It uses almost no RAM: it only runs for a moment when you send a message."),
            row(Btn("DOWNLOAD SMART RECALL", on_press=self._mem_smart_get), Static("", id="mem-smart-status", classes="accent", markup=False)),
            Static(""), H("WHAT I REMEMBER"),
            Static("", id="mem-count", classes="dim", markup=False),
            ListView(id="mem-list"),
            note("Pick a memory to edit or delete it. Type in the box and press ADD to make a new one."),
            row(Static("Memory"), Input(placeholder="e.g. My sister is called Amy", id="mem-text", max_length=memory.MAX_LEN), classes="field"),
            row(Btn("ADD", on_press=self._mem_add), Btn("SAVE CHANGE", on_press=self._mem_save), Btn("DELETE", on_press=self._mem_del),
                Btn("FORGET EVERYTHING", on_press=self._mem_wipe)),
            Static("", id="mem-status", classes="accent", markup=False))

    def _mem_show(self):
        try:
            lv = self.query_one("#mem-list", ListView)
        except Exception:
            return
        items = memory.all_items()
        lv.clear()
        rows = []
        for i, it in enumerate(items, 1):
            li = ListItem(Label(f"{i:>3}. {it['text']}" + ("" if it.get("source") == "you" else "  (noted by ARMSTRONG)"), markup=False))
            li.mem_id = it["id"]          # no widget ids: the list is rebuilt often and old rows leave a moment later
            rows.append(li)
        if rows:
            lv.extend(rows)
        n, size = memory.stats()
        self.query_one("#mem-count", Static).update(f"{n} memor{'y' if n == 1 else 'ies'}, using {max(1, size // 1024) if n else 0} KB." if n
                                                    else "Nothing remembered yet.")
        self._mem_pick = None
        self._mem_wipe_armed = False

    @on(ListView.Selected, "#mem-list")
    def _mem_selected(self, e):
        mid = getattr(e.item, "mem_id", None)
        it = next((x for x in memory.all_items() if x["id"] == mid), None)
        if it:
            self._mem_pick = mid
            self.query_one("#mem-text", Input).value = it["text"]
            self.query_one("#mem-text", Input).focus()
            self._status("#mem-status", "Edit it and press SAVE CHANGE, or press DELETE.")

    def _mem_add(self):
        t = self.query_one("#mem-text", Input).value.strip()
        if not t:
            return self._status("#mem-status", "Type something to remember first.")
        it, how = memory.add(t, source="you")
        self.query_one("#mem-text", Input).value = ""
        self._mem_show()
        self._status("#mem-status", {"added": "Remembered.", "updated": "Updated a similar memory.", "same": "Already remembered."}.get(how, ""))

    def _mem_save(self):
        if not getattr(self, "_mem_pick", None):
            return self._status("#mem-status", "Pick a memory from the list first.")
        memory.update(self._mem_pick, self.query_one("#mem-text", Input).value)
        self.query_one("#mem-text", Input).value = ""
        self._mem_show()
        self._status("#mem-status", "Saved.")

    def _mem_del(self):
        if not getattr(self, "_mem_pick", None):
            return self._status("#mem-status", "Pick a memory from the list first.")
        memory.remove(self._mem_pick)
        self.query_one("#mem-text", Input).value = ""
        self._mem_show()
        self._status("#mem-status", "Deleted.")

    def _mem_wipe(self):
        if not getattr(self, "_mem_wipe_armed", False):
            self._mem_wipe_armed = True
            return self._status("#mem-status", "This deletes every memory and can't be undone. Press FORGET EVERYTHING again to confirm.")
        memory.clear()
        self._mem_show()
        self._status("#mem-status", "Everything forgotten.")

    def _mem_smart_get(self):
        def go():
            if memory.smart_ready():
                return "Smart recall is installed."
            if not models.ollama_running() and not models.start_ollama():
                return "Ollama isn't running, so the helper can't be downloaded yet."
            last = [0]

            def prog(done, total, status):
                pct = int(done * 100 / total) if total else 0
                if pct != last[0]:
                    last[0] = pct
                    self.app.call_from_thread(self._status, "#mem-smart-status", f"Downloading... {pct}%")
            models.pull(memory.EMBED_MODEL, prog)
            store.save({"memory": {"smart": True}})
            self.app.call_from_thread(lambda: setattr(self.query_one("#mem-smart", XCheckbox), "value", True))
            return "Done: smart recall is on."
        self._status("#mem-smart-status", "Starting download...")
        self._thread(go, "#mem-smart-status")

    def _updates(self, s):
        yield from self._sec("updates",
            H("UPDATES"), note(f"You have ARMSTRONG {VERSION}. Updates only replace the program, never your settings."),
            note("How it works: whoever publishes ARMSTRONG puts two files online (an update zip and latest.json, made with "
                 "tools/make_release.py). Paste the address of latest.json below; ARMSTRONG checks it when it starts, checks the "
                 "download's fingerprint (SHA-256) and swaps in the new version. GitHub Releases works well: "
                 "https://github.com/<you>/<repo>/releases/latest/download/latest.json"),
            row(Static("Update address"), Input(updater.channel_url(), placeholder="https://.../latest.json", id="up-url"), classes="field"),
            XCheckbox("Check for updates when ARMSTRONG starts", s["updates"]["check_on_start"], id="up-auto"),
            row(Btn("UPDATE NOW", on_press=self._up_install), Btn("GO BACK A VERSION", on_press=self._up_rollback)),
            note("UPDATE NOW checks for a newer version, installs it and restarts ARMSTRONG. Your settings are kept."),
            Static("", id="up-status", classes="accent", markup=False),
            Static(""), H("THE DESKTOP APP"),
            note("ARMSTRONG also comes as a desktop app: a proper window with a tray icon, drawn in the same green retro style. It uses "
                 "this same ARMSTRONG underneath, so your settings, memories, widgets, music and home set-ups come with you, and this "
                 "terminal version keeps working too. Windows 10/11 only."),
            row(Btn("GET THE DESKTOP APP" if not updater.desktop_installed() else "UPDATE THE DESKTOP APP", on_press=self._desk_get, id="desk-get"),
                Btn("OPEN IT", on_press=self._desk_open)),
            Static("", id="desk-status", classes="accent", markup=False))

    def _help(self):
        yield from self._sec("help", H("COMMANDS"), note("Only the first word counts and capitals don't matter. Anything else is sent to the AI."),
                             Static(help_table(), classes="helptable"))

    # ================================================================ wiring
    def on_mount(self):
        nav = self.query_one("#nav", ListView)
        nav.index = [k for k, _ in SECTIONS].index(self.section)
        self._preview_art()
        self._refresh_devices()
        self._dev_kind_changed()
        self._refresh_accounts()
        self._mail_help()
        self._nick_show()
        self._mem_show()
        self._drives_show()
        self._music_shown()
        self._refresh_models()
        self._refresh_custom_list()
        self.query_one("#nw-cancel").display = False
        self._nw_kind_changed("text")
        self.set_interval(1, self._nw_tick_preview)
        if self._jump_to:
            self.call_after_refresh(lambda: self.call_after_refresh(self._jump, self._jump_to))
        self.query_one("#model-prog").display = False
        self.query_one("#brain-prog").display = False
        self._brain_refresh()
        self.query_one("#vz-preview", Viz).start(dict(store.get("visualizer"), enabled=True))

    def _nw_tick_preview(self):
        """Clocks and animations move in the preview too."""
        if self.query_one("#switch", ContentSwitcher).current == "sec-custom" and WG.refresh_every({**self._nw_build_safe()}) is not None:
            self._nw_preview()

    def _nw_build_safe(self):
        try:
            return self._nw_build()
        except Exception:
            return {"kind": "text"}

    @on(TextArea.Changed, "#ev-custom")
    def _ev_custom(self, e):
        from armstrong.core import events
        lines = [l for l in e.text_area.text.splitlines() if l.strip()]
        bad = [l for l in lines if not events.parse_day(l)]
        self._status("#ev-status", f"I can't read the date in: {bad[0][:40]}" if bad else "")
        store.save({"events": {"custom": e.text_area.text[:4000]}})

    @on(TextArea.Changed, "#nw-content")
    def _nw_content(self, e):
        self._nw_preview_soon()

    def close(self):
        self.query_one("#vz-preview", Viz).stop()
        self.dismiss(True)

    def on_key(self, e):
        if e.key == "escape":
            self.close()
        elif e.key in ("left", "right") and self.focused is self.query_one("#nav"):
            e.stop()
            self._enter_page()
        elif e.key == "shift+tab" and self.focused is not None and self.focused is not self.query_one("#nav") \
                and self.focused is self._first_in_page():
            e.stop()
            self.query_one("#nav").focus()            # from the top of a page, Shift+Tab goes back to the section list

    def _first_in_page(self):
        sec = self.query_one("#switch", ContentSwitcher).current
        for w in self.query_one(f"#{sec}").query("*"):
            if w.focusable and w.display and w.parent.display:
                return w
        return None

    def _enter_page(self):
        """Left or right on a section: jump into that page (first box, button or list on it)."""
        nav = self.query_one("#nav", ListView)
        if nav.highlighted_child is not None and nav.highlighted_child.id:
            key = nav.highlighted_child.id.replace("nav-", "")
            self.query_one("#switch", ContentSwitcher).current = f"sec-{key}"
        first = self._first_in_page()
        (first or self.query_one("#set-body")).focus()

    @on(ListView.Highlighted, "#nav")
    def _nav_moved(self, e):
        if e.item is not None and e.item.id:            # moving up/down shows that section straight away
            self.query_one("#switch", ContentSwitcher).current = f"sec-{e.item.id.replace('nav-', '')}"
            self.query_one("#set-body").scroll_home(animate=False)

    @on(ListView.Selected, "#nav")
    def _nav(self, e):
        key = e.item.id.replace("nav-", "")
        self.query_one("#switch", ContentSwitcher).current = f"sec-{key}"
        self.query_one("#set-body").scroll_home(animate=False)

    def _status(self, wid, text):
        self.query_one(wid, Static).update(text)
        self._marks()

    def _marks(self):
        st = section_status()
        for k, lbl in SECTIONS:
            try:
                self.query_one(f"#navl-{k}", Label).update(nav_label(k, lbl, st))
            except Exception:
                pass

    def _thread(self, fn, wid=None):
        def run():
            try:
                msg = fn()
            except Exception as ex:
                msg = f"Error: {ex}"
            if wid and msg is not None:
                self.app.call_from_thread(self._status, wid, str(msg))
        threading.Thread(target=run, daemon=True).start()

    # ---------------------------------------------------------------- generic save handlers
    @on(Checkbox.Changed)
    def _check(self, e):
        key = {"sp-enabled": "splash.enabled", "sp-loader": "splash.show_loader", "sp-double": "splash.double_width", "weather": "weather", "weather-place": "weather_show_place",
               "vz-on": "visualizer.enabled", "web-ai": "web.overview", "ai-warm": "warm_up", "ai-think": "think", "home-on": "home_enabled", "mail-on": "mail_enabled", "up-auto": "updates.check_on_start",
               "ev-on": "events.enabled", "ev-uk": "events.uk", "mem-on": "memory.enabled", "mem-auto": "memory.auto", "mem-smart": "memory.smart", "mu-bg": "music_background"}.get(e.checkbox.id)
        if key:
            self._save_path(key, e.value)
            self._marks()
        if e.checkbox.id in ("brain-quick", "brain-speed"):
            from armstrong.services import brain
            brain.set_option("quick_replies" if e.checkbox.id == "brain-quick" else "speedup", e.value)
        if e.checkbox.id == "sp-double":
            self._preview_art()
        if e.checkbox.id == "nw-themecol":
            self._nw_preview_soon()
        if e.checkbox.id and e.checkbox.id.startswith("tw-"):
            tid = e.checkbox.id[3:]
            hide = set(store.get("hidden_tiles", []) or [])
            hide.discard(tid) if e.value else hide.add(tid)
            cur = store.read_json("settings.json", {}) or {}
            cur["hidden_tiles"] = sorted(hide)
            store.write_json("settings.json", cur)
        if e.checkbox.id and e.checkbox.id.startswith("ft-"):
            self._refresh_models()

    def _save_path(self, key, value):
        parts = key.split(".")
        d = value
        for p in reversed(parts):
            d = {p: d}
        store.save(d)

    @on(Input.Changed)
    def _typed(self, e):
        i, v = e.input.id, e.value
        simple = {"bot-name": "bot_name", "user-name": "user_name", "weather-loc": "weather_location", "sp-client": "spotify_client_id",
                  "steam-path": "steam_path", "img-url": "imagegen.url", "up-url": "updates.channel_url"}
        if i in simple:
            if i == "bot-name" and not v.strip():
                return
            self._save_path(simple[i], v.strip()[:60] if i in ("bot-name", "user-name") else v.strip())
        elif i == "mail-addr":
            self._mail_help(v.strip())
        elif i == "cider-token":
            store.set_secret("cider_token", v.strip())
        elif i == "cider-port" and v.strip().isdigit():
            store.save({"cider_port": int(v.strip())})
        elif i in ("vz-width", "vz-fps", "vz-rows") and v.strip().isdigit():
            n = int(v)
            n = max(6, min(64, n)) if i == "vz-width" else (max(1, min(6, n)) if i == "vz-rows" else max(10, min(60, n)))
            store.save({"visualizer": {{"vz-width": "width", "vz-fps": "fps", "vz-rows": "rows"}[i]: n}})
            self._viz_restart()
        elif i == "ev-bday":
            from armstrong.core import events
            v = e.value.strip()
            ok = not v or events.parse_day(v)
            self._status("#ev-status", "" if ok else "Birthday: type it like '21 Mar' or '21/03'.")
            if ok:
                store.save({"events": {"birthday": v}})
        elif i in ("nw-title", "nw-every", "nw-size"):
            self._nw_preview_soon()
            if i == "nw-size" and self._nw_kind() == "picture":
                self._make_picture_soon()
        elif i in ("nw-file", "nw-rows"):
            if getattr(self, "_loading_pic", False):        # loading a saved widget: keep its picture as it is
                self._loading_pic = False
            else:
                self._make_picture_soon()
        elif i == "art-path":
            p = v.strip().strip('"').strip("'")
            if p.lower().endswith((".txt", ".asc", ".nfo")) and os.path.isfile(p):
                self._art_load()

    @on(RadioSet.Changed)
    def _radio(self, e):
        rid, key = e.radio_set.id, radio_key(e)
        if rid == "sp-frame":
            store.save({"splash": {"frame": key}}); self._preview_art()
        elif rid == "sp-colormode":
            store.save({"splash": {"use_theme": key == "theme"}}); self._preview_art()
        elif rid in ("al-ai", "al-user"):
            store.save({"align_ai" if rid == "al-ai" else "align_user": key})
        elif rid == "mu-prov":
            store.save({"music_provider": key}); self._marks(); self._music_shown()
        elif rid == "vz-style":
            store.save({"visualizer": {"style": key}}); self._viz_restart()
        elif rid == "vz-src":
            store.save({"visualizer": {"source": key}}); self._viz_restart()
        elif rid == "ai-tone":
            store.save({"tone": key})
        elif rid == "web-pics":
            store.save({"web": {"pictures": key}})
        elif rid in ("win-pos", "win-size"):
            store.save({"window": {"pos" if rid == "win-pos" else "size": key}})
        elif rid == "dev-kind":
            self.dev_kind = key; self._dev_kind_changed()
        elif rid == "nw-kind":
            self._nw_kind_changed(key)
        elif rid == "nw-picmode":
            self._make_picture_soon()
        elif rid in ("nw-frame", "nw-font"):
            self._nw_preview_soon()

    @on(Swatch.Changed)
    def _swatch(self, e):
        sid = e.swatch.id
        if sid == "nw-color":
            self.query_one("#nw-themecol", XCheckbox).value = False
            self._nw_preview_soon()
            return
        if sid == "sp-color":
            store.save({"splash": {"color": e.color, "use_theme": False}})
            self.query_one("#sp-colormode--custom", RadioButton).value = True
            self._preview_art()
        elif sid.startswith("col-"):
            self.edit[sid[4:]] = e.color
            self._save_edit()
        elif sid in ("vz-color", "vz-peak"):
            store.save({"visualizer": {"color" if sid == "vz-color" else "peak_color": e.color}}); self._viz_restart()

    # ---------------------------------------------------------------- startup art
    def _preview_art(self):
        sp = store.get("splash")
        lines = art.frame(self.art_lines, sp.get("frame", "none"), 1, sp.get("double_width", False))
        col = sp.get("color") if (sp.get("color") and not sp.get("use_theme", True)) else themes.current()["primary"]
        self.query_one("#art-preview", Static).update(Text("\n".join(lines), style=col, no_wrap=True))

    def _set_art(self, lines, msg):
        if not lines:
            self.app.notify("That doesn't contain any art.", severity="warning")
            return
        self.art_lines = lines
        art.save_art(lines)
        self._preview_art()
        self.app.notify(msg)

    def _art_load(self):
        try:
            self._set_art(art.load_file(self.query_one("#art-path", Input).value), "Art loaded and saved.")
        except Exception as ex:
            self.app.notify(f"Couldn't load that file: {ex}", severity="warning")

    def _art_paste(self):
        self._set_art(art.clean(self.query_one("#art-paste", TextArea).text), "Pasted art saved.")

    def _art_default(self):
        art.reset_art()
        self.art_lines = art.clean(art.DEFAULT_ART)
        self._preview_art()

    def _art_play(self):
        from armstrong.ui.app import Splash
        self.app.push_screen(Splash())

    # ---------------------------------------------------------------- themes
    @on(ListView.Selected, "#theme-list")
    def _theme_pick(self, e):
        name = list(themes.all_themes())[int(e.item.id.split("-")[1])]
        self.theme_name = name
        store.save({"theme": name})
        self.edit = dict(themes.current())
        for k in themes.KEYS:
            self.query_one(f"#col-{k}", Swatch).set_color(self.edit[k])
        self.query_one("#theme-name", Input).value = name
        self.query_one("#text-slider", TextSlider).set_colors(self.edit["primary"], self.edit["background"])
        self.app.apply_theme()
        self._preview_art()

    def _save_edit(self):
        name = self.theme_name if self.theme_name not in themes.PRESETS else self.theme_name + " (custom)"
        name = themes.save_custom(name, self.edit)
        self.theme_name = name
        store.save({"theme": name})
        self.app.apply_theme()
        self.query_one("#theme-name", Input).value = name
        for k in themes.KEYS:
            self.query_one(f"#col-{k}", Swatch).set_color(self.edit[k])
        self.query_one("#text-slider", TextSlider).set_colors(self.edit["primary"], self.edit["background"])

    def _set_text_level(self, level):
        delta = level - themes.lightness(self.edit["primary"])
        self.edit["primary"] = themes.with_lightness(self.edit["primary"], level)
        self.edit["secondary"] = themes.with_lightness(self.edit["secondary"], themes.lightness(self.edit["secondary"]) + delta)
        self._save_edit()

    @on(TextSlider.Changed)
    def _slide(self, e):
        self._set_text_level(e.level)

    def _fix_contrast(self):
        lv = themes.readable_level(self.edit["primary"], self.edit["background"])
        self._set_text_level(lv)
        self.app.notify(f"Text adjusted: contrast {themes.contrast(self.edit['primary'], self.edit['background']):.1f}:1")

    def _rebuild_theme_list(self):
        lv = self.query_one("#theme-list", ListView)
        lv.clear()
        lv.extend([ListItem(Label(n + ("  (custom)" if n not in themes.PRESETS else "")), id=f"th-{i}") for i, n in enumerate(themes.all_themes())])

    def _theme_save(self):
        name = themes.save_custom(self.query_one("#theme-name", Input).value or "My theme", self.edit)
        self.theme_name = name
        store.save({"theme": name})
        self._rebuild_theme_list()
        self.app.apply_theme()
        self.app.notify(f"Saved theme '{name}'.")

    def _theme_delete(self):
        if self.theme_name in themes.PRESETS:
            self.app.notify("Built-in themes can't be deleted.", severity="warning")
            return
        themes.delete_custom(self.theme_name)
        self.theme_name = "Phosphor"
        store.save({"theme": "Phosphor"})
        self._rebuild_theme_list()
        self.app.apply_theme()

    # ---------------------------------------------------------------- music
    def _music_shown(self):
        p = store.get("music_provider")
        self.query_one("#mu-cider").display = p == "cider"
        self.query_one("#mu-spotify").display = p == "spotify"
        self.query_one("#mu-pl").display = p in ("cider", "spotify")

    MAIL_HELP = setup_texts.MAIL_HELP

    def _mail_help(self, addr=""):
        key = setup_texts.mail_help_key(addr, mail.is_microsoft)
        t, body = self.MAIL_HELP[key]
        self.query_one("#mail-help-title", Static).update(t)
        self.query_one("#mail-help", Static).update(body)

    def _cider_test(self):
        store.save({"music_provider": "cider"})
        self.query_one("#mu-prov--cider", RadioButton).value = True
        self._thread(lambda: music.Cider().ready()[1], "#cider-status")

    def _spotify_connect(self):
        cid = self.query_one("#sp-client", Input).value.strip()
        if not cid:
            self._status("#sp-status", "Paste your Client ID first.")
            return
        store.save({"music_provider": "spotify"})
        self.query_one("#mu-prov--spotify", RadioButton).value = True
        self._status("#sp-status", "Approve ARMSTRONG in the browser window that just opened...")
        self._thread(lambda: music.Spotify().login(cid, int(store.get("spotify_port", 8888)))[1], "#sp-status")

    def _spotify_disconnect(self):
        store.set_secret("spotify_tokens", None)
        self._status("#sp-status", "Disconnected.")

    def _pl_refresh(self):
        self._thread(lambda: f"{len(music.provider().playlists(refresh=True))} playlists found.", "#pl-status")

    # ---------------------------------------------------------------- visualizer
    def _viz_restart(self):
        self.query_one("#vz-preview", Viz).start(dict(store.get("visualizer"), enabled=True))

    def _viz_theme(self):
        store.save({"visualizer": {"color": "", "peak_color": ""}})
        t = themes.current()
        self.query_one("#vz-color", Swatch).set_color(t["primary"])
        self.query_one("#vz-peak", Swatch).set_color(t["secondary"])
        self._viz_restart()

    # ---------------------------------------------------------------- home
    # kind: (address label, code label or None, name label or None, can FIND, connect button, help)
    HOME_FORMS = setup_texts.HOME_FORMS

    def _dev_kind_changed(self):
        a, b, c, can_find, go, helptext = self.HOME_FORMS[self.dev_kind]
        self.query_one("#lbl-a", Static).update(a)
        self.query_one("#row-b").display = b is not None
        self.query_one("#lbl-b", Static).update(b or "")
        self.query_one("#dev-b", Input).password = self.dev_kind not in ("http",)
        self.query_one("#row-c").display = c is not None
        self.query_one("#lbl-c", Static).update(c or "")
        self.query_one("#dev-findbtn").display = can_find
        self.query_one("#dev-go", Btn).set_label(go)
        self.query_one("#dev-help", Static).update(helptext)
        self.query_one("#dev-a", Input).placeholder = "http://homeassistant.local:8123" if self.dev_kind in ("applehome", "homeassistant") else ""

    def _refresh_devices(self):
        hl = self.query_one("#hub-list", ListView)
        hl.clear()
        devs = home.devices()
        hl.extend([ListItem(Label(f"{h['name']}   {h['address']}   ({sum(1 for d in devs if d.get('hub') == h['id'])} devices)", markup=False))
                   for h in home.hubs()] or [ListItem(Label("Nothing connected yet.", markup=False))])
        lv = self.query_one("#dev-list", ListView)
        lv.clear()
        lv.extend([ListItem(Label(f"{d['name']}   {d.get('room') or '-'}   ({d['type']}){'   button hidden' if d.get('hidden') else ''}", markup=False))
                   for d in devs] or [ListItem(Label("No devices yet.", markup=False))])
        self._marks()

    def _selected_hub(self):
        idx, hs = self.query_one("#hub-list", ListView).index, home.hubs()
        return hs[idx] if idx is not None and idx < len(hs) else None

    def _selected_dev(self):
        idx, ds = self.query_one("#dev-list", ListView).index, home.devices()
        return ds[idx] if idx is not None and idx < len(ds) else None

    def _hub_sync(self):
        hub = self._selected_hub()
        if not hub:
            return self._status("#hub-status", "Pick a connection first.")
        def go():
            n = home.sync(hub)
            self.app.call_from_thread(self._refresh_devices)
            return f"{n} devices and scenes."
        self._thread(go, "#hub-status")

    def _hub_remove(self):
        hub = self._selected_hub()
        if hub:
            home.remove_hub(hub["id"])
            self._refresh_devices()
            self._status("#hub-status", f"Disconnected {hub['name']} and forgot its key.")

    def _dev_rename(self):
        d, name = self._selected_dev(), self.query_one("#dev-rename", Input).value.strip()
        if d and name:
            home.rename_device(d["id"], name)
            self.query_one("#dev-rename", Input).value = ""
            self._refresh_devices()

    def _dev_test(self):
        d = self._selected_dev()
        if d:
            self._thread(lambda: home.control("id:" + d["id"], "on" if d["type"] == "scene" else "toggle"), "#dev-status")

    def _dev_hide(self):
        d = self._selected_dev()
        if d:
            home.set_hidden(d["id"], not d.get("hidden"))
            self._refresh_devices()

    def _dev_remove(self):
        d = self._selected_dev()
        if d:
            home.remove_device(d["id"])
            self._refresh_devices()

    def _dev_find(self):
        kind = self.dev_kind

        def go():
            found = home.discover_dirigera() if kind == "dirigera" else home.discover_hue()
            if not found:
                return "Nothing found. Type the IP address instead (it's in the maker's app)."
            self.app.call_from_thread(setattr, self.query_one("#dev-a", Input), "value", found[0])
            return f"Found it at {found[0]}." + (f" (also: {', '.join(found[1:])})" if found[1:] else "") + " Now press CONNECT & IMPORT."
        self._status("#dev-add-status", "Looking on your network...")
        self._thread(go, "#dev-add-status")

    def _dev_connect(self):
        kind = self.dev_kind
        a, b, c = (self.query_one(f"#dev-{x}", Input).value.strip() for x in "abc")
        if not a:
            return self._status("#dev-add-status", "Fill in the " + self.HOME_FORMS[kind][0].lower() + " first.")
        say = lambda m: self.app.call_from_thread(self._status, "#dev-add-status", m)

        def done(hub):
            n = home.sync(hub)
            store.save({"home_enabled": True})
            self.app.call_from_thread(self._home_connected)
            return f"Connected. Imported {n} devices and scenes. Type 'home' to control them."

        def go():
            if kind == "http":
                if not (b and c):
                    return "Fill in the name and both links."
                home.add_device({"name": c, "kind": "http", "type": "plug", "on_url": a, "off_url": b})
                store.save({"home_enabled": True})
                self.app.call_from_thread(self._home_connected)
                return f"Added {c}."
            if kind == "dirigera":
                tok, msg = home.dirigera_pair(a, on_waiting=lambda: say("Now press the action button on the bottom of the hub (you have 90 seconds)..."))
                return done(home.add_hub(kind, a, tok)) if tok else msg
            if kind == "hue":
                say("Press the round button on the Hue bridge now (30 seconds)...")
                key, msg = home.hue_pair(a)
                return done(home.add_hub(kind, a, key)) if key else msg
            if kind == "tradfri":
                if not b:
                    return "Type the security code from the bottom of the gateway."
                say("Pairing (the first time this installs a small extra package; it can take a minute)...")
                cred, msg = home.tradfri_pair(a, b)
                return done(home.add_hub(kind, a, cred)) if cred else msg
            url = a if a.startswith(("http://", "https://")) else "http://" + a
            if not b:
                return "Paste a long-lived token from Home Assistant."
            say("Connecting to Home Assistant...")
            try:
                home.ha_check(url, b)
            except Exception as e:
                return f"Home Assistant said no: {e}. Check the address and the token."
            return done(home.add_hub(kind, url, b, "Apple Home (via Home Assistant)" if kind == "applehome" else "Home Assistant"))
        self._thread(go, "#dev-add-status")

    def _home_connected(self):
        self.query_one("#home-on", Checkbox).value = True
        self.query_one("#dev-b", Input).value = ""
        self._refresh_devices()

    # ---------------------------------------------------------------- models
    def _wanted(self):
        return [k for k in models.FEATURES if self.query_one(f"#ft-{k}", Checkbox).value]

    def _refresh_models(self):
        wanted = self._wanted()
        if not hasattr(self, "_hw"):
            self._hw = models.hardware()
        hw = self._hw
        best, _ = models.recommend(wanted, hw)
        txt = models.needs_text(wanted) + (f"\nRecommended for this computer: {best['name']} ({best['tag']})" if best else "\nNothing with those features fits this computer.")
        self.query_one("#ft-needs", Static).update(txt)
        lines = []
        for u, label in (("gaming", "While gaming   "), ("work", "Work / everyday")):
            m, why = models.recommend_for(u, wanted, hw)
            lines.append(f"{label}  {m['name']} ({m['size']:.1f} GB): {why}" if m else f"{label}  {why}")
        self.query_one("#ft-rec", Static).update("\n".join(lines))
        self._shown_models = [m for m in models.CATALOG if set(wanted) | {"chat"} <= set(m["features"])]
        lv = self.query_one("#model-list", ListView)
        lv.clear()
        marks = {"gpu": "[+]", "cpu": "[~]", None: "[x]"}
        lv.extend([ListItem(Label(f"{marks[models.fits(m, hw)]} {m['name']:<32} {m['size']:>4.1f} GB   RAM {m['ram']:>2} GB   GPU {m['vram']:>2} GB"
                                  + ("   * recommended" if best and m is best else ""), markup=False)) for m in self._shown_models])
        if not getattr(self, "_inst_fetching", False):
            self._inst_fetching = True

            def fetch():
                names = models.installed()
                running = bool(names) or models.ollama_running()
                self._inst_fetching = False
                self.app.call_from_thread(self._show_installed, names, running)
            threading.Thread(target=fetch, daemon=True).start()

    def _show_installed(self, names, running):
        il = self.query_one("#inst-list", ListView)
        il.clear()
        self._installed = names
        if self._installed:
            il.extend([ListItem(Label(models.display_name(n) + (f"   ({n})" if models.display_name(n) != n else "")
                                      + ("   <- in use" if n == store.get("model") else ""), markup=False)) for n in self._installed])
        elif running:
            il.append(ListItem(Label("None yet: pick one above and press INSTALL.", markup=False)))
        elif models.find_ollama():
            il.append(ListItem(Label("Starting Ollama (the AI engine)... this list fills in by itself.", markup=False)))
            if not getattr(self, "_starting_ollama", False):
                self._starting_ollama = True

                def go():
                    ok = models.start_ollama(60)
                    self._starting_ollama = False
                    if ok:
                        self.app.call_from_thread(self._refresh_models)
                    else:
                        self.app.call_from_thread(lambda: (self.query_one("#inst-list", ListView).clear(),
                            self.query_one("#inst-list", ListView).append(ListItem(Label("Ollama didn't start: the reason is just below.", markup=False))),
                            self._status("#inst-status", models.start_problem_text())))
                threading.Thread(target=go, daemon=True).start()
        else:
            il.append(ListItem(Label("Ollama isn't installed. Get it free from ollama.com (it runs the AI), then come back here.", markup=False)))

    # ---------------------------------------------------------------- ARMSTRONG's own engine
    def _brain_refresh(self):
        from armstrong.services import brain
        try:
            self.query_one("#brain-status", Static).update(brain.status_text())
        except Exception:
            pass

    def _brain_setup(self, update=False):
        from armstrong.services import brain
        bar = self.query_one("#brain-prog", ProgressBar)
        bar.display = True
        bar.update(total=100, progress=0)

        app = self.app

        def safe(fn, *a, **k):                   # Settings may have been closed meanwhile: the setup carries on anyway
            try:
                app.call_from_thread(fn, *a, **k)
            except Exception:
                pass

        def prog(text, pct=None):
            safe(self._status, "#brain-status", text)
            if pct is not None:
                safe(bar.update, progress=pct)

        def go():
            ok, msg = brain.run_setup(prog, update_runtime=update)
            safe(setattr, bar, "display", False)
            safe(app.say, msg, "accent" if ok else "alert")
            return msg
        self._status("#brain-status", "Starting... (you can close Settings: it carries on, and the chat says when it's done)")
        self._thread(go, "#brain-status")

    def _brain_browse(self):
        def pick():
            p = models.pick_folder("Choose where ARMSTRONG keeps its engine and models")
            if p:
                self.app.call_from_thread(lambda: setattr(self.query_one("#brain-folder", Input), "value", p))
        threading.Thread(target=pick, daemon=True).start()

    def _brain_folder(self):
        from armstrong.services import brain
        where = self.query_one("#brain-folder", Input).value.strip()
        if not where:
            return self._status("#brain-status", "Type or BROWSE to a folder first, e.g. D:\\ARMSTRONG")
        self._status("#brain-status", f"Moving the engine's files to {brain.target_for(where)}...")
        self._thread(lambda: brain.move_to(where, lambda t, p=None: None) + "\n" + brain.status_text(), "#brain-status")

    def _brain_use(self, engine):
        from armstrong.services import brain
        self._status("#brain-status", brain.use(engine) + "\n" + brain.status_text())

    def _brain_unload(self):
        from armstrong.services import brain
        brain.stop()
        self._status("#brain-status", "Both models are unloaded; they load again with your next message.\n" + brain.status_text())

    def _model_install(self):
        idx = self.query_one("#model-list", ListView).index
        if idx is None or idx >= len(getattr(self, "_shown_models", [])):
            return self._status("#model-status", "Pick a model in the list first.")
        m = self._shown_models[idx]
        self._pull(m["tag"], m.get("template_from"))

    def _model_custom(self):
        tag = self.query_one("#model-custom", Input).value.strip()
        if tag:
            self._pull(tag, None)

    def _pull(self, tag, template_from):
        need = next((m["size"] for m in models.CATALOG if m["tag"] == tag), 0) * 1024 ** 3
        free = models.free_space(models.models_dir())
        if need and 0 <= free < need + 512 * 1024 ** 2:
            return self._status("#model-status", f"Not enough space: {tag} needs {need / 1024 ** 3:.1f} GB but only {free / 1024 ** 3:.1f} GB is free there. "
                                                  "Pick another drive under WHERE AI MODELS ARE KEPT (further down).")
        if not models.ollama_running():
            self._status("#model-status", "Starting Ollama (the AI engine, up to a minute the first time)... the download begins by itself.")

            def start_then_pull():
                if models.start_ollama(60):
                    self.app.call_from_thread(self._pull, tag, template_from)
                else:
                    self.app.call_from_thread(self._status, "#model-status", models.start_problem_text())
            threading.Thread(target=start_then_pull, daemon=True).start()
            return
        bar = self.query_one("#model-prog", ProgressBar)
        bar.display = True
        bar.update(total=100, progress=0)

        def prog(done, total, status):
            if total:
                self.app.call_from_thread(bar.update, progress=done * 100 / total)
            self.app.call_from_thread(self._status, "#model-status", f"{tag}: {status}")

        def go():
            models.pull(tag, prog)
            use = tag
            if template_from:
                models.pull(template_from, prog)
                use = "armstrong-" + tag.split("/")[-1].split(":")[0].lower()[:40]
                models.make_alias(use, tag, template_from)
            store.save({"model": use})
            self.app.call_from_thread(self._refresh_models)
            return f"Installed. {store.get('bot_name')} now uses {use}."

        self._thread(go, "#model-status")

    def _drives_show(self):
        try:
            lv = self.query_one("#drive-list", ListView)
        except Exception:
            return
        cur = models.models_dir()
        free = models.free_space(cur)
        self.query_one("#models-where", Static).update(
            f"Now: {cur}" + (f"   ({free / 1024 ** 3:.1f} GB free on that drive)" if free >= 0 else ""))
        self._drives = models.drives()
        lv.clear()
        here = os.path.splitdrive(os.path.abspath(cur))[0].upper()
        rows = []
        for root, fr, tot in self._drives:
            tag = "   <- models are here" if os.path.splitdrive(root)[0].upper() == here else ""
            warn = "   (nearly full)" if fr < 8 * 1024 ** 3 else ""
            rows.append(ListItem(Label(f"{root:<6} {fr / 1024 ** 3:>7.1f} GB free of {tot / 1024 ** 3:>6.0f} GB{warn}{tag}", markup=False)))
        if rows:
            lv.extend(rows)
        self._drive_armed = None
        self.query_one("#drive-prog", ProgressBar).display = False
        self._strays = models.stray_models()
        note, btn = self.query_one("#stray-note", Static), self.query_one("#stray-btn")
        if self._strays:
            d, size = self._strays[0]
            note.update(f"Found {size / 1024 ** 3:.1f} GB of models in {d} that Ollama can't see (they were downloaded before the "
                        "models folder changed). Press MOVE THEM HERE to use them" + (" and free space on that drive." if size else "."))
        note.display = btn.display = bool(self._strays)

    def _stray_move(self):
        if not getattr(self, "_strays", None):
            return
        src = self._strays[0][0]
        bar = self.query_one("#drive-prog", ProgressBar)
        bar.display = True
        bar.update(total=100, progress=0)

        def prog(done, total, msg):
            self.app.call_from_thread(bar.update, progress=done * 100 / max(1, total))
            self.app.call_from_thread(self._status, "#drive-status", msg)

        def go():
            msg = models.bring_models_from(src, prog)
            self.app.call_from_thread(self._drives_show)
            self.app.call_from_thread(self._refresh_models)
            return msg
        self._thread(go, "#drive-status")

    def _drive_target(self, root):
        """C: (where Windows lives) keeps Ollama's usual folder; other drives get an 'AI models' folder."""
        sysdrive = os.environ.get("SystemDrive", "C:").upper()
        if os.path.splitdrive(root)[0].upper() == sysdrive:
            return os.path.join(os.path.expanduser("~"), ".ollama", "models")
        return os.path.join(root, "AI models")

    def _folder_browse(self):
        def go():
            p = models.pick_folder("Choose where ARMSTRONG keeps AI models", models.models_dir())
            if p:
                self.app.call_from_thread(lambda: setattr(self.query_one("#models-folder", Input), "value", p))
                return f"Picked {p}. Press KEEP AI MODELS IN THIS FOLDER to move them there."
            return "No folder picked. You can also type one in the box." if models.P.WIN else \
                "No folder picker on this computer: type the folder in the box instead."
        self._status("#drive-status", "Opening the folder picker (it may open behind this window)...")
        self._thread(go, "#drive-status")

    def _folder_move(self):
        raw = self.query_one("#models-folder", Input).value.strip()
        if not raw:
            return self._status("#drive-status", "Type a folder or press BROWSE first.")
        target = models.models_target(raw)
        if not models.writable(target):
            return self._status("#drive-status", f"Windows won't let ARMSTRONG write to {target}. Pick a folder you own (not Program Files).")
        self._drive_go(target)

    def _drive_move(self):
        idx = self.query_one("#drive-list", ListView).index
        if idx is None or idx >= len(getattr(self, "_drives", [])):
            return self._status("#drive-status", "Pick a drive in the list first.")
        self._drive_go(self._drive_target(self._drives[idx][0]))

    def _drive_go(self, target):
        if os.path.normcase(os.path.abspath(target)) == os.path.normcase(os.path.abspath(models.models_dir())):
            return self._status("#drive-status", "Your AI models are already kept there.")
        cur = os.path.normcase(os.path.abspath(models.models_dir()))
        if os.path.normcase(os.path.abspath(target)).startswith(cur + os.sep):
            return self._status("#drive-status", "Pick a folder outside the one your models are in now.")
        if getattr(self, "_drive_armed", None) != target:
            self._drive_armed = target
            have = models.folder_size(models.models_dir()) if os.path.isdir(models.models_dir()) else 0
            return self._status("#drive-status", f"Models will go in {target}" + (f" ({have / 1024 ** 3:.1f} GB to move)" if have else "")
                                + ". Ollama stops for a moment. Press again to go ahead.")
        self._drive_armed = None
        bar = self.query_one("#drive-prog", ProgressBar)
        bar.display = True
        bar.update(total=100, progress=0)

        def prog(done, total, msg):
            self.app.call_from_thread(bar.update, progress=done * 100 / max(1, total))
            self.app.call_from_thread(self._status, "#drive-status", msg)

        def go():
            msg = models.move_models(target, prog)
            self.app.call_from_thread(self._drives_show)
            self.app.call_from_thread(self._refresh_models)
            return msg
        self._thread(go, "#drive-status")

    def _model_use_installed(self):
        idx = self.query_one("#inst-list", ListView).index
        if idx is None or idx >= len(getattr(self, "_installed", [])):
            return self._status("#inst-status", "Nothing to pick yet." if not getattr(self, "_installed", []) else "Pick a model in the list first.")
        store.save({"model": self._installed[idx]})
        self._refresh_models()
        self._status("#inst-status", f"Now using {models.display_name(self._installed[idx])}.")

    def _model_rename(self):
        idx = self.query_one("#inst-list", ListView).index
        if idx is None or idx >= len(getattr(self, "_installed", [])):
            return self._status("#inst-status", "Pick a model in the list first.")
        tag, new = self._installed[idx], self.query_one("#model-rename", Input).value.strip()
        models.set_display_name(tag, new)
        self.query_one("#model-rename", Input).value = ""
        self._refresh_models()
        self._status("#inst-status", f"Renamed to {new}." if new else f"Back to its real name, {tag}.")

    def _hotkey_set(self):
        from armstrong.core import platform as P
        k = self.query_one("#hk-key", KeyCapture).key
        if not k:
            return self._status("#hk-status", "Click the key box and press a key first.")
        self._status("#hk-status", "Setting...")
        self._thread(lambda: P.set_hotkey(k), "#hk-status")

    @on(KeyCapture.Captured, "#hk-key")
    def _hotkey_caught(self, e):
        self._hotkey_set()

    def _hotkey_clear(self):
        from armstrong.core import platform as P
        store.save({"hotkey": ""})
        cap = self.query_one("#hk-key", KeyCapture); cap.key = ""; cap._show()
        self._thread(lambda: P.set_hotkey(""), "#hk-status")

    def _win_apply(self):
        from armstrong.core import window
        w = store.get("window")
        if w["pos"] == "normal":
            return self._status("#win-status", "Saved. ARMSTRONG will open wherever your terminal normally puts it.")
        self._status("#win-status", window.place(w["pos"], w["size"]) or "Saved.")

    # ---------------------------------------------------------------- mail, steam, updates
    def _refresh_accounts(self):
        lv = self.query_one("#acct-list", ListView)
        lv.clear()
        lv.extend([ListItem(Label(f"{a['address']}   ({a['server']})", markup=False)) for a in mail.accounts()]
                  or [ListItem(Label("No accounts yet.", markup=False))])
        self._marks()

    def _sel_acct(self):
        idx, ac = self.query_one("#acct-list", ListView).index, mail.accounts()
        return ac[idx] if idx is not None and idx < len(ac) else None

    def _acct_test(self):
        a = self._sel_acct()
        if a:
            self._thread(lambda: f"Connected: {mail.test(a)} emails in the inbox.", "#acct-status")

    def _acct_remove(self):
        a = self._sel_acct()
        if a:
            mail.remove_account(a["id"])
            self._refresh_accounts()
            self._status("#acct-status", f"Removed {a['address']} and forgot its password.")

    def _mail_test(self):
        addr = self.query_one("#mail-addr", Input).value.strip()
        pw = self.query_one("#mail-pass", Input).value
        server = self.query_one("#mail-server", Input).value.strip()
        if "@" not in addr or not pw:
            return self._status("#mail-status", "Type the email address and its app password.")
        if mail.is_microsoft(addr) and not server:
            return self._status("#mail-status", "Outlook.com / Hotmail don't allow app passwords for other apps any more, so they can't be added.")
        server = server or mail.guess_server(addr)
        self.query_one("#mail-server", Input).value = server

        def go():
            acct = mail.add_account(addr, pw, server)
            try:
                n = mail.test(acct)
            except Exception as e:
                mail.remove_account(acct["id"])
                return f"Couldn't sign in: {e}. Check the app password and the server."
            self.app.call_from_thread(self._mail_added)
            return f"Added. {n} emails in the inbox. Type 'mailbox' to read them."
        self._status("#mail-status", "Signing in...")
        self._thread(go, "#mail-status")

    def _mail_added(self):
        self.query_one("#mail-addr", Input).value = ""
        self.query_one("#mail-pass", Input).value = ""
        self.query_one("#mail-server", Input).value = ""
        self.query_one("#mail-on", Checkbox).value = True
        self._refresh_accounts()

    def _nick_show(self):
        nn = steam.nicknames()
        self.query_one("#nick-list", Static).update("\n".join(f"  {k}  ->  {v['name']}" for k, v in sorted(nn.items())) or "  (no nicknames yet)")

    def _nick_add(self):
        short = self.query_one("#nick-short", Input).value.strip()
        game = self.query_one("#nick-game", Input).value.strip()
        if not short or not game:
            return self._status("#nick-status", "Type a nickname and part of the game's name.")
        g = steam.find(game)
        if not g:
            m = steam.matches(game)
            return self._status("#nick-status", ("Be more specific: " + ", ".join(x[1]["name"] for x in m[:3])) if m else f"No installed game matches '{game}'.")
        k = steam.set_nickname(short, g)
        self._status("#nick-status", f"'{k}' now starts {g['name']}.")
        self.query_one("#nick-short", Input).value = ""; self.query_one("#nick-game", Input).value = ""
        self._nick_show()

    def _steam_find(self):
        self._thread(lambda: f"{len(steam.games())} installed games found.", "#steam-status")

    def _up_check(self):
        def go():
            newer, m = updater.check()
            return f"Version {m['version']} is available: {m.get('notes', '')}" if newer else (m if isinstance(m, str) else "You're up to date.")
        self._thread(go, "#up-status")

    def _up_install(self):
        def go():
            self.app.call_from_thread(self._status, "#up-status", "Checking...")
            newer, m = updater.check()
            if not newer:
                return m if isinstance(m, str) else f"You're up to date ({VERSION})."
            updater.apply(m, lambda p: self.app.call_from_thread(self._status, "#up-status", f"Downloading {m['version']}... {p}%"))
            self.app.call_from_thread(self._status, "#up-status", f"Updated to {m['version']}. Restarting...")
            import time
            time.sleep(1.5)
            self.app.call_from_thread(self.app.restart_app)
            return None
        self._thread(go, "#up-status")

    def _desk_get(self):
        def go():
            last = [-10]

            def prog(p):
                if p >= last[0] + 10 or p == 100:
                    last[0] = p
                    self.app.call_from_thread(self._status, "#desk-status", f"Downloading the desktop app... {p}%")
            try:
                return updater.desktop_upgrade(prog)
            except Exception as ex:
                return f"The desktop app couldn't be installed, nothing was changed: {ex}"
        self._status("#desk-status", "Checking the update channel...")
        self._thread(go, "#desk-status")

    def _desk_open(self):
        self._status("#desk-status", updater.desktop_open())

    def _up_rollback(self):
        def go():
            msg = updater.rollback()
            if msg.startswith("Went back"):
                import time
                self.app.call_from_thread(self._status, "#up-status", msg.replace("Restart ARMSTRONG.", "Restarting..."))
                time.sleep(1.5)
                self.app.call_from_thread(self.app.restart_app)
                return None
            return msg
        self._thread(go, "#up-status")
