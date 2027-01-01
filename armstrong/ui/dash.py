"""The top area: movable widgets (tiles). Drag them in ARRANGE mode; positions are saved per user.

Positions are stored as {anchor: left|center|right, x, y} so a layout survives resizing the window.
"""
import datetime
import shutil
import subprocess
import threading
import time

from rich.text import Text
from textual.containers import Container, Horizontal
from textual.widgets import Static

from armstrong.core import art, store, themes
from armstrong.core import platform as P

from armstrong.core.layout import (BUILTIN, COMPACT, MAX_ROWS, add_custom, custom_widgets, delete_custom,  # noqa: F401
                                   hidden, is_compact, reset_layout, save_custom, save_position, set_hidden)
from armstrong.core import layout as _layout

compact = False          # set by the main screen when the window is small
banner_rows = 4          # how tall the greeting banner is right now (the clock sits under it in small windows)

from armstrong.services import widgets as WG

KINDS = {k: v[0] for k, v in WG.KINDS.items()}         # kind: label
FRAMES = WG.FRAMES


def position(tid):
    return _layout.position(tid, compact, banner_rows)


# ------------------------------------------------------------------ custom widget content
def custom_text(w):
    """Plain text of a widget (older callers and tests)."""
    return "\n".join(l.plain for l in WG.body(w))


def refresh_slow(w):
    WG.refresh_slow(w)


class Tile(Container):
    """One movable widget."""

    DEFAULT_CSS = "Tile { position: absolute; width: auto; height: auto; layer: tiles; } Tile > * { width: auto; }"

    def __init__(self, tid, *children, **kw):
        super().__init__(*children, id="tile-" + tid, **kw)
        self.tid, self.ox, self.oy, self._drag = tid, 0, 0, None

    # dragging
    def on_mouse_down(self, e):
        if not self.app.arranging:
            return
        e.stop()
        self.app.select_tile(self)
        self._drag = (e.screen_x, e.screen_y, self.ox, self.oy)
        self.capture_mouse()

    def on_mouse_move(self, e):
        if not self._drag:
            return
        sx, sy, ox, oy = self._drag
        self.move_to(ox + e.screen_x - sx, oy + e.screen_y - sy)

    def on_mouse_up(self, e):
        if self._drag:
            self._drag = None
            self.release_mouse()
            self.save()

    def on_click(self, e):
        if self.app.arranging:
            e.stop()

    def move_to(self, x, y):
        dash = self.parent
        W = dash.size.width or 120
        w, h = self.outer_size.width or 10, self.outer_size.height or 1
        self.ox = max(0, min(W - w, int(x)))
        self.oy = max(0, min(MAX_ROWS - h, int(y)))
        self.styles.offset = (self.ox, self.oy)

    def save(self):
        W = self.parent.size.width or 120
        w = self.outer_size.width or 10
        cx = self.ox + w / 2
        if cx < W / 3:
            pos = {"anchor": "left", "x": self.ox, "y": self.oy}
        elif cx > 2 * W / 3:
            pos = {"anchor": "right", "x": max(0, W - w - self.ox), "y": self.oy}
        else:
            pos = {"anchor": "center", "x": self.ox + w // 2 - W // 2, "y": self.oy}
        save_position(self.tid, pos)

    def place(self):
        """Apply the saved position for the current window width."""
        pos = position(self.tid)
        W = self.parent.size.width or 120
        w = self.outer_size.width or 10
        a, x = pos.get("anchor", "left"), int(pos.get("x", 0))
        ox = x if a == "left" else (W - w - x if a == "right" else W // 2 - w // 2 + x)
        self.ox = max(0, min(max(0, W - w), ox))
        self.oy = max(0, int(pos.get("y", 0)))
        self.styles.offset = (self.ox, self.oy)


class CustomTile(Tile):
    def __init__(self, w):
        self.w = w
        self.tick = 0
        super().__init__(w["id"], Static("", classes="ctext"))

    def on_mount(self):
        k = self.w.get("kind")
        if k in ("command", "web", "ai"):
            threading.Thread(target=self._slow, daemon=True).start()
            self.set_interval(WG.slow_every(self.w), lambda: threading.Thread(target=self._slow, daemon=True).start())
            self.set_interval(2, self.paint)
        else:
            every = WG.refresh_every(self.w)
            if every:
                self.set_interval(every, self._step)
        self.paint()

    def _step(self):
        self.tick += 1
        self.paint()

    def _slow(self):
        WG.refresh_slow(self.w)

    def paint(self):
        try:
            room = (self.parent.size.width or self.app.size.width) - 2 if self.parent is not None else None
        except Exception:
            room = None
        txt = WG.render(self.w, tick=self.tick, max_width=room)
        txt.no_wrap = True
        st = self.query_one(".ctext", Static)
        if getattr(self, "_shown", None) != txt.markup:
            self._shown = txt.markup
            st.update(txt)
            if self.parent is not None:
                self.call_after_refresh(self.place)


class Dash(Container):
    DEFAULT_CSS = "Dash { height: 8; width: 100%; layers: base tiles; }"

    def on_resize(self, e):
        self.relayout()

    def relayout(self):
        arranging = getattr(self.app, "arranging", False)
        # the widgets get at most about half the window, so the chat always has room (small windows especially)
        cap = MAX_ROWS if arranging else min(MAX_ROWS, max(5, int((self.app.size.height or 40) * 0.45)))
        tiles = [t for t in self.query(Tile) if t.display]
        for t in tiles:
            if not arranging or t._drag is None:
                t.place()
        fit_home = getattr(self.app, "_fit_home", None)
        if fit_home:
            fit_home()
        lay = dict(store.get("layout", {}) or {})
        for t in tiles:
            if isinstance(t, CustomTile) and t.tid not in lay and t.outer_size.width:
                lay[t.tid] = self._find_spot(t, tiles, lay)
        if not arranging:
            self._unclash(tiles, cap)
        bottom = 1
        for t in tiles:
            h = t.outer_size.height or 1
            if isinstance(t, CustomTile):
                fits = arranging or (t.oy + h <= cap and not getattr(t, "clash", False))
                t.styles.visibility = "visible" if fits else "hidden"     # too tall for this window: back when it's bigger
                if not fits:
                    warned = self.__dict__.setdefault("_warned", set())
                    if t.tid not in warned:
                        warned.add(t.tid)
                        name = t.w.get("title") or WG.label(t.w.get("kind"))
                        self.app.notify(f"Your '{name}' widget doesn't fit in this window, so it's hidden for now. Make the window "
                                        "bigger, hide the greeting banner, or move things with 'arrange'.", timeout=12)
                    continue
                self.__dict__.setdefault("_warned", set()).discard(t.tid)     # fits again: warn again if that changes
            bottom = max(bottom, t.oy + h)
        self.styles.height = MAX_ROWS if arranging else min(cap, bottom)
        fit = getattr(self.app, "_fit_np", None)
        if fit:
            fit()

    def _unclash(self, tiles, cap):
        """A widget that lands on something (the home buttons grew, the window got smaller) moves to the nearest free
        spot for now; its saved place is kept, so it goes back there when there's room. With nowhere free, it hides."""
        W = self.size.width or 100
        box = lambda o: [o.ox, o.oy, o.outer_size.width or 0, o.outer_size.height or 1]
        hit = lambda a, b: not (a[0] + a[2] + 1 <= b[0] or b[0] + b[2] + 1 <= a[0] or a[1] + a[3] <= b[1] or b[1] + b[3] <= a[1])
        taken = [box(o) for o in tiles if not isinstance(o, CustomTile) and o.outer_size.width]
        for t in tiles:
            if not isinstance(t, CustomTile):
                continue
            t.clash = False
            if not t.outer_size.width:
                continue
            me = box(t)
            w, h = me[2], me[3]
            if any(hit(me, r) for r in taken):
                best, bd = None, None
                for y in range(0, cap - h + 1):
                    for x in range(0, W - w + 1):
                        c = [x, y, w, h]
                        if any(hit(c, r) for r in taken):
                            continue
                        d = abs(x - me[0]) + 2 * abs(y - me[1])
                        if bd is None or d < bd:
                            best, bd = c, d
                if best is None:
                    t.clash = True
                    continue
                t.ox, t.oy = best[0], best[1]
                t.styles.offset = (t.ox, t.oy)
                me = best
            taken.append(me)

    def _find_spot(self, tile, tiles, lay):
        """A new widget goes in the first free space (top to bottom, left to right) instead of on top of another one."""
        W = self.size.width or 100
        w, h = tile.outer_size.width, tile.outer_size.height or 1
        rects = [(o.ox, o.oy, o.outer_size.width, o.outer_size.height or 1) for o in tiles
                 if o is not tile and o.outer_size.width and (not isinstance(o, CustomTile) or o.tid in lay)]
        spot = None
        # the right-hand column belongs to the music, volume, visualizer and clock widgets (they come and go), so stay out of it
        right_edge = W - min(46, W // 2)
        for y in range(0, max(1, MAX_ROWS - h + 1)):
            for x in range(2, max(3, right_edge - w), 2):
                if all(x + w + 1 <= rx or rx + rw + 1 <= x or y + h <= ry or ry + rh <= y for rx, ry, rw, rh in rects):
                    spot = {"anchor": "left", "x": x, "y": y}
                    break
            if spot:
                break
        if not spot:            # no gap big enough: put it underneath everything else
            spot = {"anchor": "left", "x": 2, "y": max([ry + rh for _, ry, _, rh in rects] + [0])}
        save_position(tile.tid, spot)
        tile.place()
        return spot
