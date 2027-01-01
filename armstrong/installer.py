"""The first-run setup wizard (python -m armstrong setup). Every step can be skipped and redone later in Settings."""
from rich.text import Text
from textual import on
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.binding import Binding
from textual.widgets._collapsible import CollapsibleTitle
from textual.widgets import TextArea, Collapsible, Checkbox, ContentSwitcher, Input, Label, ListItem, ListView, ProgressBar, Static

from armstrong import VERSION
from armstrong.core import art, store, themes
from armstrong.services import models
from armstrong.ui.widgets import Btn, XCheckbox

STEPS = ["welcome", "names", "model", "extras", "look", "done"]

CSS = """
Screen { align: center middle; }
#wiz { width: 90; max-width: 98%; height: 46; max-height: 98%; padding: 0 2; }
#wiz-head { height: auto; margin: 1 0 0 0; }
#wiz-body { height: 1fr; }
#wiz-body Vertical { height: auto; }
#wiz-foot { height: auto; dock: bottom; padding: 1 0 0 0; }
#w-dlrow { height: auto; }
#w-dlrow > Horizontal { height: 1; }
#wiz-nav { height: 1; margin: 1 0 1 0; }
#wiz-keys { height: 1; }
.field { height: 1; margin: 1 0 0 0; }
.field Static { width: 22; }
.field Input { width: 1fr; }
#w-models { height: auto; max-height: 16; margin: 1 0 0 0; }
#w-have { height: auto; max-height: 6; }
#w-mstatus { height: auto; width: 1fr; }
#w-rec { height: auto; margin: 0 0 0 2; }
#w-recbtns { height: 1; margin: 0 0 1 2; }
.gap { height: 1; }
"""


def note(t):
    return Static(t, classes="dim", markup=False)


def title(t):
    return Static(t, classes="title")


class Wizard(App):
    TITLE = "ARMSTRONG SETUP"
    CSS = CSS
    BINDINGS = [Binding("enter", "enter_key", show=False, priority=True), Binding("backspace", "back_key", show=False, priority=True),
                Binding("pageup", "scroll_body(-1)", show=False, priority=True), Binding("pagedown", "scroll_body(1)", show=False, priority=True)]

    def action_scroll_body(self, pages):
        if self.screen is self.screen_stack[0]:
            body = self.query_one("#wiz-body")
            body.scroll_to(y=body.scroll_y + pages * max(3, body.size.height - 2), animate=False)

    def check_action(self, action, parameters):
        if action in ("enter_key", "back_key", "scroll_body"):
            if self.screen is not self.screen_stack[0]:
                return False                 # a settings page opened from EXTRAS handles its own keys
            if action == "back_key" and isinstance(self.focused, (Input, TextArea)):
                return False                 # backspace deletes text in a text box
        return True

    def action_enter_key(self):
        f = self.focused
        if isinstance(f, Btn):
            return f.press()
        if f is not None and f.id == "w-models":
            return self._download()          # Enter on a model downloads it
        if f is not None and f.id == "w-theme":
            f.action_select_cursor()         # Enter on a theme applies it, then moves on
        if isinstance(f, CollapsibleTitle):
            return f.parent.action_toggle() if hasattr(f.parent, "action_toggle") else None
        self.next()

    def action_back_key(self):
        if 0 < self.i < len(STEPS) - 1:
            self.back()

    def on_key(self, event):
        # arrow keys move between the buttons on screen
        f = self.focused
        if isinstance(f, Btn) and event.key in ("left", "right", "up", "down"):
            btns = [b for b in self.screen.query(Btn) if b.display and b.parent.display and b.region.width]
            if f in btns and event.key in ("left", "right"):
                i = btns.index(f) + (1 if event.key == "right" else -1)
                btns[i % len(btns)].focus()
            elif event.key == "up":
                self.screen.focus_previous()
            else:
                self.screen.focus_next()
            event.stop()

    def __init__(self):
        super().__init__()
        self.i = 0
        self.pick = None
        self.shown = []

    def compose(self) -> ComposeResult:
        hw = models.hardware()
        gpu = f"{hw['gpu']} ({hw['vram']:.0f} GB)" if hw["gpu"] else "no NVIDIA graphics card found"
        with Vertical(id="wiz", classes="panel"):
            yield Static("", id="wiz-head")
            with VerticalScroll(id="wiz-body"):
                with ContentSwitcher(initial="s-welcome", id="sw"):
                    yield Vertical(
                        Static("", id="w-art"),
                        note(f"Version {VERSION}. This takes a couple of minutes. Everything you enter stays on this computer."),
                        note("You can skip any step and set it up later from [SETTINGS]."), id="s-welcome")
                    yield Vertical(
                        title("NAME YOUR ASSISTANT"),
                        note("It will answer to this name. You can change it any time (or type 'name <new name>')."),
                        Horizontal(Static("Assistant's name"), Input(store.get("bot_name") or "ARMSTRONG", id="w-bot"), classes="field"),
                        Horizontal(Static("Your name (optional)"), Input(store.get("user_name", ""), id="w-user"), classes="field"), id="s-names")
                    yield Vertical(
                        title("CHOOSE ITS BRAIN"),
                        note(f"This computer: {hw['ram']:.0f} GB RAM, {gpu}."),
                        Static("ALREADY ON THIS PC", classes="title", id="w-have-title"),
                        Static("Looking for AI models you already have...", id="w-have-note", classes="dim", markup=False),
                        ListView(id="w-have"),
                        Btn("USE THIS ONE (nothing to download)", on_press=self._use_have, id="w-have-btn"),
                        Static("", id="w-have-gap"),
                        Static("OR DOWNLOAD ONE", classes="title"),
                        note("Tick what you want it to do; I'll show what that needs and suggest a model."),
                        *[XCheckbox(lbl, key in ("chat", "tools"), id=f"wf-{key}") for key, lbl in models.FEATURES.items()],
                        Static("", id="w-needs", classes="accent", markup=False),
                        Collapsible(Static("", id="w-rec", markup=False),
                                    Horizontal(Btn("PICK: LOW SPEC / GAMING", on_press=lambda: self._use_rec("gaming")),
                                               Btn("PICK: HIGH SPEC / WORK", on_press=lambda: self._use_rec("work")), id="w-recbtns"),
                                    title="(i) Recommended for you", collapsed=True, collapsed_symbol=">", expanded_symbol="v", id="w-reccard"),
                        note("[+] runs well here   [~] runs slowly (CPU)   [x] too big"),
                        ListView(id="w-models"), id="s-model")
                    yield Vertical(
                        title("EXTRAS"),
                        note("Tick the ones you'd like. Each opens its own short setup now; untick to skip (you can turn any on later in Settings)."),
                        XCheckbox("Music: Apple Music (Cider) or Spotify", False, id="wx-music"),
                        XCheckbox("HOME: IKEA, Apple Home, Hue or Home Assistant lights, plugs and blinds", False, id="wx-home"),
                        XCheckbox("Mail: read your email", False, id="wx-mail"),
                        note("Steam games, web search and the in-app browser work without any setup."),
                        Static(""), Horizontal(Btn("SET UP TICKED EXTRAS NOW", on_press=self._extras), classes="field"),
                        Static("", id="wx-status", classes="accent", markup=False), id="s-extras")
                    yield Vertical(
                        title("LOOK"),
                        note("Pick a theme (you can make your own later with the colour wheel)."),
                        ListView(*[ListItem(Label(n, markup=False)) for n in themes.PRESETS], id="w-theme"),
                        XCheckbox("Audio visualizer", True, id="w-viz"),
                        XCheckbox("Start-up screen", True, id="w-splash"), id="s-look")
                    yield Vertical(Static("", id="w-done"), id="s-done")
            with Vertical(id="wiz-foot"):       # always on screen, however small the window
                with Vertical(id="w-dlrow"):
                    yield Horizontal(Btn("DOWNLOAD SELECTED", on_press=self._download, id="b-dl"), Static("", id="w-mstatus", classes="accent", markup=False))
                    yield ProgressBar(total=100, show_eta=False, id="w-prog")
                with Horizontal(id="wiz-nav"):
                    yield Btn("BACK", on_press=self.back, id="b-back")
                    yield Btn("SKIP", on_press=self.next, id="b-skip")
                    yield Btn("NEXT", on_press=self.next, id="b-next")
                yield Static("enter = next   backspace = back   arrows/tab move   space ticks a box", id="wiz-keys", classes="dim", markup=False)

    def on_mount(self):
        self.stylesheet.add_source(themes.css(), read_from=("armstrong", "theme"), is_default_css=False)
        self.refresh_css(animate=False)
        t = themes.current()
        self.query_one("#w-art", Static).update(Text("\n".join(art.frame(art.clean(art.DEFAULT_ART), "double", 1)), style=t["primary"], no_wrap=True))
        self.query_one("#w-prog").display = False
        for b in self.query(Btn):
            b.can_focus = True
        self._models()
        self._show()
        self._find_have()

    def _find_have(self):
        """Models already installed in Ollama (starting Ollama if needed), so you can pick one instead of downloading."""
        import threading
        lv, btn = self.query_one("#w-have", ListView), self.query_one("#w-have-btn")
        lv.display = btn.display = False

        def go():
            if not models.ollama_running() and models.find_ollama():
                self.call_from_thread(self.query_one("#w-have-note", Static).update,
                                      "Starting Ollama to look for models you already have (up to a minute the first time)...")
                models.start_ollama(60)
            names = [n for n in models.installed() if "embed" not in n.lower()]
            self.call_from_thread(self._show_have, names)
        threading.Thread(target=go, daemon=True).start()

    def _show_have(self, names):
        lv, btn, note_ = self.query_one("#w-have", ListView), self.query_one("#w-have-btn"), self.query_one("#w-have-note", Static)
        self.have = names
        lv.clear()
        if names:
            lv.extend([ListItem(Label(n, markup=False)) for n in names])
            lv.index = 0
            note_.update(f"You already have {len(names)} model{'s' if len(names) != 1 else ''}. Pick one and press USE THIS ONE, or download another below.")
        elif not models.find_ollama():
            note_.update("None yet (Ollama isn't installed, so pick a model below: it's installed with it).")
        elif not models.ollama_running():
            note_.update("Couldn't check: " + models.start_problem_text())
        else:
            note_.update("None yet: pick one below to download.")
        lv.display = btn.display = bool(names)

    def _use_have(self):
        idx = self.query_one("#w-have", ListView).index
        if idx is None or idx >= len(getattr(self, "have", [])):
            return
        store.save({"model": self.have[idx]})
        self.query_one("#w-have-note", Static).update(f"COMPLETE: using {self.have[idx]}.")
        self.set_timer(0.8, self.next)

    def _show(self):
        step = STEPS[self.i]
        self.query_one("#sw", ContentSwitcher).current = f"s-{step}"
        t = themes.current()
        head = Text()
        head.append("ARMSTRONG SETUP  ", style=f"bold {t['secondary']}")
        head.append(" ".join(("■" if j <= self.i else "□") for j in range(len(STEPS))), style=t["primary"])
        head.append(f"   step {self.i + 1} of {len(STEPS)}", style=t["dim"])
        self.query_one("#wiz-head", Static).update(head)
        self.query_one("#b-back").display = 0 < self.i < len(STEPS) - 1
        self.query_one("#b-skip").display = step in ("model", "extras")
        self.query_one("#b-next", Btn).set_label({"welcome": "BEGIN", "done": "LAUNCH ARMSTRONG"}.get(step, "NEXT"))
        self.query_one("#w-dlrow").display = step == "model"
        self.query_one("#wiz-keys", Static).update(
            ("enter on a model = download it   " if step == "model" else "enter = next   ")
            + "backspace = back   arrows/tab move   space ticks   PgUp/PgDn scroll")
        if step == "done":
            self._summary()
        first = {"names": "#w-bot", "model": "#w-models", "extras": "#wx-music", "look": "#w-theme"}.get(step, "#b-next")
        self.call_after_refresh(self.query_one(first).focus)
        self.query_one("#wiz-body").scroll_home(animate=False)

    def back(self):
        self.i = max(0, self.i - 1)
        self._show()

    def next(self):
        step = STEPS[self.i]
        if step == "names":
            store.save({"bot_name": (self.query_one("#w-bot", Input).value.strip() or "ARMSTRONG")[:24],
                        "user_name": self.query_one("#w-user", Input).value.strip()[:40]})
        if step == "look":
            store.save({"visualizer": {"enabled": self.query_one("#w-viz", Checkbox).value},
                        "splash": {"enabled": self.query_one("#w-splash", Checkbox).value}})
        if step == "done":
            store.save({"first_run_done": True})
            self.exit("launch")
            return
        self.i = min(len(STEPS) - 1, self.i + 1)
        self._show()

    # -- model step
    def _wanted(self):
        return [k for k in models.FEATURES if self.query_one(f"#wf-{k}", Checkbox).value]

    @on(Checkbox.Changed)
    def _ft(self, e):
        if e.checkbox.id and e.checkbox.id.startswith("wf-"):
            self._models()

    def _models(self):
        if not hasattr(self, "_hw"):
            self._hw = models.hardware()
        hw, wanted = self._hw, self._wanted()
        best, _ = models.recommend(wanted, hw)
        self.query_one("#w-needs", Static).update(models.needs_text(wanted) + (f"\nSuggested for this computer: {best['name']}" if best else "\nNothing with those features fits; untick something."))
        need = set(wanted) | {"chat"}
        self.shown = list(models.CATALOG)     # always the same six, in order
        lv = self.query_one("#w-models", ListView)
        lv.clear()
        marks = {"gpu": "[+]", "cpu": "[~]", None: "[x]"}
        self.recs = {u: models.recommend_for(u, wanted, hw) for u in ("gaming", "work")}
        lines = []
        for u, label in (("gaming", "Low spec / gaming"), ("work", "High spec / work ")):
            m, why = self.recs[u]
            lines.append(f"{label}  {m['name']} ({m['size']:.1f} GB): {why}" if m else f"{label}  {why}")
        lines.append("The gaming pick also frees the graphics card 1 minute after you stop chatting.")
        self.query_one("#w-rec", Static).update("\n".join(lines))
        g, w = self.recs["gaming"][0], self.recs["work"][0]
        if g is w and w is not None:      # same pick twice: offer the next lighter model for low spec / gaming
            lighter = [m for m in self.shown if need <= set(m["features"]) and m["size"] < w["size"] and models.fits(m, hw)
                       and ("uncensored" in need or "uncensored" not in m["features"])]
            g = max(lighter, key=lambda m: (m["quality"], -m["size"])) if lighter else g
            self.recs["gaming"] = (g, self.recs["gaming"][1])
        self.query_one("#w-reccard", Collapsible).title = ("(i) Recommended:  low spec / gaming -> " + (g["name"] if g else "none")
                                                         + "   high spec / work -> " + (w["name"] if w else "none"))
        t = themes.current()
        items = []
        for m in self.shown:
            txt = Text(f"{marks[models.fits(m, hw)]} {m['name']:<26} {m['size']:>4.1f} GB  RAM {m['ram']:>2}  GPU {m['vram']:>2}",
                       style="" if models.fits(m, hw) else t["dim"])
            for tag, lab in ((g, "  for low spec PCs"), (w, "  for high spec PCs")):
                if tag is m:
                    txt.append(lab, style="bold")
            items.append(ListItem(Label(txt)))
        lv.extend(items)
        if best in self.shown:
            lv.index = self.shown.index(best)

    def _use_rec(self, use):
        m = self.recs.get(use, (None, ""))[0]
        if not m or m not in self.shown:
            return self.query_one("#w-mstatus", Static).update("No model fits that; untick a feature.")
        self.query_one("#w-models", ListView).index = self.shown.index(m)
        store.save({"usage": use, "keep_alive": "1m" if use == "gaming" else "30m"})
        self.query_one("#w-mstatus", Static).update(f"Selected {m['name']} for {'gaming' if use == 'gaming' else 'work'}. Press DOWNLOAD SELECTED.")

    def _download(self):
        idx = self.query_one("#w-models", ListView).index
        if idx is None or idx >= len(self.shown):
            return self.query_one("#w-mstatus", Static).update("Pick a model first.")
        m = self.shown[idx]
        free = models.free_space(models.models_dir())
        if 0 <= free < (m["size"] + 0.5) * 1024 ** 3:
            return self.query_one("#w-mstatus", Static).update(
                f"Not enough space: {m['name']} needs {m['size']:.1f} GB, only {free / 1024 ** 3:.1f} GB is free on that drive. Pick a smaller "
                "model, or SKIP and choose another drive in Settings > AI model > WHERE AI MODELS ARE KEPT.")
        if not models.ollama_running():
            if not models.find_ollama():
                return self.query_one("#w-mstatus", Static).update("Ollama isn't installed. Get it free from ollama.com, then press DOWNLOAD again (or SKIP).")
            if getattr(self, "_starting", False):
                return
            self._starting = True
            self.query_one("#w-mstatus", Static).update("Starting Ollama (the AI engine, up to a minute the first time)... the download begins by itself.")
            import threading

            def go():
                ok = models.start_ollama(60)
                self._starting = False
                if ok:
                    self.call_from_thread(self._download)
                else:
                    self.call_from_thread(self.query_one("#w-mstatus", Static).update, models.start_problem_text())
            threading.Thread(target=go, daemon=True).start()
            return
        bar = self.query_one("#w-prog", ProgressBar)
        bar.display = True

        def say(text):
            self.call_from_thread(self.query_one("#w-mstatus", Static).update, text)

        def prog(done, total, status):
            st = (status or "").lower()
            if total:
                self.call_from_thread(bar.update, total=100, progress=min(100, done * 100 / total))
            if st == "success":
                return
            if total and done < total:
                say(f"Downloading {m['name']}: {done / 1e9:.2f} of {total / 1e9:.2f} GB ({done * 100 / total:.0f}%)")
            elif "verifying" in st:
                say(f"Downloaded. Checking {m['name']} is intact (this can take a minute)...")
            elif "writing" in st or "removing" in st:
                say("Finishing off...")
            elif "manifest" in st:
                say(f"Getting ready to download {m['name']}...")
            elif total:
                say("Downloaded. Finishing off...")

        def go():
            try:
                models.pull(m["tag"], prog)
                use = m["tag"]
                if m.get("template_from"):
                    models.pull(m["template_from"], lambda *a: None)   # tiny model, only for its chat template
                    use = "armstrong-" + m["tag"].split("/")[-1].split(":")[0].lower()[:40]
                    models.make_alias(use, m["tag"], m["template_from"])
                store.save({"model": use})
                self.call_from_thread(self._download_done, m)
            except Exception as ex:
                say(models.explain_error(ex, m))

        import threading
        threading.Thread(target=go, daemon=True).start()

    def _download_done(self, m):
        self.query_one("#w-prog", ProgressBar).update(total=100, progress=100)
        self.query_one("#w-mstatus", Static).update(f"COMPLETE: {m['name']} is installed.")
        if STEPS[self.i] == "model":
            self.set_timer(1.2, lambda: self.next() if STEPS[self.i] == "model" else None)

    # -- extras step: reuse the real settings pages, one after another
    def _extras(self):
        from armstrong.ui.settings import SettingsScreen
        todo = [k for k, cid in (("music", "wx-music"), ("home", "wx-home"), ("mail", "wx-mail")) if self.query_one(f"#{cid}", Checkbox).value]
        if "home" in todo:
            store.save({"home_enabled": True})
        if "mail" in todo:
            store.save({"mail_enabled": True})

        def step(_=None):
            if todo:
                self.push_screen(SettingsScreen(todo.pop(0)), step)
            else:
                self.query_one("#wx-status", Static).update("Done. Press NEXT.")

        step()

    @on(ListView.Selected, "#w-theme")
    def _theme(self, e):
        store.save({"theme": list(themes.PRESETS)[self.query_one("#w-theme", ListView).index or 0]})
        self.stylesheet.add_source(themes.css(), read_from=("armstrong", "theme"), is_default_css=False)
        self.stylesheet.reparse()
        self.refresh_css(animate=False)

    def apply_theme(self):  # SettingsScreen calls this on the running app
        self._theme_refresh()

    def _theme_refresh(self):
        self.stylesheet.add_source(themes.css(), read_from=("armstrong", "theme"), is_default_css=False)
        self.stylesheet.reparse()
        self.refresh_css(animate=False)

    def _summary(self):
        s = store.settings()
        from armstrong.services import home, mail, music
        lines = [f"Assistant: {s['bot_name']}", f"Model: {s['model'] or 'not chosen yet (Settings > AI model)'}",
                 f"Music: {music.provider().label}", f"HOME: {'on, ' + str(len(home.devices())) + ' devices' if s['home_enabled'] else 'off'}",
                 f"Mail: {'on' if mail.configured() else 'off'}", f"Theme: {s['theme']}", "",
                 "Type 'help' inside ARMSTRONG for every command. Everything here can be changed in [SETTINGS]."]
        self.query_one("#w-done", Static).update(Text("ALL SET.\n\n", style=f"bold {themes.current()['secondary']}") + Text("\n".join(lines), style=themes.current()["primary"]))


LAUNCH_CODE = 3


def run():
    result = Wizard().run()
    if result == "launch":
        import sys
        if sys.platform == "win32":
            # On Windows a second app started in the same process gets no keyboard input, so we exit and the
            # installer (or ARMSTRONG.cmd) starts ARMSTRONG as a fresh program.
            return LAUNCH_CODE
        from armstrong.ui.app import run as run_app
        run_app()
    return 0
