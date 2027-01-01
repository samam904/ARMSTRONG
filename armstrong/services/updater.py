"""Updates without reinstalling.

Whoever distributes ARMSTRONG publishes two files (tools/make_release.py builds them):
  latest.json    {"version": "1.2.0", "url": "https://.../armstrong-1.2.0.zip", "sha256": "...", "notes": "..."}
  the zip        the 'armstrong' package folder
The app checks latest.json, downloads the zip, checks its SHA-256, swaps the code in place (your settings live
elsewhere and are never touched) and keeps the old version so it can roll back if anything goes wrong.
"""
import hashlib
import io
import json
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from armstrong import VERSION
from armstrong.core import store

PKG = Path(__file__).resolve().parents[1]
APP = PKG.parent


def channel_url():
    url = store.get("updates.channel_url", "")
    if not url:
        try:
            url = json.loads((APP / "distribution.json").read_text(encoding="utf-8")).get("update_url", "")
        except Exception:
            url = ""
    return url


def _v(s):
    return tuple(int(x) for x in str(s).split("-")[0].split(".") if x.isdigit())


def check(timeout=8):
    """(newer_available, manifest or error text)."""
    url = channel_url()
    if not url:
        return False, "No update channel is set (Settings > Updates)."
    if not url.startswith("https://") and not url.startswith("http://127.0.0.1") and not url.startswith("http://localhost"):
        return False, "The update address must use https."
    try:
        m = json.loads(urllib.request.urlopen(urllib.request.Request(url, headers={"Cache-Control": "no-cache"}), timeout=timeout).read().decode())
    except Exception as e:
        return False, friendly_error(e)
    if not isinstance(m, dict) or not all(k in m for k in ("version", "url", "sha256")):
        return False, "The update information online is incomplete, so ARMSTRONG can't update right now. Try again later."
    return _v(m["version"]) > _v(VERSION), m


def friendly_error(e):
    """An update problem in plain words (instead of 'HTTP Error 404: Not Found')."""
    import socket
    import ssl
    import urllib.error
    if isinstance(e, str):
        return e
    if isinstance(e, urllib.error.HTTPError):
        if e.code == 404:
            return ("Couldn't check for updates: the update files weren't found online (404). The newest version may not be "
                    "published yet, or the update address in Settings > Updates is wrong. Try again later.")
        if e.code in (403, 429):
            return "Couldn't check for updates: GitHub is limiting requests right now. Try again in a little while."
        if e.code >= 500:
            return "Couldn't check for updates: the update server is having problems. Try again later."
        return f"Couldn't check for updates: the update server said no ({e.code})."
    reason = getattr(e, "reason", e)
    if isinstance(reason, ssl.SSLError) or isinstance(e, ssl.SSLError):
        return ("Couldn't check for updates: a secure connection couldn't be made. This is often antivirus or a network filter "
                "checking web traffic. Try again later or on another network.")
    if isinstance(reason, (socket.timeout, TimeoutError)) or isinstance(e, (socket.timeout, TimeoutError)):
        return "Couldn't check for updates: the update server took too long to answer. Check your internet connection and try again."
    if isinstance(e, urllib.error.URLError) or isinstance(reason, OSError):
        return "Couldn't check for updates: ARMSTRONG couldn't reach the internet. Check your connection and try again."
    if isinstance(e, ValueError):
        return "The update information online is damaged, so ARMSTRONG can't update right now. Try again later."
    return f"Couldn't check for updates: {e}"


def apply(manifest, progress=lambda pct: None):
    """Download, verify and install. Returns a message. Restart ARMSTRONG afterwards."""
    url = manifest["url"]
    if not url.startswith("https://") and "127.0.0.1" not in url and "localhost" not in url:
        raise RuntimeError("The download address must use https.")
    with urllib.request.urlopen(url, timeout=60) as r:
        total, buf = int(r.headers.get("Content-Length") or 0), io.BytesIO()
        while True:
            chunk = r.read(65536)
            if not chunk:
                break
            buf.write(chunk)
            if total:
                progress(min(99, buf.tell() * 100 // total))
    data = buf.getvalue()
    if hashlib.sha256(data).hexdigest().lower() != manifest["sha256"].lower():
        raise RuntimeError("The download doesn't match its fingerprint (SHA-256), so it was not installed.")
    zf = zipfile.ZipFile(io.BytesIO(data))
    names = zf.namelist()
    if not any(n.startswith("armstrong/") and n.endswith("__init__.py") for n in names):
        raise RuntimeError("The download doesn't contain ARMSTRONG.")
    for n in names:
        if n.startswith("/") or ".." in Path(n).parts:
            raise RuntimeError("The download contains unsafe paths, so it was not installed.")
    stage = Path(tempfile.mkdtemp(prefix="armstrong-update-", dir=APP))
    try:
        zf.extractall(stage)
        new_pkg = stage / "armstrong"
        compile_ok = __import__("compileall").compile_dir(str(new_pkg), quiet=1)
        if not compile_ok:
            raise RuntimeError("The new version has errors, so it was not installed.")
        old = APP / "armstrong.previous"
        if old.exists():
            shutil.rmtree(old, ignore_errors=True)
        PKG.rename(old)
        try:
            shutil.move(str(new_pkg), str(PKG))
        except Exception:
            if PKG.exists():
                shutil.rmtree(PKG, ignore_errors=True)
            old.rename(PKG)
            raise
        for extra in ("README.txt", "requirements.txt", "ARMSTRONG.cmd", "armstrong.sh", "uninstall.ps1"):
            if (stage / extra).exists():
                shutil.copy2(stage / extra, APP / extra)
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    req = manifest.get("requires") or []
    if req:
        __import__("subprocess").run([sys.executable, "-m", "pip", "install", "-q", *req], timeout=600)
    progress(100)
    return f"Updated to {manifest['version']}. Restart ARMSTRONG to use it."


# ---------------------------------------------------------------- the desktop app (ARMSTRONG Desktop)
DESKTOP_EXE = "ARMSTRONG Desktop.exe"


def desktop_dir():
    return APP / "desktop"


def desktop_exe():
    return desktop_dir() / DESKTOP_EXE


def desktop_installed():
    return desktop_exe().exists()


def webview2_ok():
    """The desktop app draws its window with Microsoft Edge WebView2 (built into Windows 11, and almost every Windows 10)."""
    if sys.platform != "win32":
        return True
    import winreg
    guid = r"{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
    for root, path in ((winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{guid}"),
                       (winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\Microsoft\EdgeUpdate\Clients\{guid}"),
                       (winreg.HKEY_CURRENT_USER, rf"Software\Microsoft\EdgeUpdate\Clients\{guid}")):
        try:
            with winreg.OpenKey(root, path) as k:
                v, _ = winreg.QueryValueEx(k, "pv")
                if v and v != "0.0.0.0":
                    return True
        except OSError:
            continue
    import os   # some PCs have it without those registry entries: look for its folder too
    for base in (os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), os.environ.get("ProgramFiles", r"C:\Program Files"),
                 os.environ.get("LOCALAPPDATA", "")):
        app = Path(base or ".") / "Microsoft" / "EdgeWebView" / "Application"
        try:
            if base and app.is_dir() and any((d / "msedgewebview2.exe").exists() for d in app.iterdir() if d.is_dir()):
                return True
        except OSError:
            pass
    return False


def _download(url, progress, limit=400 * 1024 * 1024):
    if not url.startswith("https://") and "127.0.0.1" not in url and "localhost" not in url:
        raise RuntimeError("The download address must use https.")
    with urllib.request.urlopen(url, timeout=60) as r:
        total, buf = int(r.headers.get("Content-Length") or 0), io.BytesIO()
        while True:
            chunk = r.read(65536)
            if not chunk:
                break
            buf.write(chunk)
            if buf.tell() > limit:
                raise RuntimeError("The download is far too big, so it was stopped.")
            if total:
                progress(min(99, buf.tell() * 100 // total))
    return buf.getvalue()


def install_desktop(info, target, progress=lambda pct: None, replace_running=False):
    """Download the desktop app zip named in latest.json ("desktop": {"version", "url", "sha256"}), check its fingerprint
    and put its files in `target`. replace_running: the app is running (it's updating itself), so its files are renamed
    to *.old (Windows allows renaming files in use) and removed the next time it starts."""
    data = _download(info["url"], progress)
    if hashlib.sha256(data).hexdigest().lower() != str(info.get("sha256", "")).lower():
        raise RuntimeError("The download doesn't match its fingerprint (SHA-256), so it was not installed.")
    zf = zipfile.ZipFile(io.BytesIO(data))
    names = [n for n in zf.namelist() if not n.endswith("/")]
    for n in names:
        if n.startswith("/") or "\\" in n or ".." in Path(n).parts:
            raise RuntimeError("The download contains unsafe paths, so it was not installed.")
    flat = {Path(n).name: n for n in names}
    if DESKTOP_EXE not in flat:
        raise RuntimeError("The download doesn't contain the desktop app.")
    target = Path(target)
    target.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix="desktop-update-", dir=target))
    try:
        for short, full in flat.items():
            with zf.open(full) as src, open(stage / short, "wb") as dst:
                shutil.copyfileobj(src, dst)
        for short in flat:
            dest = target / short
            if dest.exists():
                if replace_running:
                    old = target / (short + ".old")
                    try:
                        old.unlink()
                    except OSError:
                        pass
                    dest.rename(old)
                else:
                    try:
                        dest.unlink()
                    except OSError:
                        raise RuntimeError("The desktop app is open. Close it, then try again.")
            shutil.move(str(stage / short), str(dest))
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    progress(100)
    return f"Desktop app {info.get('version', '')} installed."


def desktop_shortcuts():
    """Start menu and desktop shortcuts for the desktop app (Windows)."""
    if sys.platform != "win32":
        return
    exe = str(desktop_exe())
    q = lambda x: x.replace("'", "''")
    ps = ("$s=New-Object -ComObject WScript.Shell; "
          "foreach($p in @([Environment]::GetFolderPath('StartMenu')+'\\Programs\\ARMSTRONG Desktop.lnk', [Environment]::GetFolderPath('Desktop')+'\\ARMSTRONG Desktop.lnk')){"
          f"$l=$s.CreateShortcut($p); $l.TargetPath='{q(exe)}'; $l.WorkingDirectory='{q(str(desktop_dir()))}'; "
          f"$l.IconLocation='{q(exe)},0'; $l.Description='ARMSTRONG desktop app'; $l.Save()}}")
    try:
        from armstrong.core import platform as P
        P.run_hidden(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps], capture_output=True, text=True, timeout=30)
    except Exception:
        pass


def desktop_upgrade(progress=lambda pct: None):
    """Terminal ARMSTRONG -> the desktop app: download it from the update channel, install it next to ARMSTRONG and make
    shortcuts. Settings, memories and widgets are shared, so nothing needs moving. Returns a message."""
    if sys.platform != "win32":
        return "The desktop app is for Windows. (On Linux you can build it yourself from the desktop-src folder on GitHub.)"
    if not webview2_ok():
        return ("The desktop app needs Microsoft Edge WebView2, which isn't on this PC. Get the 'Evergreen Bootstrapper' from "
                "developer.microsoft.com/microsoft-edge/webview2 (free, from Microsoft), install it, then try again.")
    newer, m = check()
    if not isinstance(m, dict):
        return m
    info = m.get("desktop") or {}
    if not info.get("url") or not info.get("sha256"):
        return "The desktop app isn't published on the update channel yet."
    if _v(m["version"]) > _v(VERSION):
        return (f"Update ARMSTRONG first (type 'update'): the desktop app needs ARMSTRONG {m['version']}, and you have {VERSION}.")
    msg = install_desktop(info, desktop_dir(), progress)
    desktop_shortcuts()
    store.save({"open_with": "desktop"})
    return (msg + " Open it from the Start menu (ARMSTRONG Desktop) or type 'desktop open'. Your settings, memories, widgets, "
            "music and home set-ups come with you, and this terminal version keeps working too.")


def desktop_open():
    if not desktop_installed():
        return "The desktop app isn't installed yet. Type 'desktop' to get it."
    try:
        import os
        os.startfile(str(desktop_exe()))  # type: ignore[attr-defined]
    except (OSError, AttributeError) as e:
        return f"Couldn't open the desktop app: {e}"
    return "Opening the desktop app..."


def rollback():
    old = APP / "armstrong.previous"
    if not old.exists():
        return "There's no previous version to go back to."
    bad = APP / "armstrong.bad"
    shutil.rmtree(bad, ignore_errors=True)
    PKG.rename(bad)
    old.rename(PKG)
    shutil.rmtree(bad, ignore_errors=True)
    return "Went back to the previous version. Restart ARMSTRONG."


def cli_update():
    newer, m = check()
    if not newer:
        return m if isinstance(m, str) else f"ARMSTRONG {VERSION} is up to date."
    return apply(m, lambda p: print(f"\rdownloading {p:3d}%", end="", flush=True))
