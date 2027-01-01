"""Where the main screen's widgets go. Pure logic shared by the terminal app (ui/dash.py) and the desktop app (engine).

Positions are stored as {anchor: left|center|right, x, y} in character cells, so a layout survives resizing the window
and looks the same in both apps.
"""
import uuid

from armstrong.core import store

BUILTIN = {  # id: (label, default position)
    "controls": ("Player controls & menu", {"anchor": "right", "x": 1, "y": 0}),
    "transport": ("Music buttons (back, play/pause, skip)", {"anchor": "right", "x": 1, "y": 1}),
    "nowplaying": ("Now playing", {"anchor": "right", "x": 1, "y": 2}),
    "volume": ("Volume", {"anchor": "right", "x": 1, "y": 3}),
    "visualizer": ("Audio visualizer", {"anchor": "right", "x": 1, "y": 4}),
    "greeting": ("Greeting banner", {"anchor": "left", "x": 2, "y": 1}),
    "clock": ("Date, time & weather", {"anchor": "right", "x": 1, "y": 7}),
    "home": ("Home device buttons", {"anchor": "right", "x": 1, "y": 8}),
}
# Small windows (the "Small" window size is about 72 x 18): a smaller greeting and everything packs into the top rows
COMPACT = {
    "controls": {"anchor": "right", "x": 1, "y": 0},
    "transport": {"anchor": "right", "x": 1, "y": 1},
    "greeting": {"anchor": "left", "x": 2, "y": 1},
    "clock": {"anchor": "left", "x": 2, "y": 2},
    "nowplaying": {"anchor": "right", "x": 1, "y": 2},
    "volume": {"anchor": "right", "x": 1, "y": 3},
    "visualizer": {"anchor": "right", "x": 1, "y": 4},
    "home": {"anchor": "left", "x": 2, "y": 3},
}
MAX_ROWS = 16


def is_compact(width, height):
    return height < 26 or width < 64


def custom_widgets():
    return store.read_json("widgets.json", []) or []


def save_custom(ws):
    store.write_json("widgets.json", ws)


def add_custom(w):
    w = dict(w, id="w" + uuid.uuid4().hex[:6])
    ws = custom_widgets()
    ws.append(w)
    save_custom(ws)
    return w


def delete_custom(wid):
    with store._lock:
        save_custom([w for w in custom_widgets() if w["id"] != wid])
        s = store.read_json("settings.json", {}) or {}
        (s.get("layout") or {}).pop(wid, None)
        s["hidden_tiles"] = [x for x in s.get("hidden_tiles", []) if x != wid]
        store.write_json("settings.json", s)


def position(tid, compact=False, banner_rows=4):
    lay = store.get("layout", {}) or {}
    if tid in lay:
        pos = dict(lay[tid])
        # layouts saved before the music buttons had their own row: make room for it on the right
        if "transport" not in lay and pos.get("anchor") == "right" and tid != "controls" and int(pos.get("y", 0)) >= 1:
            pos["y"] = int(pos.get("y", 0)) + 1
        return pos
    if tid in BUILTIN:
        pos = dict(COMPACT[tid] if compact else BUILTIN[tid][1])
        if compact and tid in ("clock", "home"):
            under = 1 + (0 if "greeting" in hidden() else banner_rows)
            pos["y"] = under + (1 if tid == "home" else 0)
        return pos
    return {"anchor": "left", "x": 2, "y": 6 + (sum(1 for w in custom_widgets() if w["id"] < tid) % 6)}


def save_position(tid, pos):
    with store._lock:
        lay = dict(store.get("layout", {}) or {})
        lay[tid] = pos
        store.write_json("settings.json", dict(store.read_json("settings.json", {}) or {}, layout=lay))


def reset_layout():
    with store._lock:
        s = store.read_json("settings.json", {}) or {}
        s.pop("layout", None)
        store.write_json("settings.json", s)


def hidden():
    return set(store.get("hidden_tiles", []) or [])


def set_hidden(tid, hide):
    """Show (hide=False) or hide one widget. Written straight to settings.json: store.save can only add to lists."""
    with store._lock:
        h = hidden()
        h.add(tid) if hide else h.discard(tid)
        cur = store.read_json("settings.json", {}) or {}
        cur["hidden_tiles"] = sorted(h)
        store.write_json("settings.json", cur)
