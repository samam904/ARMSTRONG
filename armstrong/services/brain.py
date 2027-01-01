"""ARMSTRONG's own AI engine: llama.cpp's llama-server, run by ARMSTRONG itself (no Ollama).

Two models, the way PewDiePie's Ajax does it:
  quick  a tiny model (Qwen3.5 0.8B) that stays loaded and answers simple things almost instantly
  main   a bigger model (Qwen3.5 9B) for tools, reasoning and anything hard
Both run on this computer only: each server listens on 127.0.0.1 with a fresh random key, so no other device, program
or web page can use them. Nothing here sends your conversations anywhere.

Files live in brain_dir() (Windows: %LOCALAPPDATA%\\ARMSTRONG\\brain, since models are big and shouldn't roam):
  runtime/<tag>-<backend>/   llama.cpp's programs, downloaded from its official GitHub releases and checked by SHA-256
  models/                    GGUF model files (downloaded from Hugging Face and checked, or made by the training kit)
  servers.json               which servers are running, so the terminal and desktop apps share them instead of
                             loading the models twice
  logs/                      each server's own log (no conversations are logged)
Standard library only.
"""
import hashlib
import io
import json
import os
import re
import secrets
import shutil
import socket
import struct
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

from armstrong.core import platform as P
from armstrong.core import store

# Recent releases, not GitHub's "latest release": llama.cpp publishes its numbered builds (b1234) as pre-releases, and
# "latest" points at its occasional version releases (v0.6.0), which can come without the Windows files.
RELEASE_API = "https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=30"
HF = "https://huggingface.co"
ROLES = ("quick", "main")

# Where the ready-made uncensored models come from until the training kit makes ARMSTRONG's own. Each list is tried in
# order; the first repository that exists and has a matching file wins. Files are checked against Hugging Face's
# SHA-256. Your copies in Ollama are used first (no download) when llama.cpp can load them.
SOURCES = {
    "main": {
        "label": "Qwen3.5 9B, uncensored (Huihui abliterated)",
        "hf": [("mradermacher/Huihui-Qwen3.5-9B-abliterated-GGUF", r"\.Q4_K_M\.gguf$"),
               ("mradermacher/Huihui-Qwen3.5-9B-abliterated-i1-GGUF", r"i1-Q4_K_M\.gguf$"),
               ("huihui-ai/Huihui-Qwen3.5-9B-abliterated-GGUF", r"Q4_K_M\.gguf$"),
               ("bartowski/huihui-ai_Huihui-Qwen3.5-9B-abliterated-GGUF", r"Q4_K_M\.gguf$")],
        "ollama": ["huihui_ai/qwen3.5-abliterated:9b", "huihui_ai/qwen3.5-abliterated:9b-q4_K_M"],
        "approx_gb": 5.7,
    },
    "quick": {
        "label": "Qwen3.5 0.8B, uncensored (Huihui abliterated)",
        "hf": [("mradermacher/Huihui-Qwen3.5-0.8B-abliterated-GGUF", r"\.Q8_0\.gguf$"),
               ("huihui-ai/Huihui-Qwen3.5-0.8B-abliterated-GGUF", r"Q8_0\.gguf$"),
               ("bartowski/huihui-ai_Huihui-Qwen3.5-0.8B-abliterated-GGUF", r"Q8_0\.gguf$")],
        "ollama": ["huihui_ai/qwen3.5-abliterated:0.8B", "huihui_ai/qwen3.5-abliterated:0.8b", "huihui_ai/qwen3.5-abliterated:0.8B-q8_0"],
        "approx_gb": 0.9,
    },
}
# the stock (not uncensored) Qwen3.5 files, used only if none of the above can be found
FALLBACK_HF = {"main": [("unsloth/Qwen3.5-9B-GGUF", r"Qwen3\.5-9B-Q4_K_M\.gguf$")],
               "quick": [("unsloth/Qwen3.5-0.8B-GGUF", r"Qwen3\.5-0\.8B-Q8_0\.gguf$")]}

HANDOFF = "HANDOFF"

_lock = threading.RLock()
_local = urllib.request.build_opener(urllib.request.ProxyHandler({}))     # 127.0.0.1 must never go through a proxy


class Cancelled(Exception):
    pass


# ----------------------------------------------------------------------------------------------------------- places
def brain_dir() -> Path:
    custom = store.get("brain.dir")
    if custom:
        p = Path(custom)
    elif os.environ.get("ARMSTRONG_HOME"):
        p = Path(os.environ["ARMSTRONG_HOME"]) / "brain"
    elif P.WIN:
        p = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "ARMSTRONG" / "brain"
    else:
        p = store.home() / "brain"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _sub(name) -> Path:
    p = brain_dir() / name
    p.mkdir(parents=True, exist_ok=True)
    return p


def target_for(folder):
    """'D:\\ARMSTRONG' -> D:\\ARMSTRONG\\brain (a folder of its own, so nothing else in there is touched)."""
    p = Path(str(folder).strip().strip('"')).expanduser()
    return p if p.name.lower() == "brain" else p / "brain"


def _tree_size(p: Path):
    total = 0
    for f in p.rglob("*"):
        try:
            if f.is_file():
                total += f.stat().st_size
        except OSError:
            pass
    return total


def move_to(folder, progress=lambda text, pct=None: None):
    """Keep the engine's files (llama.cpp and the models, about 7 GB) in another folder, e.g. on drive D:. Moves what's
    already there (copying across drives), then updates every saved path. Returns a message."""
    if not str(folder).strip():
        return "Type a folder, e.g. engine folder D:\\ARMSTRONG"
    new = target_for(folder)
    old = brain_dir()
    try:
        same = new.resolve() == old.resolve()
    except OSError:
        same = False
    if same:
        return f"The engine's files are already in {old}."
    try:
        new.mkdir(parents=True, exist_ok=True)
        probe = new / ".armstrong-write-test"
        probe.write_text("x")
        probe.unlink()
    except OSError as e:
        return f"Can't use {new}: {e.strerror or e}. Pick a folder you can write to."
    need = sum(_tree_size(old / d) for d in ("runtime", "models") if (old / d).exists())
    free = shutil.disk_usage(new).free
    if need and free < need + (1 << 30):
        return f"Not enough space there: the engine's files need {need / 1e9:.1f} GB and only {free / 1e9:.1f} GB is free."
    stop()
    moved = 0
    for d in ("runtime", "models"):
        src = old / d
        if not src.exists():
            continue
        items = list(src.iterdir())
        for i, item in enumerate(items, 1):
            progress(f"Moving {item.name} to {new}", i * 100 // max(1, len(items)))
            dest = new / d / item.name
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.exists():
                if dest.is_dir():
                    shutil.rmtree(dest)
                else:
                    dest.unlink()
            shutil.move(str(item), str(dest))
            moved += 1
        try:
            src.rmdir()
        except OSError:
            pass

    def remap(p):
        try:
            return str(new / Path(p).relative_to(old))
        except ValueError:
            return p                                  # a file kept somewhere else on purpose: leave it
    with store._lock:
        cfg = _cfg()
        if cfg.get("runtime", {}).get("exe"):
            cfg["runtime"] = dict(cfg["runtime"], exe=remap(cfg["runtime"]["exe"]))
        models = {r: dict(m, path=remap(m["path"])) for r, m in (cfg.get("models") or {}).items() if m.get("path")}
        store.save({"brain": dict(cfg, dir=str(new), models=models)})
    return (f"The engine's files are now kept in {new}" + (f" ({need / 1e9:.1f} GB moved)." if moved else ".")
            + " New downloads go there too.")


def _cfg():
    return dict(store.get("brain", {}) or {})


def _save_cfg(**kw):
    with store._lock:
        cur = _cfg()
        for k, v in kw.items():
            if v is None:
                cur.pop(k, None)
            else:
                cur[k] = v
        store.save({"brain": cur})


# ----------------------------------------------------------------------------------------------------------- network
def _ua():
    from armstrong import VERSION
    return {"User-Agent": f"ARMSTRONG/{VERSION}"}


def _get_json(url, timeout=20):
    req = urllib.request.Request(url, headers={**_ua(), "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _download(url, dest: Path, progress=lambda done, total: None, sha256=None, size=None, cancel=lambda: False):
    """Download to dest (resuming a .part file), checking the SHA-256 if given. Returns the file's SHA-256."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    h = hashlib.sha256()
    have = part.stat().st_size if part.exists() else 0
    if size and have > size:
        part.unlink()
        have = 0
    if have:
        with open(part, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
    headers = dict(_ua())
    if have:
        headers["Range"] = f"bytes={have}-"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=60) as r:
        if have and r.status != 206:           # the server ignored the resume: start again
            have, h = 0, hashlib.sha256()
            mode = "wb"
        else:
            mode = "ab" if have else "wb"
        total = size or ((int(r.headers.get("Content-Length") or 0) + have) if r.headers.get("Content-Length") else 0)
        done, last = have, 0.0
        with open(part, mode) as f:
            while True:
                if cancel():
                    raise Cancelled()
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
                h.update(chunk)
                done += len(chunk)
                if time.time() - last > 0.25:
                    last = time.time()
                    progress(done, total)
    progress(done, total)
    digest = h.hexdigest()
    if size and done != size:
        raise RuntimeError(f"The download of {dest.name} stopped early ({done} of {size} bytes). Try again to carry on.")
    if sha256 and digest.lower() != sha256.lower():
        part.unlink()
        raise RuntimeError(f"{dest.name} didn't match its fingerprint (SHA-256), so it was thrown away. Try again.")
    os.replace(part, dest)
    return digest


def friendly(e):
    from armstrong.services.updater import friendly_error
    if isinstance(e, (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, ValueError, socket.timeout)):
        return friendly_error(e)
    return str(e)


# ----------------------------------------------------------------------------------------------------------- hardware
def gpu_vendor():
    name, vram, _ = P.gpu()
    n = (name or "").lower()
    if not n:
        return None, 0
    if any(w in n for w in ("nvidia", "geforce", "rtx", "gtx", "quadro", "tesla")):
        return "nvidia", vram or 0
    if any(w in n for w in ("amd", "radeon")):
        return "amd", vram or 0
    if any(w in n for w in ("intel", "arc")):
        return "intel", vram or 0
    return "other", vram or 0


# ----------------------------------------------------------------------------------------------------------- runtime
def choose_bundles(release, plat=None, vendor=None):
    """Which llama.cpp release files to try, best first: [(backend, [assets])]. Windows: the CUDA 13 build (with its
    DLL pack) for NVIDIA cards, then CUDA 12, Vulkan (AMD, Intel and NVIDIA) and finally plain CPU."""
    plat = plat or ("win" if P.WIN else "linux")
    assets = [a for a in release.get("assets", []) if a.get("state", "uploaded") == "uploaded"]   # not half-uploaded ones
    byname = {a["name"]: a for a in assets}
    tag = release.get("tag_name", "")

    def find(pattern):
        rx = re.compile(pattern)
        return sorted((a for a in assets if rx.search(a["name"])), key=lambda a: a["name"], reverse=True)

    out = []
    if plat == "win":
        if vendor == "nvidia":
            for major in ("13", "12"):
                for a in find(rf"^llama-.*-bin-win-cuda-{major}\.[0-9.]+-x64\.zip$"):
                    cuda = re.search(r"cuda-([0-9.]+)-x64", a["name"]).group(1)
                    rt = byname.get(f"cudart-llama-bin-win-cuda-{cuda}-x64.zip")
                    out.append((f"cuda-{cuda}", [a] + ([rt] if rt else [])))
                    break
        if vendor in ("nvidia", "amd", "intel", "other"):
            for a in find(r"^llama-.*-bin-win-vulkan-x64\.zip$")[:1]:
                out.append(("vulkan", [a]))
        for a in find(r"^llama-.*-bin-win-cpu-x64\.zip$")[:1]:
            out.append(("cpu", [a]))
    else:
        if vendor in ("nvidia", "amd", "intel", "other"):
            for a in find(r"^llama-.*-bin-ubuntu-vulkan-x64\.(tar\.gz|zip)$")[:1]:
                out.append(("vulkan", [a]))
        for a in find(r"^llama-.*-bin-ubuntu-x64\.(tar\.gz|zip)$")[:1]:
            out.append(("cpu", [a]))
    return tag, out


def pick_release(data, vendor=None, plat=None):
    """From GitHub's list of releases (newest first), the newest one with the best build for this PC: for an NVIDIA
    card on Windows that's a CUDA build with its DLL pack. Failing that, the newest with any build that runs here.
    Returns (release, tag, bundles); bundles is empty if nothing fits."""
    plat = plat or ("win" if P.WIN else "linux")
    rels = [r for r in (data if isinstance(data, list) else [data]) if isinstance(r, dict) and not r.get("draft")]
    want = "cuda" if (vendor == "nvidia" and plat == "win") else ("vulkan" if vendor in ("nvidia", "amd", "intel", "other") else "cpu")
    fallback = None
    for r in rels:
        tag, bundles = choose_bundles(r, plat, vendor)
        if not bundles:
            continue
        fallback = fallback or (r, tag, bundles)
        backend, assets = bundles[0]
        if backend.startswith(want) and (want != "cuda" or len(assets) == 2):
            return r, tag, bundles
    return fallback or (None, "", [])


def _releases():
    try:
        return _get_json(store.get("brain.release_api") or RELEASE_API)
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            raise RuntimeError("GitHub is limiting how often it can be asked right now (this happens a lot on VPNs, "
                               "because many people share the same address). Try again in a few minutes, or switch "
                               "your VPN to another server.") from None
        raise RuntimeError(f"GitHub didn't answer properly ({e.code}). Try again in a few minutes.") from None


def _safe_extract(archive: Path, target: Path):
    target.mkdir(parents=True, exist_ok=True)
    if archive.name.endswith(".zip"):
        with zipfile.ZipFile(archive) as z:
            for n in z.namelist():
                if n.startswith(("/", "\\")) or ".." in Path(n).parts or ":" in n:
                    raise RuntimeError("The llama.cpp download contains unsafe paths, so it wasn't used.")
            z.extractall(target)
    else:
        with tarfile.open(archive) as t:
            root = target.resolve()
            for m in t.getmembers():
                dest = (target / m.name).resolve()
                link_ok = True
                if m.issym() or m.islnk():
                    base = dest.parent if m.issym() else root
                    link_ok = str((base / m.linkname).resolve()).startswith(str(root))
                if not str(dest).startswith(str(root)) or not link_ok or m.isdev():
                    raise RuntimeError("The llama.cpp download contains unsafe paths, so it wasn't used.")
            try:
                t.extractall(target, filter="data")
            except TypeError:                           # Python without extraction filters (checked above)
                t.extractall(target)


def _find_server(folder: Path):
    names = ("llama-server.exe",) if P.WIN else ("llama-server",)
    for n in names:
        hits = sorted(folder.rglob(n), key=lambda p: len(p.parts))
        if hits:
            return hits[0]
    return None


def _run(exe, args, timeout=60):
    kw = {"capture_output": True, "text": True, "timeout": timeout, "cwd": str(Path(exe).parent)}
    if not P.WIN:
        kw["env"] = dict(os.environ, LD_LIBRARY_PATH=str(Path(exe).parent) + os.pathsep + os.environ.get("LD_LIBRARY_PATH", ""))
    r = P.run_hidden([str(exe)] + args, **kw)
    return (r.stdout or "") + (r.stderr or "")


def probe(exe):
    """What this llama-server can do: its version, the devices it sees and which options it has."""
    info = {"version": "", "devices": [], "flags": []}
    out = _run(exe, ["--version"], 30)
    m = re.search(r"version:\s*(\S+)", out)
    info["version"] = m.group(1) if m else out.strip().splitlines()[-1][:60] if out.strip() else ""
    out = _run(exe, ["--list-devices"], 60)
    info["devices"] = [l.strip() for l in out.splitlines() if re.match(r"\s*(CUDA|Vulkan|ROCm|SYCL|Metal|OpenCL)\d+\s*:", l)]
    out = _run(exe, ["--help"], 30)
    info["flags"] = sorted(set(re.findall(r"(?<![\w-])(--[a-z][a-z0-9-]+)", out)))
    return info


def runtime():
    """The installed llama.cpp: {tag, backend, exe, version, devices, flags} or None."""
    rt = _cfg().get("runtime") or {}
    exe = Path(rt.get("exe", "")) if rt.get("exe") else None
    if exe and exe.exists():
        return dict(rt, exe=str(exe))
    return None


def install_runtime(progress=lambda text, pct=None: None, cancel=lambda: False, release=None):
    """Download llama.cpp from its official GitHub releases, check it, and keep the fastest build that works here."""
    vendor, _ = gpu_vendor()
    if release is None:
        progress("Finding the newest llama.cpp...", None)
        release = _releases()
    _, tag, bundles = pick_release(release, vendor=vendor)
    if not bundles:
        raise RuntimeError("Couldn't find a llama.cpp build for this computer in llama.cpp's recent releases.")
    root = _sub("runtime")
    problems = []
    for backend, assets in bundles:
        folder = root / f"{tag}-{backend}"
        ok_marker = folder / ".armstrong-ok"
        try:
            if not ok_marker.exists():
                shutil.rmtree(folder, ignore_errors=True)
                tmp = Path(tempfile.mkdtemp(prefix="dl-", dir=root))
                try:
                    for a in assets:
                        digest = (a.get("digest") or "").split("sha256:")[-1] or None
                        name = a["name"]
                        dest = tmp / name
                        _download(a["browser_download_url"], dest,
                                  lambda d, t, n=name: progress(f"Downloading {n}", (d * 100 // t) if t else None),
                                  sha256=digest, size=a.get("size"), cancel=cancel)
                        _safe_extract(dest, folder)
                finally:
                    shutil.rmtree(tmp, ignore_errors=True)
            exe = _find_server(folder)
            if not exe:
                raise RuntimeError("llama-server wasn't in the download")
            if not P.WIN:
                for f in exe.parent.iterdir():
                    if f.is_file() and f.name.startswith("llama-"):
                        f.chmod(f.stat().st_mode | 0o755)
            progress(f"Checking llama.cpp ({backend})...", None)
            info = probe(exe)
            if backend != "cpu" and not info["devices"]:
                raise RuntimeError(f"the {backend} build can't see your graphics card (an older graphics driver can cause this)")
            ok_marker.write_text(tag)
            _save_cfg(runtime={"tag": tag, "backend": backend, "exe": str(exe), **info})
            for old in root.iterdir():                  # keep only the build in use
                if old.is_dir() and old != folder and not old.name.startswith("dl-"):
                    shutil.rmtree(old, ignore_errors=True)
            where = ", ".join(info["devices"]) or "the processor"
            return f"llama.cpp {tag} ({backend}) is ready and uses {where}."
        except Cancelled:
            raise
        except Exception as e:
            problems.append(f"{backend}: {friendly(e)}")
            shutil.rmtree(folder, ignore_errors=True)
    raise RuntimeError("llama.cpp couldn't be set up. " + " | ".join(problems))


# ----------------------------------------------------------------------------------------------------------- models
def gguf_meta(path, want=None):
    """Read a GGUF file's settings (not its weights). want: a set of keys to stop at once found."""
    out = {}
    with open(path, "rb") as raw:
        f = io.BufferedReader(raw, 1 << 20)
        if f.read(4) != b"GGUF":
            raise ValueError("not a GGUF model file")
        version, = struct.unpack("<I", f.read(4))
        if version < 2:
            raise ValueError("this GGUF file is too old")
        _, n_kv = struct.unpack("<QQ", f.read(16))
        sizes = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}
        fmt = {0: "<B", 1: "<b", 2: "<H", 3: "<h", 4: "<I", 5: "<i", 6: "<f", 7: "<?", 10: "<Q", 11: "<q", 12: "<d"}

        def rstr():
            n, = struct.unpack("<Q", f.read(8))
            return f.read(n).decode("utf-8", "replace")

        def rval(t):
            if t == 8:
                return rstr()
            if t == 9:
                it, cnt = struct.unpack("<IQ", f.read(12))
                if it == 8:
                    items = []
                    for i in range(cnt):
                        n, = struct.unpack("<Q", f.read(8))
                        if i < 16:
                            items.append(f.read(n).decode("utf-8", "replace"))
                        else:
                            f.seek(n, 1)
                    return {"array": "string", "count": cnt, "head": items}
                if it in sizes:
                    if cnt <= 64:
                        return [struct.unpack(fmt[it], f.read(sizes[it]))[0] for _ in range(cnt)]
                    f.seek(sizes[it] * cnt, 1)
                    return {"array": it, "count": cnt}
                raise ValueError("unsupported GGUF array")
            return struct.unpack(fmt[t], f.read(sizes[t]))[0]

        for _ in range(n_kv):
            key = rstr()
            t, = struct.unpack("<I", f.read(4))
            out[key] = rval(t)
            if want and want.issubset(out):
                break
    return out


def describe_model(path):
    """{arch, name, mtp (layers of built-in guess-ahead), context} from a model file."""
    m = gguf_meta(path)
    arch = m.get("general.architecture", "")
    return {"arch": arch, "name": m.get("general.name", ""), "mtp": int(m.get(f"{arch}.nextn_predict_layers", 0) or 0),
            "context": int(m.get(f"{arch}.context_length", 0) or 0), "template": bool(m.get("tokenizer.chat_template"))}


def model(role):
    """{path, name, source} for 'quick' or 'main' if its file is here, else None."""
    info = (_cfg().get("models") or {}).get(role) or {}
    p = info.get("path")
    if p and Path(p).exists():
        return info
    return None


def set_model(role, path, name="", source="", sha256=""):
    if role not in ROLES:
        raise ValueError(role)
    path = str(Path(path))
    gguf_meta(path, {"general.architecture"})          # a real model file, or this raises
    with store._lock:
        cfg = _cfg()
        models = dict(cfg.get("models") or {})
        models[role] = {"path": path, "name": name or Path(path).stem, "source": source, "sha256": sha256}
        _save_cfg(models=models)
    stop(role)                                          # the next message starts it with the new model
    return models[role]


def resolve_hf(candidates):
    """First (repo, file, size, sha256) that exists on Hugging Face."""
    problems = []
    for repo, pattern in candidates:
        try:
            tree = _get_json(f"{HF}/api/models/{repo}/tree/main?recursive=true")
        except urllib.error.HTTPError as e:
            problems.append(f"{repo}: {e.code}")
            continue
        rx = re.compile(pattern, re.I)
        files = [t for t in tree if t.get("type") == "file" and rx.search(t.get("path", "")) and "mmproj" not in t["path"].lower()]
        if files:
            t = sorted(files, key=lambda t: len(t["path"]))[0]
            lfs = t.get("lfs") or {}
            return repo, t["path"], int(lfs.get("size") or t.get("size") or 0), lfs.get("oid") or lfs.get("sha256")
    raise RuntimeError("none of the model's download pages were found (" + ", ".join(problems) + ")")


def ollama_models_dir():
    env = os.environ.get("OLLAMA_MODELS")
    if env:
        return Path(env)
    try:
        from armstrong.services import models as M
        d = M.models_dir()
        if d:
            return Path(d)
    except Exception:
        pass
    return Path.home() / ".ollama" / "models"


def from_ollama(names):
    """Path of the model file Ollama already has for one of these names (no download), or None."""
    base = ollama_models_dir()
    for full in names:
        name, _, tag = full.partition(":")
        ns, _, repo = name.rpartition("/")
        for host in ("registry.ollama.ai",):
            man = base / "manifests" / host / (ns or "library") / repo / (tag or "latest")
            try:
                data = json.loads(man.read_text())
            except (OSError, ValueError):
                continue
            for layer in data.get("layers", []):
                if layer.get("mediaType") == "application/vnd.ollama.image.model":
                    blob = base / "blobs" / layer["digest"].replace(":", "-")
                    try:
                        with open(blob, "rb") as f:
                            if f.read(4) == b"GGUF":
                                return blob, full
                    except OSError:
                        pass
    return None


def get_model(role, progress=lambda text, pct=None: None, cancel=lambda: False, allow_stock=True):
    """Make sure a model file exists for this role: reuse Ollama's copy if llama.cpp can load it, otherwise download it
    from Hugging Face and check its SHA-256."""
    src = SOURCES[role]
    if model(role):
        return model(role)
    hit = from_ollama(src["ollama"])
    if hit:
        blob, tag = hit
        progress(f"Trying the copy of {tag} you already have in Ollama...", None)
        if test_load(blob):
            own = _sub("models") / f"ollama__{tag.replace('/', '_').replace(':', '_')}.gguf"
            if not own.exists():
                try:
                    os.link(blob, own)              # same drive: a second name for the same file, no extra space
                except OSError:
                    progress(f"Copying {tag} from Ollama...", None)
                    shutil.copyfile(blob, own)      # another drive: a real copy
            # either way, removing the model from Ollama later doesn't take it away from ARMSTRONG
            return set_model(role, own, name=src["label"], source=f"ollama:{tag}")
    progress(f"Finding {src['label']}...", None)
    try:
        repo, file, size, sha = resolve_hf(src["hf"])
        label = src["label"]
    except RuntimeError:
        if not allow_stock:
            raise
        repo, file, size, sha = resolve_hf(FALLBACK_HF[role])
        label = f"Qwen3.5 {'9B' if role == 'main' else '0.8B'} (standard, not uncensored)"
    dest = _sub("models") / f"{repo.replace('/', '__')}__{Path(file).name}"
    if not (dest.exists() and size and dest.stat().st_size == size):
        url = f"{HF}/{repo}/resolve/main/{urllib.parse.quote(file)}"
        digest = _download(url, dest, lambda d, t: progress(f"Downloading {label} ({(t or size) / 1e9:.1f} GB)",
                                                             (d * 100 // (t or size)) if (t or size) else None),
                           sha256=sha, size=size or None, cancel=cancel)
    else:
        digest = sha or ""
    return set_model(role, dest, name=label, source=f"hf:{repo}/{file}", sha256=digest)


# ----------------------------------------------------------------------------------------------------------- servers
def _servers_file():
    return brain_dir() / "servers.json"


def _read_servers():
    try:
        return json.loads(_servers_file().read_text())
    except (OSError, ValueError):
        return {}


def _write_servers(data):
    store.write_private(_servers_file(), json.dumps(data, indent=1))


class _FileLock:
    """Stops the terminal and desktop apps from starting the same server at the same moment."""

    def __init__(self, name="servers.lock", stale=90):
        self.p, self.stale = brain_dir() / name, stale

    def __enter__(self):
        end = time.time() + 120
        while True:
            try:
                fd = os.open(self.p, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, str(os.getpid()).encode())
                os.close(fd)
                return self
            except FileExistsError:
                try:
                    if time.time() - self.p.stat().st_mtime > self.stale:
                        self.p.unlink()
                        continue
                except OSError:
                    continue
                if time.time() > end:
                    raise RuntimeError("the AI engine is busy starting in another ARMSTRONG window")
                time.sleep(0.2)

    def __exit__(self, *a):
        try:
            self.p.unlink()
        except OSError:
            pass


def pid_alive(pid):
    if not pid:
        return False
    if P.WIN:
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, int(pid))          # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return bool(ok) and code.value == 259               # STILL_ACTIVE
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:                                                    # a finished child we haven't collected yet
        with open(f"/proc/{int(pid)}/stat") as f:
            return f.read().split(") ")[-1][:1] != "Z"
    except OSError:
        return True


def _kill(pid):
    if not pid_alive(pid):
        return
    if P.WIN:
        P.run_hidden(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=15)
        return
    import signal
    try:
        os.kill(int(pid), signal.SIGTERM)
        for _ in range(30):
            if not pid_alive(pid):
                return
            time.sleep(0.1)
        os.kill(int(pid), signal.SIGKILL)
    except OSError:
        pass


def _free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _seconds(keep_alive):
    """Ollama-style keep_alive ('30m', '1m', '2h', '-1', 0) -> seconds before the main model is unloaded, or None."""
    s = str(keep_alive if keep_alive is not None else "30m").strip().lower()
    if s in ("-1", "forever", "never", ""):
        return None
    m = re.fullmatch(r"(\d+)\s*([smh]?)", s)
    if not m:
        return None
    n = int(m.group(1)) * {"": 1, "s": 1, "m": 60, "h": 3600}[m.group(2)]
    return max(30, n) if n else None


def context_for(role):
    c = _cfg()
    if c.get(f"ctx_{role}"):
        return int(c[f"ctx_{role}"])
    if store.get("num_ctx"):
        return int(store.get("num_ctx"))
    _, vram = gpu_vendor()
    if role == "quick":
        return 8192
    return 16384 if vram >= 12 else 8192


def build_args(role, port, key, path, rt, speedup=True):
    flags = set(rt.get("flags") or [])
    has = lambda f: not flags or f in flags            # unknown build: assume the standard options
    gpu = rt.get("backend", "cpu") != "cpu"
    args = ["-m", str(path), "--host", "127.0.0.1", "--port", str(port), "--api-key", key, "--alias", role,
            "-c", str(context_for(role)), "-np", "1"]
    if has("--jinja"):
        args.append("--jinja")
    if gpu:
        args += ["-ngl", "all" if role == "quick" else "auto"]
        if has("--flash-attn"):
            args += ["-fa", "on"]
        if has("--cache-type-k"):
            args += ["--cache-type-k", "q8_0", "--cache-type-v", "q8_0"]
    else:
        args += ["-ngl", "0"]
    if has("--cache-ram"):
        args += ["--cache-ram", "256" if role == "quick" else "1024"]
    if has("--no-webui"):
        args.append("--no-webui")
    if has("--no-slots"):
        args.append("--no-slots")
    if has("--no-mmproj"):
        args.append("--no-mmproj")
    if role == "main":
        idle = _seconds(store.get("keep_alive", "30m"))
        if idle and has("--sleep-idle-seconds"):
            args += ["--sleep-idle-seconds", str(idle)]
        if speedup and _cfg().get("speedup", True) and has("--spec-type"):
            try:
                if describe_model(path)["mtp"] > 0:
                    args += ["--spec-type", "draft-mtp"]
            except (OSError, ValueError):
                pass
    return args


def _health(port, timeout=2):
    try:
        with _local.open(f"http://127.0.0.1:{port}/health", timeout=timeout) as r:
            return json.loads(r.read() or b"{}").get("status") == "ok"
    except urllib.error.HTTPError as e:
        return False if e.code == 503 else None             # 503 = still loading the model
    except Exception:
        return None


def _owned(rec):
    """Is this record's server still running and really ours (right key, right model)?"""
    if not rec or not pid_alive(rec.get("pid")):
        return False
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{rec['port']}/v1/models", headers={"Authorization": f"Bearer {rec['key']}"})
        with _local.open(req, timeout=3) as r:
            data = json.loads(r.read())
        ids = [m.get("id") for m in data.get("data", [])] + [m.get("name") for m in data.get("models", [])]
        return rec.get("role") in ids
    except Exception:
        return False


def _log_tail(role, n=25):
    try:
        lines = (_sub("logs") / f"{role}.log").read_text(errors="replace").splitlines()
        return "\n".join(lines[-n:])
    except OSError:
        return ""


def explain_start_failure(tail):
    t = tail.lower()
    if "out of memory" in t or "failed to allocate" in t or "cudamalloc failed" in t:
        return "there isn't enough graphics memory free (close games or other AI apps, or turn on gaming mode)"
    if "unknown model architecture" in t or "unknown architecture" in t:
        return "this llama.cpp is too old for the model (Settings > AI model > UPDATE THE ENGINE)"
    if "invalid argument" in t or "unknown argument" in t or "error: invalid" in t:
        return "this llama.cpp didn't accept ARMSTRONG's settings (Settings > AI model > UPDATE THE ENGINE)"
    if "failed to load model" in t or "error loading model" in t:
        return "the model file couldn't be loaded (it may be damaged: SET UP again to replace it)"
    return "it stopped while starting (details in the engine log)"


_leased = [False]


def _ensure_lease():
    """The first time this ARMSTRONG window uses the engine, note it (and let go when it closes)."""
    if not _leased[0]:
        _leased[0] = True
        import atexit
        acquire()
        atexit.register(release)


def start(role, wait=True, timeout=240):
    """Start (or reuse) the server for a role. Returns its record {role, pid, port, key, model}."""
    rec = _start(role, wait, timeout)
    _ensure_lease()
    return rec


def _start(role, wait, timeout):
    rt = runtime()
    if not rt:
        raise RuntimeError("ARMSTRONG's own engine isn't set up yet (Settings > AI model > SET UP).")
    m = model(role)
    if not m:
        raise RuntimeError(f"The {'small' if role == 'quick' else 'main'} model isn't downloaded yet (Settings > AI model > SET UP).")
    with _lock, _FileLock():
        data = _read_servers()
        rec = data.get(role)
        if rec and rec.get("model") == m["path"] and rec.get("exe") == rt["exe"] and _owned(rec):
            return rec
        if rec:
            _kill(rec.get("pid"))
        last = ""
        for speedup in (True, False):
            port, key = _free_port(), secrets.token_urlsafe(24)
            args = build_args(role, port, key, m["path"], rt, speedup)
            log = open(_sub("logs") / f"{role}.log", "wb")
            kw = {"stdout": log, "stderr": subprocess.STDOUT, "stdin": subprocess.DEVNULL, "cwd": str(Path(rt["exe"]).parent)}
            if P.WIN:
                kw["creationflags"] = P.NO_WINDOW | 0x00000200   # no console window; Ctrl+C in ARMSTRONG doesn't reach it
            else:
                kw["start_new_session"] = True
                kw["env"] = dict(os.environ, LD_LIBRARY_PATH=str(Path(rt["exe"]).parent) + os.pathsep + os.environ.get("LD_LIBRARY_PATH", ""))
            proc = subprocess.Popen([rt["exe"]] + args, **kw)
            log.close()
            rec = {"role": role, "pid": proc.pid, "port": port, "key": key, "model": m["path"], "exe": rt["exe"],
                   "speedup": "--spec-type" in args, "started": time.time()}
            data[role] = rec
            _write_servers(data)
            if not wait:
                return rec
            end = time.time() + timeout
            while time.time() < end:
                if proc.poll() is not None:
                    break
                if _health(port):
                    return rec
                time.sleep(0.15)
            else:
                _kill(proc.pid)
                raise RuntimeError(f"The {role} model took too long to load.")
            last = _log_tail(role)
            data.pop(role, None)
            _write_servers(data)
            if not rec["speedup"]:
                break                                   # no speed-up to drop: it's a real failure
        raise RuntimeError(f"The {'small' if role == 'quick' else 'main'} model couldn't start: {explain_start_failure(last)}.")


def running(role):
    rec = _read_servers().get(role)
    return rec if rec and pid_alive(rec.get("pid")) else None


def stop(role=None):
    with _lock:
        data = _read_servers()
        for r in ([role] if role else list(ROLES)):
            rec = data.pop(r, None)
            if rec:
                _kill(rec.get("pid"))
        _write_servers(data)


# Leases: each ARMSTRONG window that uses the engine adds its process id; the last one to close stops the servers,
# so closing ARMSTRONG frees the graphics memory for games.
def acquire():
    with _lock:
        data = _read_servers()
        leases = [p for p in data.get("leases", []) if pid_alive(p) and p != os.getpid()]
        data["leases"] = leases + [os.getpid()]
        _write_servers(data)


def release():
    with _lock:
        data = _read_servers()
        leases = [p for p in data.get("leases", []) if pid_alive(p) and p != os.getpid()]
        data["leases"] = leases
        _write_servers(data)
    if not leases:
        stop()


# ----------------------------------------------------------------------------------------------------------- state
def active():
    """Is ARMSTRONG using its own engine (instead of Ollama)?"""
    return store.get("engine") == "native" and bool(runtime()) and bool(model("main"))


def quick_on():
    return active() and bool(model("quick")) and _cfg().get("quick_replies", True)


def use(engine):
    if engine not in ("native", "ollama"):
        raise ValueError(engine)
    if engine == "native" and not (runtime() and model("main")):
        return "ARMSTRONG's own engine isn't set up yet: use SET UP first."
    store.save({"engine": engine})
    if engine == "ollama":
        stop()
        return "Using Ollama for the AI."
    return "Using ARMSTRONG's own engine for the AI (no Ollama)."


def status():
    rt, c = runtime(), _cfg()
    out = {"active": active(), "engine": store.get("engine") or "ollama", "runtime": None, "models": {}, "running": {},
           "quick_replies": c.get("quick_replies", True), "speedup": c.get("speedup", True), "dir": str(brain_dir())}
    if rt:
        out["runtime"] = {"tag": rt.get("tag"), "backend": rt.get("backend"), "devices": rt.get("devices", []), "version": rt.get("version")}
    for r in ROLES:
        m = model(r)
        if m:
            try:
                size = Path(m["path"]).stat().st_size / 1e9
            except OSError:
                size = 0
            out["models"][r] = {"name": m.get("name"), "path": m["path"], "gb": round(size, 1), "source": m.get("source", "")}
        rec = running(r)
        if rec:
            out["running"][r] = {"port": rec["port"], "speedup": rec.get("speedup", False)}
    return out


def status_text():
    s = status()
    if not s["runtime"]:
        return "ARMSTRONG's own engine isn't set up yet: press SET UP here, or type 'engine setup' in the chat."
    rt = s["runtime"]
    own = f"ARMSTRONG's own (llama.cpp {rt['tag']}, {rt['backend']})"
    lines = ["Engine: " + (own if s["active"] else "Ollama" + (" (ARMSTRONG's own engine is set up too: 'engine native' switches)" if s["models"].get("main") else ""))]
    for r, label in (("quick", "Quick replies"), ("main", "Main model")):
        m = s["models"].get(r)
        run = s["running"].get(r)
        lines.append(f"{label}: " + (f"{m['name']} ({m['gb']} GB){', loaded' if run else ''}{' + speed-up' if run and run['speedup'] else ''}" if m else "not downloaded"))
    if not s["quick_replies"]:
        lines.append("Quick replies are switched off.")
    lines.append(f"Files: {s['dir']}")
    return "\n".join(lines)


def test_load(path, timeout=120):
    """Can this llama.cpp load the file? (used before trusting a model from Ollama)"""
    rt = runtime()
    if not rt:
        return False
    port, key = _free_port(), secrets.token_urlsafe(16)
    args = ["-m", str(path), "--host", "127.0.0.1", "--port", str(port), "--api-key", key, "-c", "512", "-np", "1",
            "-ngl", "0" if rt.get("backend") == "cpu" else "auto"]
    if "--no-webui" in (rt.get("flags") or []):
        args.append("--no-webui")
    kw = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "stdin": subprocess.DEVNULL, "cwd": str(Path(rt["exe"]).parent)}
    if P.WIN:
        kw["creationflags"] = P.NO_WINDOW
    proc = subprocess.Popen([rt["exe"]] + args, **kw)
    try:
        end = time.time() + timeout
        while time.time() < end and proc.poll() is None:
            if _health(port):
                return True
            time.sleep(0.2)
        return False
    finally:
        _kill(proc.pid)


def setup(progress=lambda text, pct=None: None, cancel=lambda: False, roles=ROLES):
    """Everything in one go: llama.cpp, the small and main models, a test start, then switch ARMSTRONG over."""
    if not runtime():
        install_runtime(progress, cancel)
    for role in roles:
        get_model(role, progress, cancel)
    progress("Starting the small model...", None)
    if "quick" in roles:
        start("quick")
    progress("Starting the main model...", None)
    start("main")
    store.save({"engine": "native"})
    return "ARMSTRONG's own engine is ready: " + status_text().split("\n", 1)[-1].replace("\n", "; ")


_setup_lock = threading.Lock()


def run_setup(progress=lambda text, pct=None: None, cancel=lambda: False, update_runtime=False):
    """setup() for the apps: returns (ok, message) in plain words and never raises."""
    if not _setup_lock.acquire(blocking=False):
        return False, "ARMSTRONG's own engine is already being set up (the progress shows in the chat and in Settings > AI model)."
    try:
        if update_runtime:
            stop()
            _save_cfg(runtime=None)              # fetch the newest llama.cpp (the old one is removed once the new one works)
        return True, setup(progress, cancel)
    except Cancelled:
        return False, "Stopped. What was already downloaded is kept, so SET UP carries on where it left off."
    except Exception as e:
        return False, f"ARMSTRONG's own engine couldn't be set up: {friendly(e)} Nothing else changed, and Ollama still works."
    finally:
        _setup_lock.release()


def set_option(name, value):
    if name not in ("quick_replies", "speedup"):
        raise ValueError(name)
    _save_cfg(**{name: bool(value)})
    if name == "speedup":
        stop("main")                             # takes effect when the main model next loads


# ----------------------------------------------------------------------------------------------------------- chatting
def _to_openai(messages):
    """ARMSTRONG keeps history in Ollama's shape; llama-server speaks OpenAI's. Converts tool calls and results."""
    out, pending, n = [], [], 0
    for m in messages:
        role = m.get("role")
        if role == "assistant" and m.get("tool_calls"):
            calls = []
            for c in m["tool_calls"]:
                fn = c.get("function", {})
                args = fn.get("arguments")
                n += 1
                cid = c.get("id") or f"call_{n}"
                calls.append({"id": cid, "type": "function",
                              "function": {"name": fn.get("name", ""), "arguments": args if isinstance(args, str) else json.dumps(args or {})}})
                pending.append((fn.get("name", ""), cid))
            out.append({"role": "assistant", "content": m.get("content") or "", "tool_calls": calls})
        elif role == "tool":
            cid = m.get("tool_call_id")
            if not cid:
                idx = next((i for i, (name, _) in enumerate(pending) if name == m.get("tool_name")), 0 if pending else None)
                cid = pending.pop(idx)[1] if idx is not None else f"call_{n}"
            else:
                pending = [p for p in pending if p[1] != cid]
            out.append({"role": "tool", "tool_call_id": cid, "content": str(m.get("content", ""))})
        else:
            out.append({"role": role, "content": m.get("content", "")})
    return out


def stream_chat(role, messages, on_text, tools=None, cancelled=lambda: False, options=None, on_think=None, think=None):
    """Stream one reply from a role's server. Returns (text, tool_calls) with tool calls in Ollama's shape."""
    rec = start(role)
    opts = dict(options or {})
    body = {"model": role, "messages": _to_openai(messages), "stream": True, "cache_prompt": True,
            "temperature": opts.get("temperature", 0.4),
            "chat_template_kwargs": {"enable_thinking": bool(store.get("think", False) if think is None else think)}}
    if opts.get("num_predict"):
        body["max_tokens"] = int(opts["num_predict"])
    if tools:
        body["tools"] = tools
        if opts.get("tool_choice"):
            body["tool_choice"] = opts["tool_choice"]
    req = urllib.request.Request(f"http://127.0.0.1:{rec['port']}/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {rec['key']}"}, method="POST")
    try:
        r = _local.open(req, timeout=600)
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")
        try:
            detail = json.loads(detail).get("error", {}).get("message", detail)
        except ValueError:
            pass
        raise RuntimeError(f"The AI engine said: {detail[:300]}")
    except (urllib.error.URLError, ConnectionError):
        with _lock:                                     # the server went away (crashed, or closed by another window)
            data = _read_servers()
            data.pop(role, None)
            _write_servers(data)
        rec = start(role)
        return stream_chat(role, messages, on_text, tools, cancelled, options, on_think, think)
    text, calls = "", {}
    with r:
        for raw in r:
            if cancelled():
                break
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            payload = line[5:].strip()
            if payload == "[DONE]":
                break
            try:
                ev = json.loads(payload)
            except ValueError:
                continue
            if ev.get("error"):
                raise RuntimeError(str(ev["error"].get("message") if isinstance(ev["error"], dict) else ev["error"]))
            for ch in ev.get("choices") or []:
                d = ch.get("delta") or {}
                if d.get("reasoning_content") and on_think:
                    on_think(d["reasoning_content"])
                if d.get("content"):
                    text += d["content"]
                    on_text(d["content"])
                for tc in d.get("tool_calls") or []:
                    slot = calls.setdefault(tc.get("index", len(calls)), {"id": "", "name": "", "arguments": ""})
                    if tc.get("id"):
                        slot["id"] = tc["id"]
                    fn = tc.get("function") or {}
                    if fn.get("name"):
                        slot["name"] += fn["name"]
                    if fn.get("arguments"):
                        slot["arguments"] += fn["arguments"]
    out = []
    for i in sorted(calls):
        c = calls[i]
        try:
            args = json.loads(c["arguments"]) if c["arguments"].strip() else {}
        except ValueError:
            args = {}
        out.append({"id": c["id"] or f"call_{i + 1}", "function": {"name": c["name"], "arguments": args}})
    return text, out


def quick_reply(messages, on_text, cancelled=lambda: False, options=None):
    """Let the small model answer. It streams straight through unless it starts with HANDOFF, which means 'give this
    to the main model': then nothing is shown and None is returned."""
    held, decided, handed = [], [False], [False]

    def sink(piece):
        if decided[0]:
            if not handed[0]:
                on_text(piece)
            return
        held.append(piece)
        so_far = "".join(held).lstrip()
        if so_far.upper().startswith(HANDOFF):
            decided[0] = handed[0] = True
        elif len(so_far) >= len(HANDOFF) or not HANDOFF.startswith(so_far.upper()[:len(HANDOFF)]):
            decided[0] = True
            on_text("".join(held))

    stop_early = lambda: cancelled() or handed[0]
    text, _ = stream_chat("quick", messages, sink, None, stop_early, {"temperature": 0.3, "num_predict": 300, **(options or {})}, think=False)
    if handed[0]:
        return None
    if not decided[0] and held:
        so_far = "".join(held).strip()
        if so_far.upper().startswith(HANDOFF[:max(1, len(so_far))]) and len(so_far) < len(HANDOFF):
            return None                                 # it only got as far as "HAND"
        on_text("".join(held))
    return text
