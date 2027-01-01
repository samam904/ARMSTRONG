"""The open-anywhere hotkey (Windows). A tiny program with no window that waits for your key.

Pressing the key brings ARMSTRONG to the front if it's open, or starts it if it isn't. It starts when you sign in
(a shortcut in your Startup folder) and stops when you remove the hotkey in Settings. It uses about 10-15 MB of RAM
and no CPU while it waits: Windows wakes it only when the key is pressed.

Run with:  pythonw -m armstrong.hotkey_helper
"""
import json
import os
import re
import sys
import time

MOD_ALT, MOD_CONTROL, MOD_NOREPEAT = 0x0001, 0x0002, 0x4000
WM_HOTKEY, VK_F1 = 0x0312, 0x70
HOTKEY_ID = 0xA57


def parse(key):
    """'F9' -> (0x4000, 0x78); 'A' -> Ctrl+Alt+A; '' -> None. F12 is refused: Windows keeps it for debuggers."""
    k = (key or "").strip().upper().replace(" ", "")
    if k.startswith("CTRL+ALT+"):
        k = k[9:]
    if not k:
        return None
    m = re.fullmatch(r"F([1-9]|1[0-9]|2[0-4])", k)
    if m:
        n = int(m.group(1))
        if n == 12:
            raise ValueError("F12 can't be used: Windows keeps it for its debugging tools. Try F8, F9 or a letter.")
        return MOD_NOREPEAT, VK_F1 + n - 1
    if len(k) == 1 and k.isalnum():
        return MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, ord(k)
    raise ValueError("Use a letter, a number, or a function key like F9.")


def label(key):
    k = (key or "").strip().upper()
    return k if re.fullmatch(r"F\d+", k) else f"Ctrl+Alt+{k}"


def data_dir():
    from armstrong.core import store          # the same private folder as the rest of ARMSTRONG
    return str(store.home())


def settings_path():
    return os.path.join(data_dir(), "settings.json")


def status_path():
    return os.path.join(data_dir(), "hotkey-status.txt")


def read_key():
    try:
        with open(settings_path(), encoding="utf-8") as f:
            return (json.load(f) or {}).get("hotkey", "") or ""
    except Exception:
        return ""


def write_status(text):
    try:
        os.makedirs(data_dir(), exist_ok=True)
        with open(status_path(), "w", encoding="utf-8") as f:
            f.write(text)
    except Exception:
        pass


# ---------------------------------------------------------------- Windows parts
def _find_window(user32):
    """ARMSTRONG's window: a terminal window titled ARMSTRONG (not, say, an Explorer folder of the same name)."""
    import ctypes
    from ctypes import wintypes
    found = []
    proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        title = ctypes.create_unicode_buffer(256)
        cls = ctypes.create_unicode_buffer(128)
        user32.GetWindowTextW(hwnd, title, 256)
        user32.GetClassNameW(hwnd, cls, 128)
        if title.value.strip().upper().startswith("ARMSTRONG") and cls.value in ("CASCADIA_HOSTING_WINDOW_CLASS", "ConsoleWindowClass"):
            found.append(hwnd)
            return False
        return True
    user32.EnumWindows(proto(cb), 0)
    return found[0] if found else None


def _desktop_exe():
    """The desktop app, if it's installed and chosen in Settings > Start & window ('The hotkey opens')."""
    try:
        with open(settings_path(), encoding="utf-8") as f:
            choice = (json.load(f) or {}).get("open_with", "")
    except Exception:
        choice = ""
    exe = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "desktop", "ARMSTRONG Desktop.exe")
    return exe if choice != "terminal" and os.path.exists(exe) else None


def _start_armstrong():
    """Open ARMSTRONG the same way its Start menu shortcut does."""
    desk = _desktop_exe()
    if desk:
        try:
            os.startfile(desk)  # type: ignore[attr-defined]
            return
        except OSError:
            pass
    start = os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs\ARMSTRONG.lnk")
    target = start if os.path.exists(start) else os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ARMSTRONG.cmd")
    try:
        os.startfile(target)  # type: ignore[attr-defined]
    except OSError:
        pass


def _on_hotkey(user32):
    if _desktop_exe():
        # the desktop app allows only one copy: starting it again brings the open one to the front (or tucks it away)
        return _start_armstrong()
    hwnd = _find_window(user32)
    if hwnd:
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)          # SW_RESTORE
        user32.SetForegroundWindow(hwnd)        # allowed: the key press was ours
    else:
        _start_armstrong()


def main():
    if sys.platform != "win32":
        print("The hotkey helper is for Windows.")
        return 1
    import ctypes
    from ctypes import wintypes
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    H = wintypes.HWND                           # window handles are pointer-sized: say so, so none get cut short
    for fn, args in (("IsWindowVisible", [H]), ("IsIconic", [H]), ("ShowWindow", [H, ctypes.c_int]), ("SetForegroundWindow", [H]),
                     ("GetWindowTextW", [H, wintypes.LPWSTR, ctypes.c_int]), ("GetClassNameW", [H, wintypes.LPWSTR, ctypes.c_int])):
        getattr(user32, fn).argtypes = args
    # only one helper at a time
    kernel32.CreateMutexW(None, False, "Local\\ARMSTRONG-hotkey")
    if kernel32.GetLastError() == 183:          # ERROR_ALREADY_EXISTS
        return 0
    current, mtime = None, -1
    msg = wintypes.MSG()
    while True:
        # re-read the key when settings change (you picked a new one, or removed it)
        try:
            m = os.path.getmtime(settings_path())
        except OSError:
            m = 0
        if m != mtime:
            mtime = m
            key = read_key()
            if key != current:
                if current is not None:
                    user32.UnregisterHotKey(None, HOTKEY_ID)
                current = key
                if not key:
                    write_status("off")
                    return 0
                try:
                    mods, vk = parse(key)
                except ValueError as e:
                    write_status("bad: " + str(e))
                    return 0
                if user32.RegisterHotKey(None, HOTKEY_ID, mods, vk):
                    write_status("ok: " + key)
                else:
                    write_status("taken: " + key)
        # wait up to 2 seconds for the key (MsgWaitForMultipleObjects uses no CPU while waiting)
        user32.MsgWaitForMultipleObjects(0, None, False, 2000, 0x04FF)
        while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
            if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
                _on_hotkey(user32)


if __name__ == "__main__":
    sys.exit(main() or 0)
