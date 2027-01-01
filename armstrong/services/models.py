"""Which local AI to run: a catalogue with rough hardware needs, a feature picker, and installing through Ollama.

Sizes are for the default 4-bit downloads. 'vram' is what you want on the graphics card for it to be fast;
without a big enough GPU Ollama runs it on the CPU from normal RAM instead (works, just slower).
"""
import json
import os
import re
import urllib.request

from armstrong.core import platform as P

FEATURES = {
    "chat": "Chat and answer questions",
    "tools": "Control music, home devices, web, games (tool calling)",
    "smart": "Better reasoning and longer answers",
    "vision": "Understand pictures you paste in",
    "code": "Strong at code",
    "uncensored": "Fewer refusals (abliterated model)",
}

CATALOG = [
    {"tag": "qwen2.5:0.5b", "name": "Featherweight", "size": 0.4, "ram": 2, "vram": 1, "speed": 5, "quality": 1, "features": ["chat"]},
    {"tag": "qwen2.5:7b", "name": "Balanced", "size": 4.7, "ram": 10, "vram": 6, "speed": 3, "quality": 3, "features": ["chat", "tools", "smart", "code"]},
    {"tag": "qwen2.5-coder:7b", "name": "Coder", "size": 4.7, "ram": 10, "vram": 6, "speed": 3, "quality": 3, "features": ["chat", "tools", "code"]},
    {"tag": "huihui_ai/qwen2.5-abliterate:7b", "name": "Balanced, uncensored", "size": 4.7, "ram": 10, "vram": 6, "speed": 3, "quality": 3,
     "features": ["chat", "tools", "smart", "code", "uncensored"]},
    # the heavy pair does everything: chat, tools, reasoning, pictures and code (Qwen3-VL, newer than the Qwen2.5 models above)
    # the '-instruct' versions answer straight away; plain ':8b' is the 'thinking' version, which writes a long
    # hidden essay before every reply (about 25 seconds even on a fast graphics card)
    {"tag": "qwen3-vl:8b-instruct", "name": "Heavy", "size": 6.2, "ram": 12, "vram": 8, "speed": 2, "quality": 5,
     "features": ["chat", "tools", "smart", "vision", "code"]},
    {"tag": "huihui_ai/qwen3-vl-abliterated:8b-instruct", "name": "Heavy, uncensored", "size": 6.1, "ram": 12, "vram": 8, "speed": 2, "quality": 5,
     "features": ["chat", "tools", "smart", "vision", "code", "uncensored"]},
]


def hardware():
    pct, ram = P.memory()
    name, vram, _ = P.gpu()
    return {"ram": round(ram or 0, 1), "gpu": name, "vram": round(vram or 0, 1), "cpus": os.cpu_count() or 1}


def fits(m, hw):
    """'gpu' (fast), 'cpu' (works, slower) or None (too big)."""
    if hw["vram"] and hw["vram"] >= m["vram"]:
        return "gpu"
    return "cpu" if hw["ram"] >= m["ram"] else None


def recommend(wanted, hw=None, budget=None):
    """Best model for the ticked features. budget = graphics memory (GB) it may use; None = all of it."""
    hw = hw or hardware()
    wanted = set(wanted) | {"chat"}
    ok = [m for m in CATALOG if wanted <= set(m["features"]) and fits(m, hw)]
    if not ok:
        return None, [m for m in CATALOG if wanted <= set(m["features"])]
    if "uncensored" not in wanted:                       # never suggest that unless it was asked for
        ok = [m for m in ok if "uncensored" not in m["features"]] or ok
    gpu = [m for m in ok if fits(m, hw) == "gpu" and (budget is None or m["vram"] <= budget)]
    pool = gpu or ok
    extra = lambda m: len(set(m["features"]) - wanted)  # fewer features you didn't ask for = simpler, lighter
    return max(pool, key=lambda m: (m["quality"], -extra(m), -m["size"])), ok


def recommend_for(use, wanted, hw=None):
    """use = 'gaming' (AI running while you play) or 'work'. Returns (model or None, why)."""
    hw = hw or hardware()
    wanted_s = set(wanted) | {"chat"}
    vram = hw["vram"] or 0
    if use == "gaming":
        reserve = max(10.0, vram * 0.6)                  # games want most of the graphics card
        budget = vram - reserve
        # 'strong at code' and 'better reasoning' need bigger models; next to a game, keep only what's essential
        for need, note in ((wanted_s, ""), ((wanted_s & {"chat", "tools", "vision", "uncensored"}) | {"chat"},
                                            " (lighter: skips the extras that need a bigger model)")):
            usable = [x for x in CATALOG if need <= set(x["features"]) and ("uncensored" in need or "uncensored" not in x["features"])]
            gpu = [x for x in usable if budget >= 2 and x["vram"] <= budget]
            if gpu:
                m = max(gpu, key=lambda x: (x["quality"], -len(set(x["features"]) - need), -x["size"]))
                return m, f"uses about {m['vram']} GB of your {vram:.0f} GB graphics memory, leaving ~{vram - m['vram']:.0f} GB for games" + note
            cpu = [x for x in usable if x["ram"] <= max(4, hw["ram"] - 12)]
            if cpu and (budget < 2 or note):
                m = max(cpu, key=lambda x: (x["speed"] >= 4, x["quality"], -x["size"]))
                return m, "runs on the processor so the graphics card stays free for games (replies are slower)" + note
        return None, "nothing with those features is light enough to run next to a game; untick something"
    m, _ = recommend(wanted, hw, vram * 0.95 if vram else None)
    if not m:
        return None, "nothing with those features fits this computer; untick something"
    return m, (f"the strongest that fits your {vram:.0f} GB graphics card: fast, best answers" if fits(m, hw) == "gpu"
               else "the strongest this computer can run (on the processor, so replies take a while)")


def explain_error(err, m):
    """Turn Ollama's pull errors into something a person can act on."""
    e = str(err)
    low = e.lower()
    if "file does not exist" in low or "manifest" in low or "not found" in low:
        return (f"Ollama couldn't find '{m['name']}' online ({e}). Pick another model"
                + (" (Heavy is the same size)." if m.get("template_from") else "."))
    if "refused" in low or "urlopen error" in low:
        return "Lost contact with Ollama. Check it's running (its icon by the clock), then press DOWNLOAD again."
    if "space" in low or "disk" in low:
        return f"Not enough disk space for this model ({e}). Free some space or choose a smaller model."
    return f"Download failed: {e}"


def needs_text(wanted):
    """Smallest requirements for a feature set, for the 'pick features, see what you need' screen."""
    wanted = set(wanted) | {"chat"}
    cands = [m for m in CATALOG if wanted <= set(m["features"])]
    if not cands:
        return "No single model covers all of those. Try fewer features."
    m = min(cands, key=lambda x: x["ram"])
    return (f"Smallest model with those features: {m['name']} ({m['tag']})\n"
            f"Download {m['size']:.1f} GB  |  RAM {m['ram']} GB minimum  |  GPU memory {m['vram']} GB for full speed")


# ---------------------------------------------------------------- Ollama
def host():
    """Ollama's address. OLLAMA_HOST is often set to 0.0.0.0 (so other devices can reach Ollama) or given without a
    port; 0.0.0.0 can't be connected to on Windows, so this computer's own address and Ollama's port are used instead."""
    raw = (os.environ.get("OLLAMA_HOST", "") or "").strip()
    scheme = "https" if raw.startswith("https://") else "http"
    h = re.sub(r"^https?://", "", raw).rstrip("/")
    m = re.match(r"^(\[[^\]]*\]|[^:/]*)(?::(\d+))?", h)
    name, port = (m.group(1), m.group(2)) if m else ("", None)
    if name in ("", "0.0.0.0", "[::]", "::", "*"):
        name = "127.0.0.1"
    return f"{scheme}://{name}:{port or 11434}"


def is_local():
    return re.sub(r"^https?://", "", host()).split(":")[0].strip("[]") in ("127.0.0.1", "localhost", "::1")


# Ollama runs on this computer, so talking to it must never go through a proxy (VPN apps, antivirus web shields and
# work/school setups add one, and it would swallow every message to Ollama)
_local_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def open_local(req, timeout=10):
    return _local_opener.open(req, timeout=timeout)


def ollama_running():
    try:
        open_local(host() + "/api/version", timeout=2)
        return True
    except Exception:
        return False


def find_ollama():
    """Path to Ollama's program, or None."""
    import shutil
    exe = shutil.which("ollama")
    if exe:
        return exe
    if P.WIN:
        dirs = [os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Ollama"), os.path.join(os.environ.get("ProgramFiles", ""), "Ollama")]
        # installed somewhere else (e.g. D:\Ollama), or added to PATH after Windows started: ask Windows where it is
        try:
            import winreg
            for hive, sub in ((winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
                              (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Uninstall")):
                try:
                    with winreg.OpenKey(hive, sub) as k:
                        for i in range(winreg.QueryInfoKey(k)[0]):
                            try:
                                with winreg.OpenKey(k, winreg.EnumKey(k, i)) as e:
                                    if str(winreg.QueryValueEx(e, "DisplayName")[0]).lower().startswith("ollama"):
                                        for val in ("InstallLocation", "DisplayIcon"):
                                            try:
                                                v = str(winreg.QueryValueEx(e, val)[0]).strip('"').split(",")[0]
                                                dirs.append(v if os.path.isdir(v) else os.path.dirname(v))
                                            except OSError:
                                                pass
                            except OSError:
                                continue
                except OSError:
                    continue
            for hive, sub in ((winreg.HKEY_CURRENT_USER, "Environment"),
                              (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment")):
                try:
                    with winreg.OpenKey(hive, sub) as k:
                        dirs += [os.path.expandvars(p) for p in str(winreg.QueryValueEx(k, "Path")[0]).split(";") if p]
                except OSError:
                    pass
        except ImportError:
            pass
        for d in dirs:
            if d and os.path.exists(os.path.join(d, "ollama.exe")):
                return os.path.join(d, "ollama.exe")
    return None


def pick_installed(names):
    """When no model is chosen yet but some are installed: the best one to use. Catalog models first (biggest that's
    listed), then anything else that isn't a helper (embedding) model."""
    names = [n for n in names if "embed" not in n.lower()]
    if not names:
        return None
    order = [m["tag"] for m in reversed(CATALOG)]
    for tag in order:
        for n in names:
            if n == tag or n == tag + ":latest" or (":" not in tag and n.split(":")[0] == tag):
                return n
    return names[0]


START_PROBLEM = ""     # why the last start failed, in Ollama's own words (shown to the user)


import threading as _threading
_start_lock = _threading.Lock()


def start_ollama(wait=60, _retry=True):
    """Start Ollama's engine if it isn't running (one start at a time, so two never fight over its place)."""
    with _start_lock:
        return _start_ollama(wait, _retry)


def _start_ollama(wait=60, _retry=True):
    """Start Ollama's engine in the background if it's installed but not running. True once it answers.
    Starts 'ollama serve' directly, with no window: the Ollama *app* opens a full-screen window and, on its first run,
    can sit on a welcome screen without starting the engine at all."""
    global START_PROBLEM
    import time
    from armstrong.core import store
    if ollama_running():
        START_PROBLEM = ""
        return True
    exe = find_ollama()
    if not exe:
        START_PROBLEM = "Ollama isn't installed."
        return False
    if not is_local():
        START_PROBLEM = "OLLAMA_HOST points at another computer, so ARMSTRONG can't start Ollama here."
        return False
    env = dict(os.environ)
    env["OLLAMA_MODELS"] = models_dir()           # the folder chosen in Settings, even if Windows hasn't passed it on yet
    logp = store.path("ollama-start.log")
    try:
        log = open(logp, "w", encoding="utf-8", errors="replace")
        proc = P.spawn([exe, "serve"], stdout=log, stderr=log, env=env, cwd=os.path.dirname(exe))
    except Exception as e:
        START_PROBLEM = f"Couldn't run {exe}: {e}"
        return False
    end = time.time() + wait
    while time.time() < end:
        time.sleep(0.7)
        if ollama_running():
            START_PROBLEM = ""
            return True
        if proc.poll() is not None:               # it stopped by itself: something's wrong, say what
            time.sleep(0.5)
            if ollama_running():                  # (another copy was already starting up: fine)
                START_PROBLEM = ""
                return True
            break
    try:
        lines = [l.strip() for l in open(logp, encoding="utf-8", errors="replace").read().splitlines() if l.strip()]
        err = next((l for l in reversed(lines) if "error" in l.lower() or "panic" in l.lower()), lines[-1] if lines else "")
    except OSError:
        err = ""
    START_PROBLEM = ("Ollama stopped: " + err[-220:]) if err else "Ollama didn't answer in time."
    low = START_PROBLEM.lower()
    if _retry and ("bind" in low or "only one usage" in low or "address already in use" in low or "didn't answer" in low):
        # a stuck copy (often the Ollama app's own half-started engine) is holding its place: stop every copy, try once more
        try:
            proc.kill()
        except Exception:
            pass
        stop_ollama()
        return _start_ollama(wait, _retry=False)
    return False


def start_problem_text():
    """A sentence for the screen: what went wrong starting Ollama, and what to try."""
    p = START_PROBLEM or "Ollama didn't start."
    hint = ""
    low = p.lower()
    if "bind" in low or "address" in low or "only one usage" in low:
        hint = " Another copy of Ollama is stuck: restart the PC (or end 'ollama' in Task Manager) and try again."
    elif "space" in low or "disk" in low:
        hint = " Its drive is full: move AI models to another drive in Settings > AI model."
    elif "isn't installed" in low:
        hint = " Get it free from ollama.com."
    return p + hint + " (Details: ARMSTRONG's folder > ollama-start.log)"


def installed():
    try:
        data = json.loads(open_local(host() + "/api/tags", timeout=4).read().decode())
        return [m["name"] for m in data.get("models", [])]
    except Exception:
        return []


def loaded(model):
    """Is this model already in memory (so the reply starts straight away)?"""
    try:
        data = json.loads(open_local(host() + "/api/ps", timeout=3).read().decode())
        return any(m.get("name") == model or m.get("model") == model or m.get("name", "").split(":")[0] == model.split(":")[0] for m in data.get("models", []))
    except Exception:
        return False


def fast_alternative(tag):
    """The version of a model that answers without thinking first, if there is one.
    'huihui_ai/qwen3-vl-abliterated:8b' -> 'huihui_ai/qwen3-vl-abliterated:8b-instruct'."""
    import re
    m = re.match(r"^(.*qwen3-vl(?:-abliterated)?):(\d+b)(?:-thinking)?(-q\w+)?$", tag or "")
    if m and "instruct" not in tag:
        return f"{m.group(1)}:{m.group(2)}-instruct{m.group(3) or ''}"
    return None


def delete(tag):
    req = urllib.request.Request(host() + "/api/delete", data=json.dumps({"model": tag}).encode(),
                                 headers={"Content-Type": "application/json"}, method="DELETE")
    open_local(req, timeout=30).read()


def warm_up(model, keep_alive="30m", num_ctx=8192):
    """Load the model into memory in the background, so the first reply doesn't wait for it.
    It must be loaded with the same memory size (num_ctx) the chat uses, or Ollama reloads it on the first message."""
    try:
        req = urllib.request.Request(host() + "/api/generate", data=json.dumps({"model": model, "keep_alive": keep_alive,
                                                                                 "options": {"num_ctx": int(num_ctx)}}).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
        open_local(req, timeout=300).read()
        return True
    except Exception:
        return False


def pull(tag, progress=lambda done, total, status: None):
    """Download a model, reporting progress. Raises on failure."""
    req = urllib.request.Request(host() + "/api/pull", data=json.dumps({"model": tag, "stream": True}).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    layers = {}                       # a model downloads in parts; add them up so the bar goes 0-100% once
    with open_local(req, timeout=3600) as r:
        for line in r:
            if not line.strip():
                continue
            ev = json.loads(line)
            if ev.get("error"):
                raise RuntimeError(ev["error"])
            if ev.get("digest") and ev.get("total"):
                layers[ev["digest"]] = (ev.get("completed", 0) or 0, ev["total"])
            done, total = sum(c for c, _ in layers.values()), sum(t for _, t in layers.values())
            progress(done, total, ev.get("status", ""))
    progress(1, 1, "success")


def make_alias(alias, base, template_from=None):
    """Create a local model name (keeps the tool-calling template of a known family when needed)."""
    body = {"model": alias, "from": base, "stream": False}
    if template_from:
        try:
            show = json.loads(open_local(urllib.request.Request(host() + "/api/show", data=json.dumps({"model": template_from}).encode(),
                                                                            headers={"Content-Type": "application/json"}, method="POST"), timeout=30).read().decode())
            if show.get("template"):
                body["template"] = show["template"]
        except Exception:
            pass
    req = urllib.request.Request(host() + "/api/create", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}, method="POST")
    open_local(req, timeout=600).read()


# ---------------------------------------------------------------- where AI models are kept (pick a drive)
def models_dir():
    """The folder Ollama keeps models in: OLLAMA_MODELS if set (here or in your Windows account), else ~/.ollama/models."""
    v = os.environ.get("OLLAMA_MODELS", "")
    if not v and P.WIN:
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
                v = str(winreg.QueryValueEx(k, "OLLAMA_MODELS")[0])
        except OSError:
            v = ""
    return os.path.expandvars(v) if v else os.path.join(os.path.expanduser("~"), ".ollama", "models")


def free_space(path):
    """Free bytes on the drive that holds path (or would hold it)."""
    import shutil
    p = os.path.abspath(path)
    while p and not os.path.exists(p):
        parent = os.path.dirname(p)
        if parent == p:
            break
        p = parent
    try:
        return shutil.disk_usage(p).free
    except OSError:
        return -1


def drives():
    """[(root, free_bytes, total_bytes)] for the computer's own fixed drives (not USB sticks, DVDs or network drives)."""
    import shutil
    out = []
    if P.WIN:
        import ctypes
        mask = ctypes.windll.kernel32.GetLogicalDrives()
        for i in range(26):
            if mask & (1 << i):
                root = f"{chr(65 + i)}:\\"
                if ctypes.windll.kernel32.GetDriveTypeW(root) == 3:      # DRIVE_FIXED
                    try:
                        u = shutil.disk_usage(root)
                        out.append((root, u.free, u.total))
                    except OSError:
                        pass
    else:
        u = shutil.disk_usage(os.path.expanduser("~"))
        out.append((os.path.expanduser("~"), u.free, u.total))
    return out


def folder_size(path):
    total = 0
    for dp, _, fs in os.walk(path):
        for f in fs:
            try:
                total += os.path.getsize(os.path.join(dp, f))
            except OSError:
                pass
    return total


def stop_ollama():
    if P.WIN:
        for im in ("ollama app.exe", "ollama.exe", "llama-server.exe", "ollama_llama_server.exe"):
            try:
                P.run_hidden(["taskkill", "/IM", im, "/F"], capture_output=True, timeout=10)
            except Exception:
                pass
    else:
        try:
            P.run_hidden(["pkill", "-f", "ollama serve"], capture_output=True, timeout=10)
        except Exception:
            pass
    import time
    time.sleep(1)


def _save_env(name, value):
    os.environ[name] = value
    if not P.WIN:
        return
    import ctypes
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, name, 0, winreg.REG_SZ, value)
    # tell Windows (and Ollama's tray app) the setting changed
    ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "Environment", 0x0002, 3000, None)


def move_models(new_dir, progress=lambda done, total, msg: None):
    """Keep AI models in new_dir from now on: stops Ollama, moves the models already downloaded (one file at a time, so
    a nearly full drive is fine), points Ollama at the new folder for good, and starts it again. Returns a message."""
    import shutil
    old = os.path.abspath(models_dir())
    new = os.path.abspath(new_dir)
    if os.path.normcase(old) == os.path.normcase(new):
        return f"AI models are already kept in {new}."
    os.makedirs(new, exist_ok=True)
    files = []
    if os.path.isdir(old):
        for dp, _, fs in os.walk(old):
            files += [os.path.join(dp, f) for f in fs]
    total = sum(os.path.getsize(f) for f in files if os.path.exists(f))
    if total and free_space(new) < total + 200 * 1024 ** 2:
        return f"Not enough room there: your models need {total / 1024 ** 3:.1f} GB."
    progress(0, total or 1, "Stopping Ollama...")
    stop_ollama()
    done = 0
    for f in files:
        rel = os.path.relpath(f, old)
        dst = os.path.join(new, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        size = os.path.getsize(f)
        progress(done, total, f"Moving {rel} ...")
        shutil.move(f, dst)
        done += size
    progress(total, total or 1, "Pointing Ollama at the new folder...")
    _save_env("OLLAMA_MODELS", new)
    try:      # remember it was ARMSTRONG that set this, so the uninstaller can tidy up
        rec_path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "install-record.json")
        rec = json.loads(open(rec_path, encoding="utf-8").read()) if os.path.exists(rec_path) else {}
        rec["models_env_by_armstrong"] = True
        open(rec_path, "w", encoding="utf-8").write(json.dumps(rec, indent=2))
    except Exception:
        pass
    for dp, ds, fs in sorted(os.walk(old), key=lambda x: -len(x[0])):     # remove the now-empty old folders
        try:
            os.rmdir(dp)
        except OSError:
            pass
    started = start_ollama(60)
    moved = f"Moved {done / 1024 ** 3:.1f} GB of models. " if done else ""
    return moved + f"AI models are now kept in {new}." + ("" if started else " Open Ollama from the Start menu to finish.")


def pick_folder(title="Choose a folder", start=""):
    """Open the system's folder picker. Returns the chosen folder, or None (cancelled, or no picker available)."""
    import shutil
    try:
        if P.WIN:
            q = lambda x: str(x).replace("'", "''")
            ps = ("Add-Type -AssemblyName System.Windows.Forms; $d=New-Object System.Windows.Forms.FolderBrowserDialog; "
                  f"$d.Description='{q(title)}'; $d.ShowNewFolderButton=$true; "
                  f"if(Test-Path -LiteralPath '{q(start)}'){{$d.SelectedPath='{q(start)}'}}; "
                  "$o=New-Object System.Windows.Forms.Form -Property @{TopMost=$true}; "
                  "if($d.ShowDialog($o) -eq [System.Windows.Forms.DialogResult]::OK){[Console]::OutputEncoding=[Text.Encoding]::UTF8; Write-Output $d.SelectedPath}")
            r = P.run_hidden(["powershell", "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-Command", ps],
                             capture_output=True, text=True, encoding="utf-8", timeout=600)
        elif shutil.which("zenity"):
            r = P.run_hidden(["zenity", "--file-selection", "--directory", f"--title={title}"], capture_output=True, text=True, timeout=600)
        elif shutil.which("kdialog"):
            r = P.run_hidden(["kdialog", "--getexistingdirectory", start or os.path.expanduser("~"), "--title", title], capture_output=True, text=True, timeout=600)
        else:
            return None
        out = (r.stdout or "").strip().splitlines()
        return out[-1].strip() if out else None
    except Exception:
        return None


def models_target(folder):
    """Where models go if you pick this folder: the folder itself if it's empty, already a models folder, or called
    'AI models'; otherwise an 'AI models' folder inside it, so models never get mixed in with your own files."""
    f = os.path.abspath(os.path.expanduser(os.path.expandvars(folder.strip().strip('"'))))
    if os.path.basename(f).lower() == "ai models" or os.path.isdir(os.path.join(f, "manifests")) or os.path.isdir(os.path.join(f, "blobs")):
        return f
    if os.path.isdir(f) and os.listdir(f):
        return os.path.join(f, "AI models")
    return f


def writable(folder):
    """Can this account create files there? (Program Files and the like usually say no.)"""
    try:
        os.makedirs(folder, exist_ok=True)
        t = os.path.join(folder, ".armstrong-write-test")
        with open(t, "w") as fh:
            fh.write("ok")
        os.remove(t)
        return True
    except OSError:
        return False


# ---------------------------------------------------------------- your own names for models
def display_name(tag):
    """The name you gave a model in Settings, or its real name."""
    from armstrong.core import store
    names = store.get("model_names", []) or []
    return next((x["name"] for x in names if isinstance(x, dict) and x.get("tag") == tag and x.get("name")), tag or "")


def set_display_name(tag, name):
    from armstrong.core import store
    names = [x for x in (store.get("model_names", []) or []) if isinstance(x, dict) and x.get("tag") != tag]
    if name.strip():
        names.append({"tag": tag, "name": name.strip()[:30]})
    store.save({"model_names": names})       # a list, so removing a name really removes it


def stray_models():
    """Models Ollama can't see: downloaded into its old default folder before the models folder was changed.
    Returns [(folder, bytes)]."""
    cur = os.path.normcase(os.path.abspath(models_dir()))
    out = []
    for d in {os.path.join(os.path.expanduser("~"), ".ollama", "models")}:
        if os.path.normcase(os.path.abspath(d)) != cur and os.path.isdir(os.path.join(d, "manifests")):
            size = folder_size(d)
            if size > 50 * 1024 ** 2:          # an actual model, not just leftovers
                out.append((d, size))
    return out


def bring_models_from(src, progress=lambda done, total, msg: None):
    """Move models from another folder into the current one (keeping anything already there), then restart Ollama."""
    import shutil
    dst = os.path.abspath(models_dir())
    files = [os.path.join(dp, f) for dp, _, fs in os.walk(src) for f in fs]
    total = sum(os.path.getsize(f) for f in files if os.path.exists(f))
    if free_space(dst) < total + 200 * 1024 ** 2:
        return f"Not enough room in {dst}: those models need {total / 1024 ** 3:.1f} GB."
    progress(0, total or 1, "Stopping Ollama...")
    stop_ollama()
    done = 0
    for f in files:
        rel = os.path.relpath(f, src)
        target = os.path.join(dst, rel)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        size = os.path.getsize(f)
        progress(done, total, f"Moving {rel} ...")
        if os.path.exists(target) and os.path.getsize(target) == size:
            os.remove(f)                        # the same piece is already there (model parts are named by their contents)
        else:
            shutil.move(f, target)
        done += size
    for dp, _, _ in sorted(os.walk(src), key=lambda x: -len(x[0])):
        try:
            os.rmdir(dp)
        except OSError:
            pass
    started = start_ollama()
    return f"Moved {done / 1024 ** 3:.1f} GB of models into {dst}." + ("" if started else " " + start_problem_text())
