"""Operating-system helpers (Windows and Linux). Standard library only."""
import ctypes
import os
import shutil
import subprocess
import re
import sys
import time

WIN = sys.platform == "win32"
NO_WINDOW = 0x08000000
DETACHED = 0x00000008 | 0x00000200


def run_hidden(cmd, **kw):
    if WIN:
        kw.setdefault("creationflags", NO_WINDOW)
    return subprocess.run(cmd, **kw)


def spawn(cmd, **kw):
    for k in ("stdout", "stderr", "stdin"):
        kw.setdefault(k, subprocess.DEVNULL)
    if WIN:
        kw.setdefault("creationflags", DETACHED)
    else:
        kw.setdefault("start_new_session", True)
    return subprocess.Popen(cmd, **kw)


def open_external(target) -> bool:
    t = str(target)
    try:
        if WIN:
            os.startfile(t)  # noqa: S606
        elif sys.platform == "darwin":
            spawn(["open", t])
        else:
            spawn(["xdg-open", t])
        return True
    except Exception:
        return False


# ---------------------------------------------------------------- memory / hardware
class _MemStatus(ctypes.Structure):
    _fields_ = [("dwLength", ctypes.c_uint32), ("dwMemoryLoad", ctypes.c_uint32),
                ("ullTotalPhys", ctypes.c_uint64), ("ullAvailPhys", ctypes.c_uint64),
                ("ullTotalPageFile", ctypes.c_uint64), ("ullAvailPageFile", ctypes.c_uint64),
                ("ullTotalVirtual", ctypes.c_uint64), ("ullAvailVirtual", ctypes.c_uint64),
                ("ullAvailExtendedVirtual", ctypes.c_uint64)]


def _k32():
    return ctypes.windll.kernel32  # type: ignore[attr-defined]


def memory():
    """(percent_used, total_gb) or (None, None)."""
    try:
        if WIN:
            m = _MemStatus()
            m.dwLength = ctypes.sizeof(_MemStatus)
            _k32().GlobalMemoryStatusEx(ctypes.byref(m))
            return int(m.dwMemoryLoad), m.ullTotalPhys / 1024 ** 3
        vals = {}
        with open("/proc/meminfo", encoding="utf-8") as f:
            for line in f.read().splitlines()[:6]:
                vals[line.split(":")[0]] = int(line.split()[1])
        return int(round((1 - vals["MemAvailable"] / vals["MemTotal"]) * 100)), vals["MemTotal"] / 1024 ** 2
    except Exception:
        return None, None


_nvml = None          # NVIDIA's own library, loaded once (False = not available)


class _NvUtil(ctypes.Structure):
    _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]


class _NvMem(ctypes.Structure):
    _fields_ = [("total", ctypes.c_ulonglong), ("free", ctypes.c_ulonglong), ("used", ctypes.c_ulonglong)]


def _nvml_handle():
    global _nvml
    if _nvml is None:
        _nvml = False
        try:
            if WIN:
                lib = None
                for p in (os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "nvml.dll"),
                          os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "NVIDIA Corporation", "NVSMI", "nvml.dll")):
                    if os.path.exists(p):
                        lib = ctypes.CDLL(p); break
            else:
                lib = ctypes.CDLL("libnvidia-ml.so.1")
            if lib is not None and lib.nvmlInit_v2() == 0:
                h = ctypes.c_void_p()
                if lib.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(h)) == 0:
                    _nvml = (lib, h)
        except Exception:
            _nvml = False
    return _nvml


def _gpu_nvml():
    lib, h = _nvml_handle()
    name = ctypes.create_string_buffer(96)
    u, m = _NvUtil(), _NvMem()
    if lib.nvmlDeviceGetName(h, name, 96) or lib.nvmlDeviceGetMemoryInfo(h, ctypes.byref(m)) or lib.nvmlDeviceGetUtilizationRates(h, ctypes.byref(u)):
        raise OSError("nvml")
    return name.value.decode(errors="replace"), m.total / 1024 ** 3, str(u.gpu)


def _gpu_registry():
    """Windows: the biggest graphics card listed by its driver (AMD, Intel, NVIDIA). Name and memory only."""
    import winreg
    best = (None, 0.0)
    base = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base) as k:
        for i in range(32):
            try:
                sub_ = winreg.EnumKey(k, i)
            except OSError:
                break
            try:
                with winreg.OpenKey(k, sub_) as d:
                    name = winreg.QueryValueEx(d, "DriverDesc")[0]
                    try:
                        mem = int(winreg.QueryValueEx(d, "HardwareInformation.qwMemorySize")[0])
                    except OSError:
                        raw = winreg.QueryValueEx(d, "HardwareInformation.MemorySize")[0]
                        mem = int.from_bytes(raw, "little") if isinstance(raw, bytes) else int(raw)
                    if mem / 1024 ** 3 > best[1]:
                        best = (name, mem / 1024 ** 3)
            except (OSError, ValueError):
                continue
    return best


def gpu():
    """(name, total_vram_gb, utilisation_percent or None). (None, None, None) when there's no usable graphics card."""
    if _nvml_handle():
        try:
            return _gpu_nvml()
        except Exception:
            pass
    try:
        out = run_hidden(["nvidia-smi", "--query-gpu=name,memory.total,utilization.gpu", "--format=csv,noheader,nounits"],
                         capture_output=True, text=True, timeout=3).stdout.strip().splitlines()
        name, total, util = [x.strip() for x in out[0].split(",")]
        return name, float(total) / 1024, util
    except Exception:
        pass
    if WIN:
        try:
            name, vram = _gpu_registry()
            # Ollama can use AMD Radeon cards, not Intel graphics; small shared-memory chips don't count either
            if name and vram >= 2 and "intel" not in name.lower():
                return name, vram, None
        except Exception:
            pass
    return None, None, None


def trim_memory():
    """Hand idle memory back to the OS (Windows: shrink the working set; Linux: malloc_trim)."""
    try:
        if WIN:
            k = _k32()
            k.GetCurrentProcess.restype = ctypes.c_void_p
            k.K32EmptyWorkingSet.argtypes = [ctypes.c_void_p]
            k.K32EmptyWorkingSet(k.GetCurrentProcess())
        elif sys.platform.startswith("linux"):
            ctypes.CDLL("libc.so.6").malloc_trim(0)
    except Exception:
        pass


def uptime_text():
    try:
        if WIN:
            f = _k32().GetTickCount64
            f.restype = ctypes.c_uint64
            secs = int(f() // 1000)
        else:
            with open("/proc/uptime", encoding="utf-8") as fh:
                secs = int(float(fh.read().split()[0]))
        d, r = divmod(secs, 86400)
        h, r = divmod(r, 3600)
        return (f"{d}d " if d else "") + f"{h}h {r // 60}m"
    except Exception:
        return "?"


def system_status_text():
    pct, total = memory()
    lines = [f"Uptime: {uptime_text()}"]
    if pct is not None:
        lines.append(f"Memory: {pct}% of {total:.1f} GB in use")
    try:
        du = shutil.disk_usage(os.path.abspath(os.sep))
        lines.append(f"Disk: {du.used / 1024 ** 3:.0f} of {du.total / 1024 ** 3:.0f} GB used ({round(100 * du.used / du.total)}%)")
    except Exception:
        pass
    name, vram, util = gpu()
    if name:
        lines.append(f"GPU: {name}, {vram:.0f} GB VRAM, {util}% busy")
    return "\n".join(lines)


def find_exe(names, extra_paths=()):
    for p in extra_paths:
        if p and os.path.exists(p):
            return p
    for n in names:
        w = shutil.which(n)
        if w:
            return w
    return None


def _start_menu_dirs():
    return [os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs"),
            os.path.join(os.environ.get("PROGRAMDATA", r"C:\ProgramData"), r"Microsoft\Windows\Start Menu\Programs")]


def find_start_app(word):
    """Find an app the way the Start menu does, so Microsoft Store apps (whose program file is locked away)
    and odd install folders are found too. Returns ("lnk", path), ("appid", AppID) or None."""
    if not WIN:
        return None
    w = word.lower()
    for root in _start_menu_dirs():
        for dirpath, _dirs, files in os.walk(root):
            for f in files:
                if f.lower().endswith(".lnk") and w in f.lower() and "uninstall" not in f.lower():
                    return ("lnk", os.path.join(dirpath, f))
    try:
        ps = ("Get-StartApps | Where-Object { $_.Name -like '*" + word.replace("'", "") + "*' -and $_.Name -notlike '*uninstall*' } "
              "| Select-Object -First 1 -ExpandProperty AppID")
        out = run_hidden(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True, text=True, timeout=20).stdout.strip()
        if out:
            return ("appid", out.splitlines()[0].strip())
    except Exception:
        pass
    return None


def start_app(entry):
    """Start what find_start_app found. The window is hidden afterwards by hide_windows."""
    kind, val = entry
    if kind == "lnk":
        os.startfile(val)
    elif kind == "appid":
        spawn(["explorer.exe", "shell:AppsFolder\\" + val])
    else:
        spawn([val])
    return True


def pick_file(title="Choose a file", kinds=("png", "jpg", "jpeg", "gif", "bmp", "webp")):
    """Open the system's file picker. Returns the chosen file, or None (cancelled, or no picker available)."""
    pattern = ";".join("*." + k for k in kinds)
    try:
        if WIN:
            q = lambda x: str(x).replace("'", "''")
            ps = ("Add-Type -AssemblyName System.Windows.Forms; $d=New-Object System.Windows.Forms.OpenFileDialog; "
                  f"$d.Title='{q(title)}'; $d.Filter='Pictures ({q(pattern)})|{q(pattern)}|All files (*.*)|*.*'; "
                  "$d.InitialDirectory=[Environment]::GetFolderPath('MyPictures'); "
                  "$o=New-Object System.Windows.Forms.Form -Property @{TopMost=$true}; "
                  "if($d.ShowDialog($o) -eq [System.Windows.Forms.DialogResult]::OK){[Console]::OutputEncoding=[Text.Encoding]::UTF8; Write-Output $d.FileName}")
            r = run_hidden(["powershell", "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-Command", ps],
                           capture_output=True, text=True, encoding="utf-8", timeout=600)
        elif shutil.which("zenity"):
            r = run_hidden(["zenity", "--file-selection", f"--title={title}", f"--file-filter=Pictures | {pattern.replace(';', ' ')}"],
                           capture_output=True, text=True, timeout=600)
        elif shutil.which("kdialog"):
            r = run_hidden(["kdialog", "--getopenfilename", os.path.expanduser("~"), pattern.replace(";", " ")], capture_output=True, text=True, timeout=600)
        else:
            return None
        out = (r.stdout or "").strip().splitlines()
        return out[-1].strip() if out else None
    except Exception:
        return None


def sync_apps_entry(version):
    """Windows: keep the version shown in Settings > Apps current after an in-app update."""
    if not WIN:
        return
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall\ARMSTRONG", 0,
                            winreg.KEY_READ | winreg.KEY_SET_VALUE) as k:
            if winreg.QueryValueEx(k, "DisplayVersion")[0] != version:
                winreg.SetValueEx(k, "DisplayVersion", 0, winreg.REG_SZ, version)
    except OSError:
        pass


def set_hotkey(key):
    """Windows: the open-anywhere hotkey. A tiny helper (armstrong.hotkey_helper) waits for the key and opens ARMSTRONG,
    or brings it to the front if it's already open. It starts when you sign in. key='' removes it. Returns a message."""
    from armstrong.core import store
    from armstrong import hotkey_helper as H
    if not WIN:
        return "The open-anywhere hotkey is Windows only (on Linux, add one in your desktop's keyboard settings)."
    try:
        parsed = H.parse(key)
    except ValueError as e:
        store.save({"hotkey": ""})
        return str(e)
    key = (key or "").strip().upper().replace("CTRL+ALT+", "")
    store.save({"hotkey": key})
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    if not os.path.exists(pyw):
        pyw = sys.executable
    # the Startup-folder shortcut starts the helper when you sign in; old shortcut hotkeys (which Windows often ignored) are cleared
    ps = ("$s=New-Object -ComObject WScript.Shell; "
          "foreach($p in @([Environment]::GetFolderPath('Desktop')+'\\ARMSTRONG.lnk', [Environment]::GetFolderPath('StartMenu')+'\\Programs\\ARMSTRONG.lnk')){"
          "if(Test-Path $p){$l=$s.CreateShortcut($p); if($l.Hotkey){$l.Hotkey=''; $l.Save()}}}; "
          "$st=[Environment]::GetFolderPath('Startup')+'\\ARMSTRONG hotkey.lnk'; ")
    q = lambda x: x.replace("'", "''")     # safe inside PowerShell quotes (e.g. a user folder like O'Brien)
    pyw_q, root_q = q(pyw), q(root)
    if parsed:
        ps += (f"$l=$s.CreateShortcut($st); $l.TargetPath='{pyw_q}'; $l.Arguments='-m armstrong.hotkey_helper'; "
               f"$l.WorkingDirectory='{root_q}'; $l.Description='ARMSTRONG open-anywhere hotkey'; $l.WindowStyle=7; $l.Save()")
    else:
        ps += "Remove-Item -LiteralPath $st -ErrorAction SilentlyContinue"
    try:
        run_hidden(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps], capture_output=True, text=True, timeout=30)
    except Exception as e:
        return f"Couldn't set the hotkey: {e}"
    if not parsed:
        return "Hotkey removed."            # a running helper notices within 2 seconds and stops
    try:
        os.remove(H.status_path())
    except OSError:
        pass
    try:
        spawn([pyw, "-m", "armstrong.hotkey_helper"], cwd=root)   # does nothing if one is already running
    except Exception as e:
        return f"Couldn't start the hotkey helper: {e}"
    for _ in range(20):                     # it reports back within a moment
        time.sleep(0.25)
        try:
            st = open(H.status_path(), encoding="utf-8").read()
        except OSError:
            continue
        if st.startswith("ok"):
            return f"Done: press {H.label(key)} anywhere to open ARMSTRONG (or bring it to the front). Works straight away."
        if st.startswith("taken"):
            return f"{H.label(key)} is already used by another app. Pick a different key."
        if st.startswith("bad"):
            return st[5:]
    return f"Set to {H.label(key)}. If it doesn't respond, sign out and back in once."


def is_local_address(url):
    """This computer or your home network (127.x, 192.168.x, 10.x, 172.16-31.x, *.local, plain names)."""
    import ipaddress
    import urllib.parse
    host = (urllib.parse.urlsplit(url).hostname or "").strip("[]").lower()
    if host in ("localhost",) or host.endswith(".local") or host.endswith(".lan") or (host and "." not in host and ":" not in host):
        return True
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_loopback or ip.is_private or ip.is_link_local
    except ValueError:
        return False


def open_url(req, timeout=10, context=None):
    """urlopen, but things on this computer or your home network never go through a proxy: VPN apps, antivirus web
    shields and work/school setups add one, and it can't reach your own devices."""
    import urllib.request
    url = req.full_url if hasattr(req, "full_url") else str(req)
    if not is_local_address(url):
        return urllib.request.urlopen(req, timeout=timeout, context=context)
    handlers = [urllib.request.ProxyHandler({})]
    if context is not None:
        handlers.append(urllib.request.HTTPSHandler(context=context))
    return urllib.request.build_opener(*handlers).open(req, timeout=timeout)


# ---------------------------------------------------------------- running apps out of sight (music apps)
def process_running(image):
    """Is a program with this file name (e.g. 'Spotify.exe') running for this user?"""
    if not WIN:
        try:
            return subprocess.run(["pgrep", "-if", image.replace(".exe", "")], capture_output=True, timeout=5).returncode == 0
        except Exception:
            return False
    try:
        out = run_hidden(["tasklist", "/FI", f"IMAGENAME eq {image}", "/NH", "/FO", "CSV"], capture_output=True, text=True, timeout=8).stdout
        return image.lower() in out.lower()
    except Exception:
        return False


def _windows_of(image):
    """Visible top-level windows belonging to programs with this file name."""
    import ctypes
    from ctypes import wintypes
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    found = []
    proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]

    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd) or user32.GetWindowTextLengthW(hwnd) == 0:
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        h = kernel32.OpenProcess(0x1000, False, pid.value)          # PROCESS_QUERY_LIMITED_INFORMATION
        if h:
            buf = ctypes.create_unicode_buffer(520)
            size = wintypes.DWORD(520)
            if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)) and os.path.basename(buf.value).lower() == image.lower():
                found.append(hwnd)
            kernel32.CloseHandle(h)
        return True
    user32.EnumWindows(proto(cb), 0)
    return found


def hide_windows(image, seconds=25, stop=None):
    """Keep a program's windows out of sight while it starts (Electron apps often show their window a few times).
    The program keeps running (and usually keeps its tray icon); show_windows brings it back. `stop` (a
    threading.Event) ends the hiding early, e.g. when ARMSTRONG has to bring the window up after all."""
    if not WIN:
        return
    import ctypes
    from ctypes import wintypes
    ctypes.windll.user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    end, quiet = time.time() + seconds, 0
    while time.time() < end and not (stop is not None and stop.is_set()):
        wins = _windows_of(image)
        for w in wins:
            ctypes.windll.user32.ShowWindow(w, 0)                    # SW_HIDE
        quiet = quiet + 1 if not wins else 0
        time.sleep(0.4)


def show_windows(image):
    if not WIN:
        return False
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    shown = []
    proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    kernel32 = ctypes.windll.kernel32
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]

    def cb(hwnd, _):                       # hidden windows too, this time
        if user32.GetWindowTextLengthW(hwnd) == 0:
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        h = kernel32.OpenProcess(0x1000, False, pid.value)
        if h:
            buf = ctypes.create_unicode_buffer(520)
            size = wintypes.DWORD(520)
            if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)) and os.path.basename(buf.value).lower() == image.lower():
                shown.append(hwnd)
            kernel32.CloseHandle(h)
        return True
    user32.EnumWindows(proto(cb), 0)
    for w in shown[:1]:                    # the main window only (Electron apps also own hidden helper windows)
        user32.ShowWindow(w, 9)
        user32.SetForegroundWindow(w)
    return bool(shown)
