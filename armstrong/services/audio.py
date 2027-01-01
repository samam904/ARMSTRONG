"""Audio levels for the visualizer. A small FFT in plain Python; no cava, no numpy.

Sources:
  Windows  whole speaker output, through WASAPI loopback (package: PyAudioWPatch). Windows doesn't offer
           per-app capture to ordinary programs, so 'only this app' is a Linux feature.
  Linux    the whole output, or ONE app (e.g. only Cider, not Discord) through PulseAudio/PipeWire's `parec`.
"""
import cmath
import math
import re
import shutil
import subprocess
import sys
import threading
import time

WIN = sys.platform == "win32"
RATE, N = 22050, 512


class FFT:
    def __init__(self, n=N):
        self.n, self.bits = n, n.bit_length() - 1
        self.rev = [int(format(i, f"0{self.bits}b")[::-1], 2) for i in range(n)]
        self.tw = [cmath.exp(-2j * math.pi * k / n) for k in range(n // 2)]
        self.win = [0.5 - 0.5 * math.cos(2 * math.pi * i / (n - 1)) for i in range(n)]

    def mags(self, samples):
        n, a = self.n, [0j] * self.n
        for i, r in enumerate(self.rev):
            a[r] = samples[i] * self.win[i]
        size = 2
        while size <= n:
            half, step = size // 2, n // size
            for start in range(0, n, size):
                k = 0
                for j in range(start, start + half):
                    t = self.tw[k] * a[j + half]
                    a[j + half] = a[j] - t
                    a[j] += t
                    k += step
            size *= 2
        return [abs(x) for x in a[: n // 2]]


def band_edges(bands, lo=40.0, hi=11000.0):
    bins = []
    for b in range(bands + 1):
        f = lo * (hi / lo) ** (b / bands)
        bins.append(max(1, min(N // 2 - 1, int(round(f * N / RATE)))))
    out = []
    for i in range(bands):
        a, z = bins[i], max(bins[i + 1], bins[i] + 1)
        out.append((a, z))
    return out


class Analyzer:
    """Turns raw samples into `bands` levels between 0 and 1 (auto-gain, quick attack, smooth fall)."""

    def __init__(self, bands=32):
        self.fft, self.bands = FFT(), bands
        self.edges = band_edges(bands)
        self.levels = [0.0] * bands
        self.peak = 1e-3

    def feed(self, samples):
        if len(samples) < N:
            return
        m = self.fft.mags(samples[-N:])
        raw = []
        for a, z in self.edges:
            v = max(m[a:z])
            raw.append(math.log1p(v * 4))
        top = max(raw) if raw else 0
        self.peak = max(top, self.peak * 0.995, 1e-3)
        for i, v in enumerate(raw):
            x = min(1.0, v / self.peak) * (1 + 0.6 * i / max(1, self.bands - 1))
            x = min(1.0, x)
            self.levels[i] = x if x > self.levels[i] else self.levels[i] * 0.78 + x * 0.22

    def silence(self):
        self.levels = [v * 0.7 for v in self.levels]


# ---------------------------------------------------------------- sources
def linux_apps():
    """Apps currently playing sound: [(name, sink_input_index)]."""
    try:
        out = subprocess.run(["pactl", "list", "sink-inputs"], capture_output=True, text=True, timeout=3).stdout
    except Exception:
        return []
    apps, idx = [], None
    for line in out.splitlines():
        m = re.match(r"Sink Input #(\d+)", line)
        if m:
            idx = m.group(1)
        m = re.search(r'application\.name = "([^"]+)"', line)
        if m and idx:
            apps.append((m.group(1), idx))
            idx = None
    return apps


class Capture:
    """Runs in a background thread and keeps `analyzer.levels` fresh. `source` is 'all' or an app name."""

    def __init__(self, bands=32, source="all", fps=24):
        self.analyzer = Analyzer(bands)
        self.source, self.fps = source, max(5, min(60, int(fps)))
        self._stop = threading.Event()
        self.paused = False  # keep reading (so the audio pipe never backs up) but skip the analysis
        self.status = "starting"
        self._proc = None
        threading.Thread(target=self._run, daemon=True).start()

    @property
    def levels(self):
        return self.analyzer.levels

    def stop(self):
        self._stop.set()
        if self._proc and self._proc.poll() is None:
            try:
                self._proc.kill()
            except Exception:
                pass

    def _run(self):
        try:
            if WIN:
                self._run_windows()
            else:
                self._run_linux()
        except Exception as e:
            self.status = f"off: {e}"
        self.analyzer.levels = [0.0] * self.analyzer.bands

    def _pump(self, read):
        """read(nbytes) -> bytes of mono 16-bit little-endian samples at RATE."""
        import array
        hop = RATE // self.fps
        buf = array.array("h")
        while not self._stop.is_set():
            data = read(hop * 2)
            if not data:
                break
            chunk = array.array("h")
            chunk.frombytes(data[: len(data) // 2 * 2])
            buf.extend(chunk)
            if len(buf) > N * 2:
                del buf[: len(buf) - N * 2]
            if len(buf) >= N and not self.paused:
                s = [x / 32768.0 for x in buf[-N:]]
                if max(abs(x) for x in s) < 0.002:
                    self.analyzer.silence()
                else:
                    self.analyzer.feed(s)

    def _run_linux(self):
        if not shutil.which("parec"):
            self.status = "off: install pulseaudio-utils (parec) for the visualizer"
            return
        target = ["-d", "@DEFAULT_MONITOR@"]
        if self.source and self.source != "all":
            while not self._stop.is_set():
                match = next((i for n, i in linux_apps() if n.lower() == self.source.lower()), None)
                if match:
                    target = ["--monitor-stream=" + match]
                    break
                self.status = f"waiting for {self.source} to play sound"
                self.analyzer.silence()
                time.sleep(2)
        self._proc = subprocess.Popen(["parec", "--raw", "--format=s16le", f"--rate={RATE}", "--channels=1", "--latency-msec=30", *target],
                                      stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.status = "on"
        self._pump(self._proc.stdout.read)
        if not self._stop.is_set() and self.source != "all":
            time.sleep(1)
            self._run_linux()  # the app stopped and started again: follow it

    def _run_windows(self):
        try:
            import importlib.util
            if importlib.util.find_spec("pyaudiowpatch") is None:
                raise ImportError
        except ImportError:
            self.status = "off: visualizer package missing (re-run the installer)"
            return
        # the audio library runs in its own hidden process (like parec on Linux), never inside the app
        self._proc = subprocess.Popen([sys.executable, "-m", "armstrong.services.wincapture", str(RATE)],
                                      stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                      creationflags=0x08000000)  # CREATE_NO_WINDOW: its own hidden console, not ours
        self.status = "on"
        self._pump(self._proc.stdout.read)


# ---------------------------------------------------------------- drawing
STYLES = {
    "bars": "Smooth bars",
    "blocks": "Chunky blocks (retro)",
    "pixel": "Pixel columns (8-bit)",
    "dots": "Dot matrix (needs a modern font, e.g. Cascadia)",
    "ascii": "Plain ASCII",
}
_BARS = " ▁▂▃▄▅▆▇█"
_BRAILLE = " ⡀⣀⣄⣤⣦⣶⣷⣿"
_ASCII = " .:-=+*#%"


def resample(levels, width):
    n = len(levels)
    if not n or width <= 0:
        return []
    return [levels[min(n - 1, int(i * n / width))] for i in range(width)]


def render(levels, width, rows=1, style="bars"):
    """Rows of text (top first), each `width` characters."""
    vals = resample(levels, width if style != "pixel" else (width + 1) // 2)
    out = [[] for _ in range(rows)]
    for v in vals:
        if style in ("bars", "dots", "ascii"):
            ramp = {"bars": _BARS, "dots": _BRAILLE, "ascii": _ASCII}[style]
            total = round(v * rows * 8)
            for r in range(rows):
                cell = max(0, min(8, total - (rows - 1 - r) * 8))
                if style == "ascii" and rows > 1:
                    out[r].append("#" if cell >= 4 else ("." if cell else " "))
                else:
                    out[r].append(ramp[cell])
        else:
            total = round(v * rows * 2)
            for r in range(rows):
                cell = max(0, min(2, total - (rows - 1 - r) * 2))
                ch = " ▄█"[cell]
                if style == "pixel":
                    out[r].append(ch + " ")
                else:
                    out[r].append(ch)
    return ["".join(r)[:width].ljust(width) for r in out]
