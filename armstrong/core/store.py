"""The app's private data: settings, secrets, themes. Nothing here ever leaves this computer.

Secrets (tokens, passwords) are encrypted with Windows DPAPI (tied to your Windows account) on Windows,
and kept in a file only you can read on Linux/macOS.
"""
import base64
import ctypes
import json
import os
import sys
import threading
from pathlib import Path

WIN = sys.platform == "win32"
_lock = threading.RLock()


def home() -> Path:
    if os.environ.get("ARMSTRONG_HOME"):
        return Path(os.environ["ARMSTRONG_HOME"])
    if WIN:
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "ARMSTRONG"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "armstrong"


def path(name) -> Path:
    p = home() / name
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def write_private(p, text):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    # a name of its own per thread, so two saves at the same moment can't trip over each other's file
    tmp = p.with_name(f"{p.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    try:
        os.chmod(tmp, 0o600)
    except Exception:
        pass
    os.replace(tmp, p)


def read_json(name, default=None):
    try:
        return json.loads(path(name).read_text(encoding="utf-8"))
    except Exception:
        return default


def write_json(name, data):
    write_private(path(name), json.dumps(data, indent=2, ensure_ascii=False) + "\n")


# ---------------------------------------------------------------- settings
DEFAULTS = {
    "bot_name": "ARMSTRONG",
    "user_name": "",
    "open_with": "",                  # what the open-anywhere hotkey starts: "" / "desktop" = the desktop app if installed, "terminal"
    "desktop": {"font_size": 15, "close_to_tray": False, "on_top": False},
    "events": {"enabled": True, "uk": True, "birthday": "", "custom": "", "said": ""},
    "model": "",
    "theme": "Phosphor",
    "align_ai": "right",
    "align_user": "left",
    "music_provider": "none",
    "cider_token": "",
    "cider_port": 10767,
    "spotify_client_id": "",
    "spotify_port": 8888,
    "home_enabled": False,
    "mail_enabled": False,
    "visualizer": {"enabled": True, "style": "bars", "width": 24, "rows": 2, "fps": 15, "color": "", "peak_color": "", "source": "all"},
    "splash": {"enabled": True, "art_file": "", "frame": "none", "color": "", "use_theme": True, "show_loader": True},
    "updates": {"channel_url": "", "check_on_start": True},
    "imagegen": {"url": "http://127.0.0.1:7860", "width": 768, "height": 768, "steps": 25},
    "window": {"pos": "normal", "size": "medium"},
    "web": {"pictures": "ascii", "overview": True},
    "mail_accounts": [],
    "first_run_done": False,
}


def _merge(base, over):
    out = dict(base)
    for k, v in (over or {}).items():
        out[k] = _merge(base[k], v) if isinstance(v, dict) and isinstance(base.get(k), dict) else v
    return out


def settings() -> dict:
    with _lock:
        return _merge(DEFAULTS, read_json("settings.json", {}))


def save(update: dict):
    with _lock:
        cur = read_json("settings.json", {}) or {}
        write_json("settings.json", _merge(cur, update))


def get(key, default=None):
    v = settings()
    for part in key.split("."):
        if not isinstance(v, dict) or part not in v:
            return default
        v = v[part]
    return v


# ---------------------------------------------------------------- secrets (DPAPI on Windows)
class _Blob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _dpapi(data: bytes, protect: bool) -> bytes:
    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32  # type: ignore[attr-defined]
    buf = ctypes.create_string_buffer(data, len(data))
    src, dst = _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), _Blob()
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    if not fn(ctypes.byref(src), None, None, None, None, 0x1, ctypes.byref(dst)):  # 0x1 = UI_FORBIDDEN
        raise OSError("Windows could not " + ("encrypt" if protect else "decrypt") + " the secret")
    try:
        return ctypes.string_at(dst.pbData, dst.cbData)
    finally:
        kernel32.LocalFree(dst.pbData)


def _secret_file():
    return path("secrets.json")


def _load_secrets():
    try:
        return json.loads(_secret_file().read_text(encoding="utf-8"))
    except Exception:
        return {}


def set_secret(key, value):
    with _lock:
        data = _load_secrets()
        if value in (None, ""):
            data.pop(key, None)
        else:
            raw = json.dumps(value).encode()
            data[key] = ("dpapi:" + base64.b64encode(_dpapi(raw, True)).decode()) if WIN else ("plain:" + base64.b64encode(raw).decode())
        write_private(_secret_file(), json.dumps(data, indent=2))


def get_secret(key, default=None):
    v = _load_secrets().get(key)
    if not v:
        return default
    try:
        kind, payload = v.split(":", 1)
        raw = base64.b64decode(payload)
        return json.loads(_dpapi(raw, False) if kind == "dpapi" else raw)
    except Exception:
        return default
