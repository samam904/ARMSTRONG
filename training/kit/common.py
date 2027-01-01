"""Shared parts of ARMSTRONG's model training kit: settings, folders, memory checks, the local llama.cpp servers and
Hugging Face downloads. Every step imports this first, so all big files and caches go to the work folder (D: by default
from setup), never quietly onto C:."""
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent            # the training folder
CONFIG = KIT / "config.json"
WIN = sys.platform == "win32"


# ------------------------------------------------------------------------------------------------------ settings
def config():
    return json.loads(CONFIG.read_text(encoding="utf-8"))


def save_config(cfg):
    CONFIG.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")


def work_dir() -> Path:
    w = os.environ.get("ARMSTRONG_TRAIN_DIR") or config().get("work_dir")
    wd = KIT / "work-dir.txt"                          # written by STEP 1 (setup)
    if not w and wd.exists():
        w = wd.read_text(encoding="utf-8-sig").strip()
    if not w:
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
        w = str(Path(base) / "ARMSTRONG" / "training")
    p = Path(w)
    p.mkdir(parents=True, exist_ok=True)
    return p


def sub(*names) -> Path:
    p = work_dir().joinpath(*names)
    p.mkdir(parents=True, exist_ok=True)
    return p


def redirect_caches():
    """pip, Hugging Face, PyTorch, Triton and Windows' temp folder all default to C:. Send them to the work folder."""
    c = sub("cache")
    env = {"HF_HOME": c / "huggingface", "HF_HUB_CACHE": c / "huggingface" / "hub", "TORCH_HOME": c / "torch",
           "TRITON_CACHE_DIR": c / "triton", "PIP_CACHE_DIR": c / "pip", "XDG_CACHE_HOME": c, "CUDA_CACHE_PATH": c / "cuda",
           "TORCHINDUCTOR_CACHE_DIR": c / "inductor", "UNSLOTH_CACHE_DIR": c / "unsloth", "TMP": c / "tmp", "TEMP": c / "tmp",
           "TMPDIR": c / "tmp"}
    for k, v in env.items():
        Path(v).mkdir(parents=True, exist_ok=True)
        os.environ[k] = str(v)
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    os.environ.setdefault("DO_NOT_TRACK", "1")
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
    import tempfile
    tempfile.tempdir = str(env["TMP"])


redirect_caches()

_LOG = None


def log(msg, end="\n"):
    global _LOG
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    print(line, end=end, flush=True)
    try:
        if _LOG is None:
            _LOG = open(sub("logs") / "kit.log", "a", encoding="utf-8")
        _LOG.write(line + "\n")
        _LOG.flush()
    except OSError:
        pass


def step_done(name, **info):
    """Remember that a step finished, so RUN ALL can skip it next time and CLEAN UP knows what exists."""
    p = work_dir() / "progress.json"
    try:
        data = json.loads(p.read_text())
    except (OSError, ValueError):
        data = {}
    data[name] = dict(info, finished=time.strftime("%Y-%m-%d %H:%M"))
    p.write_text(json.dumps(data, indent=1))


def done(name):
    try:
        return name in json.loads((work_dir() / "progress.json").read_text())
    except (OSError, ValueError):
        return False


def hms(seconds):
    seconds = int(max(0, seconds))
    h, m = divmod(seconds // 60, 60)
    return f"{h}h {m:02d}m" if h else f"{m}m {seconds % 60:02d}s"


# ------------------------------------------------------------------------------------------------------ this PC
def free_ram_gb():
    if WIN:
        import ctypes

        class MS(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                        ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                        ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                        ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
        m = MS()
        m.dwLength = ctypes.sizeof(MS)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        return m.ullAvailPhys / 1024 ** 3, m.ullTotalPhys / 1024 ** 3
    info = {}
    for line in open("/proc/meminfo"):
        k, v = line.split(":", 1)
        info[k] = int(v.split()[0]) / 1024 ** 2
    return info.get("MemAvailable", 0), info.get("MemTotal", 0)


def gpu():
    """(name, total GB, free GB) of the NVIDIA card, or (None, 0, 0)."""
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,memory.free", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=10,
                             creationflags=0x08000000 if WIN else 0).stdout.strip().splitlines()[0]
        name, total, free = [x.strip() for x in out.split(",")]
        return name, float(total) / 1024, float(free) / 1024
    except Exception:
        return None, 0, 0


def top_memory_apps(n=8):
    """The programs using the most memory right now: [(name, GB)]."""
    usage = {}
    try:
        if WIN:
            out = subprocess.run(["tasklist", "/fo", "csv", "/nh"], capture_output=True, text=True, timeout=20,
                                 creationflags=0x08000000).stdout
            for line in out.splitlines():
                parts = [p.strip('"') for p in re.findall(r'"[^"]*"', line)]
                if len(parts) >= 5:
                    kb = int(re.sub(r"[^\d]", "", parts[4]) or 0)
                    usage[parts[0]] = usage.get(parts[0], 0) + kb / 1024 ** 2
        else:
            out = subprocess.run(["ps", "-eo", "rss,comm"], capture_output=True, text=True, timeout=20).stdout
            for line in out.splitlines()[1:]:
                rss, _, name = line.strip().partition(" ")
                usage[name] = usage.get(name, 0) + int(rss) / 1024 ** 2
    except Exception:
        return []
    return sorted(usage.items(), key=lambda x: -x[1])[:n]


def disk_free_gb(path):
    return shutil.disk_usage(path).free / 1024 ** 3


def ram_advice(need_gb):
    free, total = free_ram_gb()
    lines = [f"Free memory: {free:.1f} of {total:.0f} GB (this step wants about {need_gb:.0f} GB free)."]
    if free < need_gb:
        lines.append("Closing some of these would help:")
        lines += [f"   {name:<32} {gb:5.1f} GB" for name, gb in top_memory_apps() if gb >= 0.3]
    return free, "\n".join(lines)


def keep_awake():
    """Stop Windows going to sleep while a long step runs (the screen can still turn off). Ends with the program."""
    if WIN:
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)    # ES_CONTINUOUS | ES_SYSTEM_REQUIRED


def free_gpu():
    """Unload ARMSTRONG's own engine and any Ollama models, so training has the whole graphics card."""
    try:
        use_armstrong()
        from armstrong.services import brain
        if brain.running("main") or brain.running("quick"):
            brain.stop()
            log("Unloaded ARMSTRONG's AI models for now (they load again next time you chat).")
    except Exception:
        pass
    try:
        out = subprocess.run(["ollama", "ps"], capture_output=True, text=True, timeout=10,
                             creationflags=0x08000000 if WIN else 0).stdout.splitlines()[1:]
        for line in out:
            name = line.split()[0] if line.strip() else ""
            if name:
                subprocess.run(["ollama", "stop", name], capture_output=True, timeout=30, creationflags=0x08000000 if WIN else 0)
                log(f"Unloaded {name} from Ollama for now.")
    except Exception:
        pass


# ------------------------------------------------------------------------------------------------------ ARMSTRONG
def armstrong_dir():
    """The installed ARMSTRONG (its tool list, instructions and llama.cpp are reused, so training matches real use)."""
    for cand in (os.environ.get("ARMSTRONG_APP_DIR"), KIT.parent,
                 Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "ARMSTRONG" if WIN else None):
        if cand and (Path(cand) / "armstrong" / "__init__.py").exists():
            return Path(cand)
    raise SystemExit("Couldn't find ARMSTRONG. Install it first (or set ARMSTRONG_APP_DIR to its folder).")


def use_armstrong():
    d = str(armstrong_dir())
    if d not in sys.path:
        sys.path.insert(0, d)
    import armstrong  # noqa: F401
    try:
        from armstrong.services import brain, router  # noqa: F401
    except ImportError:
        raise SystemExit(f"The ARMSTRONG in {d} is too old for the training kit (it needs 1.4.0 or newer, which has its "
                         "own engine). Update ARMSTRONG first: type 'update' in it.")
    return d


def llama_tool(name):
    """A llama.cpp program (llama-server, llama-quantize, llama-imatrix) from ARMSTRONG's own engine, set up if needed."""
    use_armstrong()
    from armstrong.services import brain
    rt = brain.runtime()
    if not rt:
        log("Setting up llama.cpp through ARMSTRONG's engine (one-off)...")
        log(brain.install_runtime(lambda t, p=None: log(f"   {t}{'' if p is None else f' {p}%'}", end="\r" if p is not None else "\n")))
        rt = brain.runtime()
    exe = Path(rt["exe"]).with_name(name + (".exe" if WIN else ""))
    if not exe.exists():
        raise SystemExit(f"{exe.name} isn't in ARMSTRONG's llama.cpp folder ({exe.parent}). In ARMSTRONG type 'engine update'.")
    return exe


# ------------------------------------------------------------------------------------------------------ llama-server
_local = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Server:
    """A private llama-server for one model (127.0.0.1 only, random key)."""

    def __init__(self, model, context=8192, parallel=1, extra=(), name="server"):
        self.exe = llama_tool("llama-server")
        self.port, self.key = free_port(), secrets.token_urlsafe(16)
        args = [str(self.exe), "-m", str(model), "--host", "127.0.0.1", "--port", str(self.port), "--api-key", self.key,
                "-c", str(context * parallel), "-np", str(parallel), "--jinja", "-fa", "on", "--no-webui"] + list(extra)
        self.log = open(sub("logs") / f"{name}.log", "wb")
        env = dict(os.environ)
        if not WIN:
            env["LD_LIBRARY_PATH"] = str(self.exe.parent) + os.pathsep + env.get("LD_LIBRARY_PATH", "")
        self.proc = subprocess.Popen(args, stdout=self.log, stderr=subprocess.STDOUT, cwd=str(self.exe.parent), env=env,
                                     creationflags=0x08000000 if WIN else 0)
        self.name = name

    def wait(self, timeout=900):
        end = time.time() + timeout
        while time.time() < end:
            if self.proc.poll() is not None:
                raise RuntimeError(f"{self.name} stopped while loading. The end of its log:\n" + self.tail())
            try:
                with _local.open(f"http://127.0.0.1:{self.port}/health", timeout=3) as r:
                    if json.loads(r.read() or b"{}").get("status") == "ok":
                        return self
            except Exception:
                pass
            time.sleep(0.5)
        raise RuntimeError(f"{self.name} took too long to load.")

    def tail(self, n=30):
        try:
            return "\n".join((sub("logs") / f"{self.name}.log").read_text(errors="replace").splitlines()[-n:])
        except OSError:
            return ""

    def chat(self, messages, tools=None, temperature=0.7, max_tokens=1200, thinking=False, timeout=600):
        body = {"messages": messages, "temperature": temperature, "max_tokens": max_tokens, "stream": False,
                "chat_template_kwargs": {"enable_thinking": bool(thinking)}, "cache_prompt": True}
        if tools:
            body["tools"] = tools
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/v1/chat/completions", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.key}"})
        t0 = time.time()
        with _local.open(req, timeout=timeout) as r:
            data = json.loads(r.read())
        msg = data["choices"][0]["message"]
        msg["_seconds"] = time.time() - t0
        msg["_tokens"] = (data.get("usage") or {}).get("completion_tokens", 0)
        msg["_finish"] = data["choices"][0].get("finish_reason")
        return msg

    def stream_timing(self, messages, max_tokens=200, thinking=False):
        """(seconds to the first words, words per second) for one reply, measured like ARMSTRONG streams it."""
        body = {"messages": messages, "max_tokens": max_tokens, "stream": True, "temperature": 0.3,
                "chat_template_kwargs": {"enable_thinking": thinking}}
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/v1/chat/completions", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.key}"})
        t0, first, n = time.time(), None, 0
        with _local.open(req, timeout=300) as r:
            for raw in r:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:") or line.endswith("[DONE]"):
                    continue
                try:
                    d = json.loads(line[5:])["choices"][0].get("delta", {})
                except (ValueError, KeyError, IndexError):
                    continue
                if d.get("content"):
                    n += 1
                    if first is None:
                        first = time.time() - t0
        total = time.time() - t0
        return first or total, n / max(0.001, total - (first or 0))

    def stop(self):
        try:
            self.proc.terminate()
            self.proc.wait(20)
        except Exception:
            try:
                self.proc.kill()
            except Exception:
                pass
        try:
            self.log.close()
        except Exception:
            pass

    def __enter__(self):
        return self.wait()

    def __exit__(self, *a):
        self.stop()


# ------------------------------------------------------------------------------------------------------ downloads
def hf_pick(candidates):
    """First (repo, file) in the list that exists on Hugging Face."""
    from huggingface_hub import list_repo_files
    problems = []
    for repo, pattern in candidates:
        try:
            files = list_repo_files(repo)
        except Exception as e:
            problems.append(f"{repo}: {type(e).__name__}")
            continue
        hits = sorted((f for f in files if re.search(pattern, f, re.I) and "mmproj" not in f.lower()), key=len)
        if hits:
            return repo, hits[0]
    raise SystemExit("None of these could be found on Hugging Face: " + "; ".join(problems))


def hf_file(repo, file, folder):
    from huggingface_hub import hf_hub_download
    return Path(hf_hub_download(repo, file, local_dir=str(folder)))


def hf_model(repo, folder):
    """A model's weights for training (safetensors, configs, tokenizer; no duplicates like .bin or GGUF)."""
    from huggingface_hub import snapshot_download
    return Path(snapshot_download(repo, local_dir=str(folder),
                                  allow_patterns=["*.safetensors", "*.json", "*.txt", "*.jinja", "*.model", "tokenizer*", "*.py"],
                                  ignore_patterns=["*.gguf", "*.bin", "*.pt", "*.pth", "original/*"]))
