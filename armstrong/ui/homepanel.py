"""The HOME panel: every device by room, driven from the keyboard."""
import threading

from rich.style import Style
from rich.text import Text
from textual import on
from textual.binding import Binding
from textual.containers import Horizontal
from textual.screen import Screen
from textual.widgets import OptionList, Static
from textual.widgets.option_list import Option

from armstrong.core import themes
from armstrong.services import home
from armstrong.ui.widgets import Btn

TYPE_LABEL = {"light": "light", "plug": "plug", "blind": "blind", "fan": "fan", "speaker": "speaker", "switch": "switch"}


def warmth(k):
    if not k:
        return ""
    return "warm" if k <= 3000 else ("cool" if k >= 5000 else "neutral")


def row_text(dev, st, t):
    t = dict(t, dim=themes.muted(t))
    txt = Text(no_wrap=True, overflow="ellipsis")
    if dev["type"] == "scene":
        txt.append("  >  ", t["secondary"])
        txt.append(dev["name"], t["primary"])
        txt.append("   enter = start", t["dim"])
        return txt
    on, reach = st.get("on"), st.get("reachable", True)
    mark = "X" if on else ("-" if on is False else "?")
    txt.append(" [", t["dim"])
    txt.append(mark, Style(color=t["secondary"], bold=True) if on else t["dim"])
    txt.append("] ", t["dim"])
    txt.append(f"{dev['name'][:24]:<25}", t["primary"] if reach else t["dim"])
    txt.append(f"{('open/closed' if dev['type'] == 'blind' else TYPE_LABEL.get(dev['type'], '')):<12}", t["dim"])
    if "dim" in dev.get("caps", []):
        lvl = st.get("level") or 0
        n = round(lvl / 10)
        txt.append("█" * n, t["primary"] if on else t["dim"])
        txt.append("░" * (10 - n), t["dim"])
        txt.append(f" {lvl:>3}%  ", t["primary"] if on else t["dim"])
    if "temp" in dev.get("caps", []):
        txt.append(f"{warmth(st.get('temp')):<8}", t["primary"] if on else t["dim"])
    if not reach:
        txt.append("  offline", t["alert"])
    return txt


class HomeScreen(Screen):
    DEFAULT_CSS = """
    #hp-bar { height: 2; margin: 0 0 1 0; }
    #hp-title { width: auto; padding: 0 2 0 1; }
    #hp-status { width: 1fr; }
    #hp-list { height: 1fr; padding: 0 1; }
    #hp-keys { height: auto; padding: 0 1; }
    """
    BINDINGS = [Binding("escape", "back", show=False), Binding("backspace", "back", show=False),
                Binding("left", "level(-10)", show=False), Binding("right", "level(10)", show=False),
                Binding("w", "temp(-600)", show=False), Binding("c", "temp(600)", show=False),
                Binding("space", "toggle", show=False), Binding("a", "all_off", show=False), Binding("r", "refresh", show=False)] + \
               [Binding(str(i), f"set_level({i * 10 or 100})", show=False) for i in range(10)]

    def __init__(self):
        super().__init__()
        self.devs, self.st, self._pending, self._debounce = [], {}, {}, {}

    def compose(self):
        with Horizontal(id="hp-bar"):
            yield Btn("< BACK", on_press=self.action_back)
            yield Static("HOME", id="hp-title", classes="title")
            yield Static("", id="hp-status", classes="dim", markup=False)
            yield Btn("REFRESH", on_press=self.action_refresh)
            yield Btn("ALL OFF", on_press=self.action_all_off)
        yield OptionList(id="hp-list")
        yield Static("enter on/off   left/right dim   1-9,0 = 10-100%   W warmer   C cooler   A all off   R refresh   esc back",
                     id="hp-keys", classes="dim", markup=False)

    def on_mount(self):
        self.devs = home.devices()
        self._build()
        self.query_one("#hp-list").focus()
        self.action_refresh()
        self.set_interval(15, self.action_refresh)

    # ---------------------------------------------------------------- list
    def _ordered(self):
        devs = [d for d in self.devs if d["type"] != "scene"]
        rooms = []
        for d in devs:
            r = d.get("room") or "OTHER"
            if r not in rooms:
                rooms.append(r)
        rooms.sort(key=lambda r: (r == "OTHER", r.lower()))
        out = [(r, [d for d in devs if (d.get("room") or "OTHER") == r]) for r in rooms]
        scenes = [d for d in self.devs if d["type"] == "scene"]
        if scenes:
            out.append(("SCENES", scenes))
        return out

    def _build(self):
        t = themes.current()
        ol = self.query_one("#hp-list", OptionList)
        keep = ol.highlighted_option.id if ol.highlighted_option is not None else None
        ol.clear_options()
        opts = []
        groups = self._ordered()
        for room, devs in groups:
            opts.append(Option(Text(room.upper(), style=Style(color=t["secondary"], bold=True)), disabled=True))
            opts += [Option(row_text(d, self.st.get(d["id"], {}), t), id=d["id"]) for d in devs]
        if not opts:
            opts = [Option(Text("No devices yet. Connect your hub in Settings > Home devices.", style=t["dim"]), disabled=True)]
        ol.add_options(opts)
        ids = [o.id for o in opts]
        target = keep if keep and keep in ids else next((i for i in ids if i), None)
        if target:
            ol.highlighted = ids.index(target)

    def _repaint(self, dev_id):
        dev = self._dev(dev_id)
        if dev:
            ol = self.query_one("#hp-list", OptionList)
            try:
                ol.replace_option_prompt(dev_id, row_text(dev, self.st.get(dev_id, {}), themes.current()))
            except Exception:
                self._build()

    def _dev(self, dev_id):
        return next((d for d in self.devs if d["id"] == dev_id), None)

    def _selected(self):
        o = self.query_one("#hp-list", OptionList).highlighted_option
        return self._dev(o.id) if o is not None and o.id else None

    def _status(self, text):
        self.query_one("#hp-status", Static).update(text)

    # ---------------------------------------------------------------- talking to devices (always off the UI thread)
    def _bg(self, fn, done_msg=None):
        def run():
            try:
                fn()
                if done_msg:
                    self.app.call_from_thread(self._status, done_msg)
            except Exception as e:
                self.app.call_from_thread(self._status, f"Couldn't do that: {e}")
        threading.Thread(target=run, daemon=True).start()

    def action_refresh(self):
        def go():
            st = home.states()
            self.app.call_from_thread(self._got_states, st)
        self._status("checking devices...")
        threading.Thread(target=go, daemon=True).start()

    def _got_states(self, st):
        self.st.update(st)
        self._build()
        n_on = sum(1 for d in self.devs if d["type"] != "scene" and self.st.get(d["id"], {}).get("on"))
        self._status(f"{n_on} on, {sum(1 for d in self.devs if d['type'] != 'scene')} devices")

    @on(OptionList.OptionSelected, "#hp-list")
    def _enter(self, e):
        self.action_toggle()

    def action_toggle(self):
        d = self._selected()
        if not d:
            return
        if d["type"] == "scene":
            return self._bg(lambda: home.set_device(d, on=True), f"Scene '{d['name']}' started.")
        st = self.st.setdefault(d["id"], {})
        new = not st.get("on")
        st["on"] = new
        self._repaint(d["id"])
        self._bg(lambda: home.set_device(d, on=new), f"{d['name']} {'on' if new else 'off'}.")

    def _send_later(self, d):
        """Coalesce fast key presses: send the latest level/warmth 0.35 s after the last press."""
        if d["id"] in self._debounce:
            self._debounce[d["id"]].stop()

        def fire():
            self._debounce.pop(d["id"], None)
            p = self._pending.pop(d["id"], {})
            self._bg(lambda: home.set_device(d, on=True, level=p.get("level"), temp=p.get("temp")))
        self._debounce[d["id"]] = self.set_timer(0.35, fire)

    def action_level(self, delta):
        self._apply_level(lambda cur: cur + delta)

    def action_set_level(self, value):
        self._apply_level(lambda cur: value)

    def _apply_level(self, fn):
        d = self._selected()
        if not d or "dim" not in d.get("caps", []):
            return self._status("That device can't be dimmed.") if d and d["type"] != "scene" else None
        st = self.st.setdefault(d["id"], {})
        lvl = max(1, min(100, fn(st.get("level") or (0 if not st.get("on") else 100))))
        st.update(level=lvl, on=True)
        self._pending.setdefault(d["id"], {})["level"] = lvl
        self._repaint(d["id"])
        self._send_later(d)

    def action_temp(self, delta):
        d = self._selected()
        if not d or "temp" not in d.get("caps", []):
            return self._status("That light has one colour of white.") if d and d["type"] == "light" else None
        st = self.st.setdefault(d["id"], {})
        k = max(2200, min(6500, (st.get("temp") or home.NEUTRAL) + delta))
        st.update(temp=k, on=True)
        self._pending.setdefault(d["id"], {})["temp"] = k
        self._repaint(d["id"])
        self._send_later(d)

    def action_all_off(self):
        for d in self.devs:
            if d["type"] != "scene":
                self.st.setdefault(d["id"], {})["on"] = False
        self._build()
        self._bg(lambda: home.control("all", "off"), "Everything off.")

    def action_back(self):
        self.app.pop_screen()
        try:
            self.app._home_buttons()
        except Exception:
            pass
