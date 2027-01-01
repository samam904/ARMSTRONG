"""Rich text -> HTML, for the desktop app. Anything the terminal app draws with Rich (the banner, widgets, the help
table, patch notes, web pages, ASCII pictures) is rendered here at the same width, so it looks the same in both apps.

Clickable parts (Rich's "@click" meta, e.g. links in web pages) become <span data-click="...">.
"""
import html
import io

from rich.cells import cell_len
from rich.console import Console
from rich.style import Style
from rich.terminal_theme import DEFAULT_TERMINAL_THEME

from armstrong.core import themes


def _hex(color, fallback):
    if color is None or color.is_default:
        return fallback
    try:
        return color.get_truecolor(DEFAULT_TERMINAL_THEME).hex
    except Exception:
        return fallback


def style_css(style: Style, t=None):
    """CSS for one Rich style. Colours the theme decides (default colour) are left to the page's CSS."""
    if not style:
        return "", None
    t = t or themes.current()
    fg = _hex(style.color, None)
    bg = _hex(style.bgcolor, None)
    if style.reverse:
        fg, bg = (bg or t["background"]), (fg or t["primary"])
    css = []
    if fg:
        css.append(f"color:{fg}")
    if bg:
        css.append(f"background:{bg}")
    if style.bold:
        css.append("font-weight:bold")
    if style.italic:
        css.append("font-style:italic")
    deco = [d for d, on in (("underline", style.underline), ("line-through", style.strike)) if on]
    if deco:
        css.append("text-decoration:" + " ".join(deco))
    if style.dim:
        css.append("opacity:.6")
    click = None
    try:
        meta = style.meta or {}
        click = meta.get("@click")
    except Exception:
        click = None
    if style.link:
        click = click or f"open_url({style.link!r})"
    return ";".join(css), click


def segments_html(lines, t=None):
    """Lines of Rich Segments -> one HTML string (lines joined by newlines, for a white-space:pre element)."""
    t = t or themes.current()
    out = []
    for line in lines:
        parts = []
        for seg in line:
            if seg.control or not seg.text:
                continue
            text = html.escape(seg.text)
            css, click = style_css(seg.style, t)
            if click:
                parts.append(f'<span class="lnk" data-click="{html.escape(click, quote=True)}"'
                             + (f' style="{css}"' if css else "") + f">{text}</span>")
            elif css:
                parts.append(f'<span style="{css}">{text}</span>')
            else:
                parts.append(text)
        out.append("".join(parts).rstrip() if not parts or not parts[-1].endswith("</span>") else "".join(parts))
    while out and not out[-1].strip():
        out.pop()
    return "\n".join(out)


def to_html(renderable, width=100, t=None):
    """Render any Rich renderable (Text, Table, Group...) at `width` characters and return HTML."""
    t = t or themes.current()
    con = Console(width=max(8, int(width)), color_system="truecolor", force_terminal=True, legacy_windows=False,
                  file=io.StringIO(), soft_wrap=False)
    opts = con.options.update(width=max(8, int(width)))
    lines = con.render_lines(renderable, opts, pad=False, new_lines=False)
    return segments_html(lines, t)


def text_html(text, t=None):
    """A Rich Text that should keep its own line breaks (no wrapping), e.g. ASCII art or a widget."""
    from rich.text import Text
    t = t or themes.current()
    if not isinstance(text, Text):
        return html.escape(str(text))
    width = max([cell_len(l) for l in text.plain.split("\n")] + [8]) + 2
    copy = text.copy()
    copy.no_wrap = True
    copy.overflow = "ignore"
    return to_html(copy, width=min(width, 2000), t=t)
