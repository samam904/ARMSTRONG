"""Colour themes. A theme is five colours; the whole interface is styled from them."""
import colorsys
import re

from armstrong.core import store

KEYS = ("background", "primary", "secondary", "dim", "alert", "accent", "gradient", "hl_bg", "hl_fg")
LABELS = {"background": "Background", "primary": "Primary (text)", "secondary": "Secondary (highlights)",
          "dim": "Dim (borders, hints)", "alert": "Alert (warnings)", "accent": "Accent (lines, outlines)",
          "gradient": "Gradient (banner and lines fade to this)", "hl_bg": "Highlight (selected item)",
          "hl_fg": "Highlighted text"}

PRESETS = {
    "Phosphor":  {"background": "#000600", "primary": "#33ff66", "secondary": "#b6ffbf", "dim": "#0f5c22", "alert": "#ffcc33"},
    # light mode, styled on the park's computer screens: silver panels, black text, teal accents
    "Jurassic":  {"background": "#c5c9ce", "primary": "#0b0d0f", "secondary": "#005c66", "dim": "#535c66", "alert": "#a3221b",
                  "accent": "#007c8a", "gradient": "#7d8996"},     # brushed-steel fade on the banner and lines
    "MacReady":  {"background": "#000000", "primary": "#39d353", "secondary": "#9bf5a8", "dim": "#1b4d24", "alert": "#e8e85a"},
    "Amber":     {"background": "#0a0500", "primary": "#ffb000", "secondary": "#ffe0a0", "dim": "#5c3d00", "alert": "#ff5050"},
    "Ice":       {"background": "#00060c", "primary": "#5ad1ff", "secondary": "#d8f4ff", "dim": "#164a5e", "alert": "#ffd166"},
    "Original":  {"background": "#0c1315", "primary": "#e2b96f", "secondary": "#e07a3d", "dim": "#5c7d85", "alert": "#ff6b6b"},
}

HEX = re.compile(r"^#?([0-9a-fA-F]{6})$")


def norm(c, fallback="#33ff66"):
    m = HEX.match(str(c or "").strip())
    return "#" + m.group(1).lower() if m else fallback


def custom_themes():
    return store.read_json("themes.json", {}) or {}


def all_themes():
    out = dict(PRESETS)
    out.update(custom_themes())
    return out


def complete(t):
    """Fill in any missing colour. Accent defaults to the secondary colour, gradient to primary (= no gradient)."""
    base = PRESETS["Phosphor"]
    out = {k: norm(t.get(k), base[k]) for k in ("background", "primary", "secondary", "dim", "alert")}
    out["accent"] = norm(t.get("accent"), out["secondary"])
    out["gradient"] = norm(t.get("gradient"), out["primary"])
    out["hl_bg"] = norm(t.get("hl_bg"), out["primary"])
    out["hl_fg"] = norm(t.get("hl_fg"), out["background"])
    if contrast(out["hl_fg"], out["hl_bg"]) < 4.5:      # highlighted text must always stay readable
        out["hl_fg"] = max((out["background"], out["primary"], "#000000", "#ffffff"), key=lambda c: contrast(c, out["hl_bg"]))
    return out


def current():
    name = store.get("theme", "Phosphor")
    return complete(all_themes().get(name) or PRESETS["Phosphor"])


def fade(text_lines, c1, c2, vertical=True):
    """rich Text with colours blending from c1 to c2 (top to bottom, or left to right for a single line)."""
    from rich.text import Text
    out = Text(no_wrap=True)
    if vertical:
        n = max(1, len(text_lines) - 1)
        for i, line in enumerate(text_lines):
            out.append(line + ("\n" if i < len(text_lines) - 1 else ""), style=mix(c1, c2, i / n) if c1 != c2 else c1)
        return out
    line = text_lines[0] if text_lines else ""
    n = max(1, len(line) - 1)
    for i, ch in enumerate(line):
        out.append(ch, style=mix(c1, c2, i / n) if c1 != c2 else c1)
    return out


def save_custom(name, colors):
    name = (name or "").strip()[:24] or "My theme"
    if name in PRESETS:
        name += " (custom)"
    data = custom_themes()
    data[name] = complete(colors)
    store.write_json("themes.json", data)
    return name


def delete_custom(name):
    data = custom_themes()
    data.pop(name, None)
    store.write_json("themes.json", data)


def hsv_hex(h, s, v):
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, max(0, min(1, s)), max(0, min(1, v)))
    return "#%02x%02x%02x" % (round(r * 255), round(g * 255), round(b * 255))


def hex_hsv(c):
    c = norm(c)
    return colorsys.rgb_to_hsv(int(c[1:3], 16) / 255, int(c[3:5], 16) / 255, int(c[5:7], 16) / 255)


def mix(a, b, t):
    a, b = norm(a), norm(b)
    return "#" + "".join("%02x" % round(int(a[i:i + 2], 16) * (1 - t) + int(b[i:i + 2], 16) * t) for i in (1, 3, 5))


def muted(t):
    """Secondary info that must stay readable on a highlighted row (dates, addresses, hints in lists)."""
    return mix(t["dim"], t["primary"], 0.45)


def css(t=None):
    """Textual stylesheet built from a theme."""
    t = t or current()
    t = complete(t)
    bg, fg, ac, dim, al, acc = (t[k] for k in ("background", "primary", "secondary", "dim", "alert", "accent"))
    hb, hf = t["hl_bg"], t["hl_fg"]
    raised = mix(bg, fg, 0.07)
    arr, pick, sel = mix(bg, fg, 0.16), mix(bg, al, 0.40), mix(bg, fg, 0.17)
    focus = mix(bg, fg, 0.14)
    return f"""
Screen {{ background: {bg}; color: {fg}; }}
* {{ scrollbar-color: {dim}; scrollbar-color-hover: {fg}; scrollbar-background: {bg}; scrollbar-size-vertical: 1; }}
.btn {{ width: auto; height: 1; color: {fg}; margin: 0; }}
.btn:hover {{ color: {hf}; background: {hb}; }}
.btn:focus {{ color: {hf}; background: {hb}; text-style: bold; }}
.accent {{ color: {ac}; }}
.dim {{ color: {dim}; }}
.alert {{ color: {al}; }}
Input {{ border: none; height: 1; padding: 0 1; background: {raised}; color: {ac}; }}
Input:focus {{ border: none; background: {focus}; }}
Input > .input--cursor {{ background: {fg}; color: {bg}; }}
Input > .input--placeholder {{ color: {dim}; }}
Input > .input--selection {{ background: {dim}; }}
TextArea {{ background: {bg}; color: {ac}; border: round {dim}; }}
TextArea:focus {{ border: round {fg}; }}
ListView {{ background: {bg}; }}
ListItem {{ background: {bg}; color: {fg}; }}
ListView > ListItem.-highlight {{ background: {sel}; color: {fg}; }}
ListView:focus > ListItem.-highlight {{ background: {hb}; color: {hf}; }}
Checkbox, RadioButton {{ background: {bg}; color: {fg}; border: none; padding: 0; height: 1; }}
Checkbox > .toggle--label, RadioButton > .toggle--label {{ background: {bg}; color: {fg}; }}
Checkbox:focus > .toggle--label {{ background: {dim}; color: {ac}; text-style: none; }}
RadioSet > RadioButton.-selected > .toggle--label {{ background: {bg}; color: {fg}; text-style: none; }}
RadioSet:focus > RadioButton.-selected > .toggle--label {{ background: {dim}; color: {ac}; text-style: none; }}
RadioSet:focus {{ border: none; background: {bg}; }}
Horizontal > Input {{ width: 1fr; }}
Checkbox > .toggle--button, RadioButton > .toggle--button {{ background: {dim}; color: {bg}; }}
Checkbox.-on > .toggle--button, RadioButton.-on > .toggle--button {{ background: {fg}; color: {bg}; }}
RadioSet {{ background: {bg}; border: none; padding: 0; }}
OptionList {{ background: {bg}; color: {fg}; border: none; padding: 0; }}
OptionList:focus {{ border: none; background: {bg}; background-tint: {bg} 0%; }}
OptionList > .option-list--option-highlighted {{ background: {raised}; color: {ac}; text-style: none; }}
OptionList:focus > .option-list--option-highlighted {{ background: {sel}; color: {ac}; text-style: none; }}
OptionList > .option-list--option-hover {{ background: {raised}; }}
OptionList > .option-list--separator {{ color: {dim}; }}
OptionList > .option-list--option-disabled {{ color: {ac}; text-style: bold; }}
Collapsible {{ background: {bg}; border-top: none; padding: 0; margin: 1 0 0 0; background-tint: {bg} 0%; }}
Collapsible:focus-within {{ background-tint: {bg} 0%; }}
Collapsible > Contents {{ padding: 0 0 0 2; }}
CollapsibleTitle {{ color: {ac}; background: {raised}; padding: 0 1; text-style: none; }}
CollapsibleTitle:hover {{ color: {hf}; background: {hb}; }}
CollapsibleTitle:focus {{ color: {hf}; background: {hb}; text-style: none; }}
.pane-split {{ border-left: vkey {acc}; }}
#divider {{ background: {bg}; }}
#set-nav {{ border-right: vkey {acc}; padding: 0 1 0 0; }}
#prompt-row {{ border-top: solid {dim}; }}
#wb-bar, #mb-bar, #hp-bar {{ border-bottom: solid {acc}; }}
Markdown {{ background: {bg}; color: {fg}; margin: 0; padding: 0; }}
MarkdownFence {{ background: {raised}; color: {ac}; }}
MarkdownH1, MarkdownH2, MarkdownH3 {{ color: {ac}; background: {bg}; text-style: bold; border: none; }}
LoadingIndicator {{ color: {fg}; background: {bg}; }}
ProgressBar Bar > .bar--bar {{ color: {fg}; background: {dim}; }}
ProgressBar Bar > .bar--complete {{ color: {ac}; }}
Toast {{ background: {raised}; color: {fg}; border-left: tall {fg}; }}
Toast.-warning {{ border-left: tall {al}; }}
Toast.-error {{ border-left: tall {al}; }}
.panel {{ border: round {acc}; background: {bg}; padding: 0 1; }}
Tile.-arrange {{ background: {arr}; }}
Tile.-picked {{ background: {pick}; }}
.title {{ color: {ac}; text-style: bold; }}
"""


# ---------------------------------------------------------------- readability
def _lum(c):
    c = norm(c)
    out = []
    for i in (1, 3, 5):
        v = int(c[i:i + 2], 16) / 255
        out.append(v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4)
    return 0.2126 * out[0] + 0.7152 * out[1] + 0.0722 * out[2]


def contrast(a, b):
    """WCAG contrast ratio (1 = invisible, 21 = black on white). 4.5+ is comfortable to read."""
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def with_lightness(c, level):
    """Same hue, new lightness (0..1)."""
    h, l, s = colorsys.rgb_to_hls(*(int(norm(c)[i:i + 2], 16) / 255 for i in (1, 3, 5)))
    r, g, b = colorsys.hls_to_rgb(h, max(0.0, min(1.0, level)), s)
    return "#%02x%02x%02x" % (round(r * 255), round(g * 255), round(b * 255))


def lightness(c):
    return colorsys.rgb_to_hls(*(int(norm(c)[i:i + 2], 16) / 255 for i in (1, 3, 5)))[1]


def readable_level(fg, bg, target=7.0):
    """The lightness for `fg` closest to its current one that reaches `target` contrast on `bg`."""
    cur = lightness(fg)
    best = None
    for i in range(101):
        lv = i / 100
        if contrast(with_lightness(fg, lv), bg) >= target and (best is None or abs(lv - cur) < abs(best - cur)):
            best = lv
    return best if best is not None else (1.0 if _lum(bg) < 0.5 else 0.0)
