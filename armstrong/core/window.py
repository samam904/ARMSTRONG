"""Put the ARMSTRONG window in a corner of the screen at a comfortable size for that screen.

Windows: works with Windows Terminal and the classic console (Win32 calls, no extra packages).
Linux: X11 only, with `xdotool` installed. Wayland doesn't let apps move their own windows.
"""
import os
import shutil
import subprocess
import sys

CORNERS = ("normal", "top-left", "top-right", "bottom-left", "bottom-right")
# fraction of the usable screen (width, height) for each size
SIZES = {"small": (0.34, 0.32), "medium": (0.40, 0.38), "large": (0.50, 0.48)}
MIN_W, MIN_H, MARGIN = 680, 360, 10   # logical pixels: about 70 x 18 characters, still readable
ASPECT = 1.9                          # a wide rectangle, like the old oterm window


def plan(work, scale, corner, size="medium"):
    """work = (left, top, right, bottom) of the usable screen area in real pixels, scale = 1.0 at 100%.
    Returns (x, y, w, h) or None for 'normal'."""
    if corner not in CORNERS or corner == "normal":
        return None
    l, t, r, b = work
    ww, wh = r - l, b - t
    fw, fh = SIZES.get(size, SIZES["medium"])
    h = max(int(wh * fh), int(MIN_H * scale))
    w = max(int(ww * fw), int(MIN_W * scale), int(h * ASPECT))   # always clearly wider than tall
    w = min(w, int(h * 2.3))            # ultrawide screens: don't make a letterbox
    m = int(MARGIN * scale)
    w, h = min(w, ww - 2 * m), min(h, wh - 2 * m)
    x = l + m if corner.endswith("left") else r - w - m
    y = t + m if corner.startswith("top") else b - h - m
    return x, y, w, h


# ---------------------------------------------------------------- Windows
def _win_place(corner, size):
    import ctypes
    from ctypes import wintypes
    u32, k32 = ctypes.windll.user32, ctypes.windll.kernel32
    try:
        u32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))   # per-monitor v2: work in real pixels
    except Exception:
        pass

    def cls(h):
        buf = ctypes.create_unicode_buffer(256)
        u32.GetClassNameW(h, buf, 256)
        return buf.value

    con = k32.GetConsoleWindow()
    cands = [u32.GetAncestor(con, 3) if con else 0, con, u32.GetForegroundWindow()]   # 3 = GA_ROOTOWNER (Windows Terminal)
    good = ("CASCADIA_HOSTING_WINDOW_CLASS", "ConsoleWindowClass")
    hwnd = next((h for h in cands if h and u32.IsWindowVisible(h) and cls(h) in good), 0) or next((h for h in cands if h and u32.IsWindowVisible(h)), 0)
    if not hwnd:
        return "Couldn't find this window."

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]

    pt = wintypes.POINT()
    u32.GetCursorPos(ctypes.byref(pt))
    u32.MonitorFromPoint.restype = wintypes.HMONITOR
    mon = u32.MonitorFromPoint(pt, 2)            # the screen the mouse is on (where the shortcut was clicked)
    mi = MONITORINFO(); mi.cbSize = ctypes.sizeof(MONITORINFO)
    u32.GetMonitorInfoW(mon, ctypes.byref(mi))
    try:
        dpi_x, dpi_y = ctypes.c_uint(), ctypes.c_uint()
        ctypes.windll.shcore.GetDpiForMonitor(mon, 0, ctypes.byref(dpi_x), ctypes.byref(dpi_y))
        scale = dpi_x.value / 96 or 1.0
    except Exception:
        scale = 1.0
    w = mi.rcWork
    p = plan((w.left, w.top, w.right, w.bottom), scale, corner, size)
    if not p:
        return None
    u32.ShowWindow(hwnd, 9)                      # SW_RESTORE: un-maximise first
    u32.SetWindowPos(hwnd, 0, p[0], p[1], p[2], p[3], 0x0004 | 0x0010)   # NOZORDER | NOACTIVATE
    return f"Moved to the {corner.replace('-', ' ')} ({p[2]} x {p[3]})."


# ---------------------------------------------------------------- Linux (X11)
def _x11_place(corner, size):
    if os.environ.get("WAYLAND_DISPLAY") or not os.environ.get("DISPLAY"):
        return "Your desktop (Wayland) doesn't let apps move their windows. Set the size in your terminal's settings instead."
    xd = shutil.which("xdotool")
    if not xd:
        return "Install 'xdotool' to let ARMSTRONG place its window."
    win = os.environ.get("WINDOWID") or subprocess.run([xd, "getactivewindow"], capture_output=True, text=True).stdout.strip()
    geo = subprocess.run([xd, "getdisplaygeometry"], capture_output=True, text=True).stdout.split()
    if not win or len(geo) != 2:
        return "Couldn't find this window."
    p = plan((0, 30, int(geo[0]), int(geo[1]) - 40), 1.0, corner, size)
    if not p:
        return None
    subprocess.run([xd, "windowsize", win, str(p[2]), str(p[3]), "windowmove", win, str(p[0]), str(p[1])], capture_output=True)
    return f"Moved to the {corner.replace('-', ' ')}."


def place(corner, size="medium"):
    """Move/resize this terminal window. Returns a message, or None if there was nothing to do."""
    if corner == "normal":
        return None
    try:
        return _win_place(corner, size) if sys.platform == "win32" else _x11_place(corner, size)
    except Exception as e:
        return f"Couldn't move the window: {e}"


def on_start(settings):
    """Called before the interface starts. Only moves windows ARMSTRONG opened itself (its own shortcut),
    never a terminal the user ran it inside with other tabs."""
    w = settings.get("window") or {}
    if os.environ.get("ARMSTRONG_LAUNCHED") == "1" and w.get("pos", "normal") != "normal":
        place(w["pos"], w.get("size", "medium"))
