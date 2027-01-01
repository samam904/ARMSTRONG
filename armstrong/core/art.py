"""Start-up ASCII art: loading, cleaning, framing, and the greeting banner."""
import datetime
from pathlib import Path

from armstrong.core import store

DEFAULT_ART = r"""
    _    ____  __  __ ____ _____ ____   ___  _   _  ____
   / \  |  _ \|  \/  / ___|_   _|  _ \ / _ \| \ | |/ ___|
  / _ \ | |_) | |\/| \___ \ | | | |_) | | | |  \| | |  _
 / ___ \|  _ <| |  | |___) || | |  _ <| |_| | |\  | |_| |
/_/   \_\_| \_\_|  |_|____/ |_| |_| \_\\___/|_| \_|\____|
"""

FRAMES = {
    "none": None,
    "single": "┌─┐│└─┘│",
    "double": "╔═╗║╚═╝║",
    "heavy": "┏━┓┃┗━┛┃",
    "rounded": "╭─╮│╰─╯│",
    "ascii": "+-+|+-+|",
    "hash": "########",
    "terminal": "▛▀▜▌▙▄▟▐",
}
MAX_W, MAX_H = 160, 60


def clean(text):
    """Strip tabs/blank edges/common indent, cap the size so a huge file can't swamp the screen."""
    lines = [l.rstrip().replace("\t", "    ") for l in str(text).replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    if not lines:
        return []
    indent = min(len(l) - len(l.lstrip()) for l in lines if l.strip())
    return [l[indent:][:MAX_W] for l in lines][:MAX_H]


def load_file(path):
    p = Path(str(path).strip().strip('"').strip("'"))
    if p.suffix.lower() not in (".txt", ".asc", ".ans", ".nfo", ""):
        raise ValueError("Please choose a plain text file (.txt).")
    if p.stat().st_size > 200_000:
        raise ValueError("That file is too big to be ASCII art (over 200 KB).")
    raw = p.read_bytes()
    for enc in ("utf-8", "cp437", "latin-1"):
        try:
            return clean(raw.decode(enc))
        except UnicodeDecodeError:
            continue
    return clean(raw.decode("utf-8", "replace"))


def frame(lines, style="none", pad=1, double_width=False):
    if double_width:
        lines = ["".join(c * 2 for c in l) for l in lines]
    chars = FRAMES.get(style)
    if not chars or not lines:
        return list(lines)
    w = max(len(l) for l in lines) + pad * 2
    tl, top, tr, left, bl, bot, br, right = chars
    body = [left + " " * pad + l.ljust(w - pad * 2) + " " * pad + right for l in lines]
    blank = [left + " " * w + right] if pad else []
    return [tl + top * w + tr] + blank + body + blank + [bl + bot * w + br]


def frame_label(style):
    c = FRAMES.get(style)
    return f"{style.title():<10}{(c[0] + c[1] * 3 + c[2]) if c else '(no border)'}"


def frame_gallery(per_row=4):
    """Every frame drawn round a tiny sample, side by side, with its name underneath."""
    boxes = []
    for k in FRAMES:
        b = frame(["ART"], k, 1) if FRAMES[k] else ["", "", "  ART", "", ""]
        boxes.append([l.ljust(9) for l in b] + [k.title().ljust(9)])
    out = []
    for i in range(0, len(boxes), per_row):
        grp = boxes[i:i + per_row]
        for r in range(len(grp[0])):
            out.append("   ".join(b[r] for b in grp).rstrip())
        out.append("")
    return "\n".join(out).rstrip()


def splash_lines():
    s = store.get("splash", {})
    lines = None
    saved = store.path("splash.txt")
    if saved.exists():
        lines = clean(saved.read_text(encoding="utf-8", errors="replace"))
    return frame(lines or clean(DEFAULT_ART), s.get("frame", "none"), 1, s.get("double_width", False))


def save_art(lines):
    store.write_private(store.path("splash.txt"), "\n".join(lines) + "\n")


def reset_art():
    try:
        store.path("splash.txt").unlink()
    except OSError:
        pass


def greeting_text():
    h = datetime.datetime.now().hour
    return "GOOD MORNING" if 5 <= h < 12 else "GOOD AFTERNOON" if 12 <= h < 17 else "GOOD EVENING" if 17 <= h < 21 else "GOOD NIGHT"


def greeting(max_width=200, compact=False, text=None):
    """The big slanted greeting (or today's special day); smaller fonts when the window is narrow or small."""
    if text is None:
        from armstrong.core import events
        text = events.banner_text()
    fonts = ("small", "straight", "mini", "short") if compact else ("slant", "smslant", "small", "straight", "mini")
    # a long special-day banner that can't fit falls back to the usual good morning / night (the chat still says it)
    for txt in dict.fromkeys([text, greeting_text()]):
        try:
            import pyfiglet
            for font in fonts:
                art = pyfiglet.figlet_format(txt, font=font, width=400).rstrip()
                lines = [l.rstrip() for l in art.splitlines() if l.strip()]
                if lines and max(len(l) for l in lines) <= max_width:
                    return "\n".join(lines)
        except Exception:
            break
    return text
