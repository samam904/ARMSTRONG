"""Web pages and emails as rich Text: paragraphs, headings, lists, tables, code, quotes, ASCII pictures and clickable
links. Shared by the terminal app's page viewer and mailbox and by the desktop app (through the engine)."""
import datetime
import re

from rich.style import Style
from rich.text import Text

from armstrong.core import themes

INLINE = re.compile(r"\[((?:\\.|[^\]\\])*)\]\((<[^>]*>|[^)\s]*)\)|`([^`]*)`|(?<!\\)\*\*(.+?)\*\*|(?<!\\)\*([^*]+)\*")
CITE = re.compile(r"\[(\d)\]")
MAX_PICS = 12


def _unesc(s):
    return re.sub(r"\\(.)", r"\1", s)


def inline(text, base, t, links, action="screen.follow"):
    """Markdown-ish inline text -> rich Text with clickable links (recorded in `links`)."""
    out, pos = Text(), 0
    for m in INLINE.finditer(text):
        out.append(_unesc(text[pos:m.start()]), base)
        if m.group(3) is not None:
            out.append(m.group(3), Style(color=t["secondary"]))
        elif m.group(4) is not None:
            out.append(_unesc(m.group(4)), base + Style(bold=True))
        elif m.group(5) is not None:
            out.append(_unesc(m.group(5)), base + Style(italic=True))
        else:
            url, label = m.group(2).strip("<>"), _unesc(m.group(1)).strip()
            links.append((url, label or url))
            out.append(label or url, Style(color=t["secondary"], underline=True) + Style.from_meta({"@click": f"{action}({len(links) - 1})"}))
        pos = m.end()
    out.append(_unesc(text[pos:]), base)
    return out


def render_table(s, t, links, width=100):
    """A small data table as a tidy grid; cells wrap, links stay clickable."""
    from rich.console import Console
    head = s.endswith("\x1d")
    rows = [r.split("\x1e") for r in s.rstrip("\x1d").split("\x1f")]
    cols = max(len(r) for r in rows)
    texts = [[inline(c, Style(color=t["secondary"] if (head and ri == 0) else t["primary"], bold=head and ri == 0), t, links)
              for c in r + [""] * (cols - len(r))] for ri, r in enumerate(rows)]
    natural = [max(len(texts[r][c].plain) for r in range(len(rows))) for c in range(cols)]
    room = max(cols * 6, width - 3 * (cols - 1))
    widths = list(natural)
    while sum(widths) > room:                        # shrink the widest column until it all fits
        k = widths.index(max(widths))
        widths[k] = max(6, widths[k] - 1)
        if all(w <= 6 for w in widths):
            break
    con = Console(width=max(widths) + 2, color_system=None)
    out = Text()
    sep = Style(color=t["dim"])
    for ri, row in enumerate(texts):
        wrapped = [[l for l in cell.wrap(con, widths[c])] or [Text("")] for c, cell in enumerate(row)]
        for li in range(max(len(w) for w in wrapped)):
            for c in range(cols):
                part = wrapped[c][li] if li < len(wrapped[c]) else Text("")
                part = part.copy(); part.rstrip()
                out.append_text(part)
                out.append(" " * (widths[c] - len(part.plain)))
                if c < cols - 1:
                    out.append(" │ ", sep)
            out.append("\n")
        if ri == 0 and head:
            out.append("─┼─".join("─" * w for w in widths) + "\n", sep)
    return out


def render_page(blocks, pics, t, links, pic_mode, width=100):
    fg, ac, dim = t["primary"], t["secondary"], t["dim"]
    code_bg = themes.mix(t["background"], fg, 0.07)
    out = Text()
    for i, (kind, s) in enumerate(blocks):
        nxt = blocks[i + 1][0] if i + 1 < len(blocks) else None
        if kind == "sep":
            continue
        if kind == "table":
            out.append_text(render_table(s, t, links, width))
            out.append("\n")
            continue
        if kind == "cap":                             # picture and table captions
            out.append_text(inline(s, Style(color=dim, italic=True), t, links))
            out.append("\n\n")
            continue
        if kind == "img":
            url, alt = s.split("\t", 1)
            p = pics.get(i)
            if isinstance(p, Text):
                out.append_text(p)
                out.append("\n")
                if alt:
                    out.append(alt + "\n", Style(color=dim, italic=True))
            elif p is False or pic_mode == "off":
                if alt:
                    out.append(f"[picture: {alt}]\n", dim)
                else:
                    continue
            else:
                out.append(f"[ loading picture{': ' + alt if alt else ''} ]\n", dim)
            out.append("\n")
            continue
        if s.startswith(("```", "~~~~")):
            code = s.split("\n", 1)[1].rsplit("\n", 1)[0] if s.count("\n") >= 2 else ""
            out.append(code + "\n", Style(color=ac, bgcolor=code_bg))
            out.append("\n")
            continue
        if s.strip() == "---":
            out.append("─" * 40 + "\n\n", dim)
            continue
        m = re.match(r"^((?:> )*)(#{1,6} )?", s)
        quote, head, body = m.group(1).count(">"), (len(m.group(2)) - 1 if m.group(2) else 0), s[m.end():]
        if head:
            line = inline(body, Style(color=ac, bold=True, underline=head == 1), t, links)
            out.append("\n" if out.plain and not out.plain.endswith("\n\n") else "")
            out.append_text(line)
            out.append("\n\n")
            continue
        out.append("│ " * quote, dim)
        out.append_text(inline(body, Style(color=dim if quote else fg), t, links))
        out.append("\n" if kind == "li" and nxt == "li" else "\n\n")
    return out



URL = re.compile(r"https?://[^\s<>\"')\]]+")
PAGE = 40


def short_date(when):
    if not when:
        return ""
    local = when.astimezone()
    now = datetime.datetime.now().astimezone()
    if local.date() == now.date():
        return local.strftime("%H:%M")
    if local.year == now.year:
        return local.strftime("%d %b")
    return local.strftime("%d/%m/%y")


def linkify(text, style, t, links):
    out, pos = Text(), 0
    for m in URL.finditer(text):
        out.append(text[pos:m.start()], style)
        url = m.group(0).rstrip(".,;:")
        links.append((url, url))
        out.append(url, Style(color=t["secondary"], underline=True) + Style.from_meta({"@click": f"screen.follow({len(links) - 1})"}))
        out.append(m.group(0)[len(url):], style)
        pos = m.end()
    out.append(text[pos:], style)
    return out


