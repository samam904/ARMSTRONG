"""Small building blocks shared by the main screen, settings and the installer."""
import os
from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.message import Message
from textual.screen import ModalScreen
from textual.widget import Widget
from textual.widgets import Checkbox, Input, RadioButton, Static

from armstrong.core import themes


class Btn(Static):
    """A clickable [LABEL]. Posts Btn.Pressed; or pass `on_press`."""

    class Pressed(Message):
        def __init__(self, btn):
            super().__init__()
            self.btn = btn

    def __init__(self, label, action=None, on_press=None, **kw):
        classes = ("btn " + kw.pop("classes", "")).strip()
        super().__init__(f"[{label}] ", markup=False, classes=classes, **kw)  # trailing space = the gap (keeps auto-width exact)
        self.label_text, self.action_name, self._cb = label, action, on_press

    def set_label(self, label):
        self.label_text = label
        self.update(f"[{label}] ")

    def press(self):
        if self._cb:
            self._cb()
        else:
            self.post_message(self.Pressed(self))

    def on_click(self, event):
        if getattr(self.app, "arranging", False):
            return  # moving widgets, not pressing them
        event.stop()
        self.press()

    def on_key(self, event):
        # only reachable when a screen makes buttons focusable (the setup wizard does)
        if event.key in ("enter", "space"):
            event.stop()
            event.prevent_default()
            self.press()


def _mark(widget):
    """Plain [X] (on, bright) or [-] (off, dim)."""
    from textual.content import Content
    t = themes.current()
    on = bool(widget.value)
    return Content.assemble(("[", t["dim"]), ("X" if on else "-", f"bold {t['secondary']}" if on else t["dim"]), ("] ", t["dim"]))


class XCheckbox(Checkbox):
    """[X] when on, [-] when off: easy to see at a glance what's enabled."""

    @property
    def BUTTON_INNER(self):  # noqa: N802 - Textual reads this name
        return "X" if self.value else "-"

    @property
    def _button(self):
        return _mark(self)


class XRadio(RadioButton):
    @property
    def BUTTON_INNER(self):  # noqa: N802
        return "X" if self.value else "-"

    @property
    def _button(self):
        return _mark(self)


class TextSlider(Static):
    """Text brightness slider with a live readability check. Posts Changed(level) with lightness 0..1."""

    class Changed(Message):
        def __init__(self, slider, level):
            super().__init__()
            self.slider, self.level = slider, level

    W = 40

    def __init__(self, fg, bg, **kw):
        super().__init__("", **kw)
        self.fg, self.bg = themes.norm(fg), themes.norm(bg)

    def set_colors(self, fg, bg):
        self.fg, self.bg = themes.norm(fg), themes.norm(bg)
        self.refresh()

    def render(self):
        t, pos = Text(), round(themes.lightness(self.fg) * (self.W - 1))
        t.append("darker ", style=self.fg)
        for i in range(self.W):
            c = themes.with_lightness(self.fg, i / (self.W - 1))
            t.append("|" if i == pos else "█", style=f"bold {self.bg} on {c}" if i == pos else c)
        ratio = themes.contrast(self.fg, self.bg)
        t.append(" lighter\n", style=self.fg)
        ok = ratio >= 4.5
        t.append(f"[{'X' if ok else '-'}] ", style=self.fg if ok else "bold #ff5050")
        t.append(f"contrast {ratio:.1f}:1  " + ("easy to read" if ratio >= 7 else "readable" if ok else "HARD TO READ: slide it, or press FIX"),
                 style=self.fg if ok else "#ff5050")
        return t

    def on_click(self, e):
        if 7 <= e.x < 7 + self.W and e.y == 0:
            self.post_message(self.Changed(self, (e.x - 7) / (self.W - 1)))


class Swatch(Static):
    """A coloured block with a label; click to change the colour."""

    class Changed(Message):
        def __init__(self, swatch, color):
            super().__init__()
            self.swatch, self.color = swatch, color

    def __init__(self, label, color, **kw):
        super().__init__("", **kw)
        self.label_text, self.color = label, themes.norm(color)
        self._paint()

    def _paint(self):
        t = Text()
        t.append("[", style=themes.current()["dim"])
        t.append("      ", style=f"on {self.color}")
        t.append("]", style=themes.current()["dim"])
        t.append(f" {self.label_text}  {self.color}")
        self.update(t)

    def set_color(self, c):
        self.color = themes.norm(c, self.color)
        self._paint()

    def on_click(self, event):
        event.stop()

        def done(c):
            if c:
                self.set_color(c)
                self.post_message(self.Changed(self, self.color))

        self.app.push_screen(ColorPicker(self.color, f"Choose: {self.label_text}"), done)


class _Wheel(Static):
    """Hue across, saturation down. Two colour rows per character using half blocks."""

    COLS, ROWS = 48, 8

    def __init__(self, picker, **kw):
        super().__init__("", **kw)
        self.picker = picker

    def render(self):
        v, t = self.picker.v, Text()
        for r in range(self.ROWS):
            s_top = 1 - (2 * r) / (self.ROWS * 2 - 1)
            s_bot = 1 - (2 * r + 1) / (self.ROWS * 2 - 1)
            for c in range(self.COLS):
                h = c / self.COLS
                t.append("▀", style=f"{themes.hsv_hex(h, s_top, v)} on {themes.hsv_hex(h, s_bot, v)}")
            t.append("\n")
        return t

    def on_click(self, event):
        c = max(0, min(self.COLS - 1, event.x))
        r = max(0, min(self.ROWS * 2 - 1, event.y * 2))
        self.picker.set_hsv(c / self.COLS, 1 - r / (self.ROWS * 2 - 1), self.picker.v)


class _Slider(Static):
    W = 48

    def __init__(self, picker, **kw):
        super().__init__("", **kw)
        self.picker = picker

    def render(self):
        t, pos = Text(), round(self.picker.v * (self.W - 1))
        for i in range(self.W):
            col = themes.hsv_hex(self.picker.h, self.picker.s, i / (self.W - 1))
            t.append("█" if i != pos else "▌", style=col if i != pos else f"#ffffff on {col}")
        return t

    def on_click(self, event):
        self.picker.set_hsv(self.picker.h, self.picker.s, max(0, min(self.W - 1, event.x)) / (self.W - 1))


class ColorPicker(ModalScreen):
    """Colour wheel + brightness slider + hex box. Dismisses with '#rrggbb' or None."""

    DEFAULT_CSS = """
    ColorPicker { align: center middle; }
    ColorPicker #cp { width: 54; height: auto; padding: 0 1; }
    ColorPicker #cp-preview { height: 2; margin: 1 0 0 0; }
    ColorPicker #cp-row { height: 1; margin: 1 0 0 0; }
    ColorPicker #cp-hex { width: 14; }
    ColorPicker #cp-row Static { width: 5; }
    """

    def __init__(self, color="#33ff66", title="Choose a colour"):
        super().__init__()
        self.h, self.s, self.v = themes.hex_hsv(color)
        self.title_text = title

    def compose(self) -> ComposeResult:
        with Vertical(id="cp", classes="panel"):
            yield Static(self.title_text, classes="title")
            yield Static("Click a colour, then a brightness.", classes="dim")
            yield _Wheel(self, id="cp-wheel")
            yield _Slider(self, id="cp-slider")
            yield Static("", id="cp-preview")
            with Horizontal(id="cp-row"):
                yield Static("HEX ", classes="dim")
                yield Input(self.hex, id="cp-hex", max_length=7)
                yield Btn("USE", on_press=lambda: self.dismiss(self.hex))
                yield Btn("CANCEL", on_press=lambda: self.dismiss(None))

    @property
    def hex(self):
        return themes.hsv_hex(self.h, self.s, self.v)

    def on_mount(self):
        self._refresh()

    def set_hsv(self, h, s, v, from_box=False):
        self.h, self.s, self.v = h, s, v
        self._refresh(from_box)

    def _refresh(self, from_box=False):
        self.query_one(_Wheel).refresh()
        self.query_one(_Slider).refresh()
        t = Text()
        t.append(" " * 50 + "\n", style=f"on {self.hex}")
        t.append(f" {self.hex} ", style=f"bold {self.hex}")
        self.query_one("#cp-preview", Static).update(t)
        if not from_box:
            self.query_one("#cp-hex", Input).value = self.hex

    @on(Input.Changed, "#cp-hex")
    def _typed(self, e):
        if themes.HEX.match(e.value.strip()):
            h, s, v = themes.hex_hsv(e.value)
            self.set_hsv(h, s, v, from_box=True)

    @on(Input.Submitted, "#cp-hex")
    def _enter(self, e):
        self.dismiss(self.hex)

    def on_key(self, e):
        if e.key == "escape":
            self.dismiss(None)


class Viz(Widget):
    """The audio visualizer. Repaints only its own few characters, and only when the picture changes."""

    DEFAULT_CSS = "Viz { width: 24; height: 2; }"

    def __init__(self, **kw):
        super().__init__(**kw)
        self.capture, self.cfg, self._frame, self._last, self._timer = None, {}, Text(""), None, None
        self.paused = False  # set while the window is in the background: no drawing at all

    def render(self):
        return self._frame

    def start(self, cfg):
        self.stop()
        self.cfg = dict(cfg)
        self.display = bool(cfg.get("enabled", True))
        self.styles.width = int(cfg.get("width", 16))
        self.styles.height = max(1, min(6, int(cfg.get("rows", 2))))
        if not self.display:
            return
        from armstrong.services.audio import Capture
        fps = max(5, min(60, int(cfg.get("fps", 15))))
        if (os.cpu_count() or 4) <= 4:
            fps = min(fps, 10)              # small processors: fewer frames, same look
        self.capture = Capture(bands=max(8, int(cfg.get("width", 16))), source=cfg.get("source", "all"), fps=fps)
        self._timer = self.set_interval(1 / fps, self._tick)

    def stop(self):
        if self.capture:
            self.capture.stop()
            self.capture = None
        if self._timer:
            self._timer.stop()
            self._timer = None

    def on_unmount(self):
        self.stop()

    def _tick(self):
        if not self.capture or self.paused:
            return
        from armstrong.services.audio import render
        lv = list(self.capture.levels)
        w = int(self.cfg.get("width", 16))
        q = tuple(round(v * 16) for v in lv)  # nothing visible changed -> no repaint
        if q == self._last:
            return
        self._last = q
        t = themes.current()
        col = self.cfg.get("color") or t["primary"]
        peak = self.cfg.get("peak_color") or t["secondary"]
        nrows = max(1, min(6, int(self.cfg.get("rows", 2))))
        rows = render(lv, w, nrows, self.cfg.get("style", "bars"))
        out = Text(no_wrap=True)
        quiet = not any(v > 0.02 for v in lv)
        for r, row in enumerate(rows):
            style = t["dim"] if quiet else (peak if (r == 0 and nrows > 1) or (nrows == 1 and max(lv) > 0.85) else col)
            out.append(row + ("\n" if r < nrows - 1 else ""), style=style)
        self._frame = out
        self.refresh()


class KeyCapture(Static, can_focus=True):
    """Click (or tab to) it, then press the key you want: F1-F24, a letter or a number. Nothing is typed."""

    class Captured(Message):
        def __init__(self, widget, key):
            super().__init__()
            self.widget, self.key = widget, key

        @property
        def control(self):
            return self.widget

    DEFAULT_CSS = "KeyCapture { width: auto; min-width: 22; height: 1; padding: 0 1; } KeyCapture:focus { text-style: bold reverse; }"

    def __init__(self, key="", **kw):
        super().__init__("", markup=False, **kw)
        self.key = key

    def on_mount(self):
        self._show()

    def _show(self):
        if self.has_focus:
            self.update("press a key now...")
        else:
            self.update(f"[ {self._label(self.key)} ]" if self.key else "[ click, then press a key ]")

    @staticmethod
    def _label(k):
        return k if k.startswith("F") else f"Ctrl + Alt + {k}"

    def on_focus(self):
        self._show()

    def on_blur(self):
        self._show()

    def on_click(self):
        self.focus()

    def on_key(self, event):
        k = event.key
        if k in ("tab", "shift+tab", "escape"):
            return                                    # still lets you move on / close
        name = None
        if k[:1] == "f" and k[1:].isdigit() and 1 <= int(k[1:]) <= 24:
            name = k.upper()
        elif len(k) == 1 and k.isalnum():
            name = k.upper()
        event.stop(); event.prevent_default()
        if name:
            self.key = name
            self.post_message(self.Captured(self, name))
            self.screen.focus_next()                  # done: move off so the next key isn't caught
