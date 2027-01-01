"""Tiny text web browser engine: fetch a page and turn its HTML into blocks (headings, paragraphs, lists,
code, pictures) for the in-app page viewer, or Markdown for the AI to read.

Stdlib only. It does not run JavaScript, so JavaScript-only sites show little; the viewer has OPEN OUTSIDE for those.
"""
import gzip
import html as _html
import re
import urllib.error
import urllib.parse
import urllib.request
import zlib
from html.parser import HTMLParser

MAX_BYTES = 2_000_000      # download at most this much
MAX_MD = 30_000            # text the AI gets from one page
MAX_PAGE = 150_000         # text the page viewer shows (whole articles, still fast to draw)
TIMEOUT = 12
UA = "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0"
# Some sites (Wikipedia and its sister sites) block programs that pretend to be a browser and ask them to say
# honestly what they are instead. Those get this; everything else gets the browser one. On a 403/429 we try the other.
HONEST_SITES = ("wikipedia.org", "wikimedia.org", "wiktionary.org", "wikidata.org", "wikiquote.org", "wikibooks.org",
                "wikivoyage.org", "wikisource.org", "wikinews.org", "wikiversity.org", "mediawiki.org")


def honest_ua():
    from armstrong import VERSION
    return f"ARMSTRONG/{VERSION} (personal text-mode web reader for one user; not a crawler) Python-urllib"


def ua_for(url, flip=False):
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    honest = any(host == d or host.endswith("." + d) for d in HONEST_SITES)
    return (UA if honest else honest_ua()) if flip else (honest_ua() if honest else UA)

SKIP = {"script", "style", "noscript", "svg", "template", "iframe", "canvas", "head", "button", "select",
        "option", "textarea", "dialog", "object", "embed", "audio", "video", "math"}
SKIP_CHROME = {"nav", "footer", "aside"}  # page furniture: skipped unless that leaves nothing
BLOCKS = {"p", "div", "section", "article", "main", "header", "tr", "br", "pre", "blockquote", "ul", "ol", "table",
          "dl", "dt", "dd", "figure", "figcaption", "form", "fieldset", "address", "details", "summary", "hr",
          "thead", "tbody", "tfoot", "caption", "center"}


def normalize_url(text):
    """What you typed in the address bar -> a URL (or a web search if it isn't one)."""
    t = (text or "").strip()
    if re.match(r"^https?://", t, re.I):
        return t
    if " " not in t and re.match(r"^(www\.)?[\w-]+(\.[\w-]+)*\.[a-z]{2,}(:\d+)?(/.*)?$", t, re.I):
        return "https://" + t
    if re.match(r"^localhost(:\d+)?(/.*)?$", t):
        return "http://" + t
    return "https://html.duckduckgo.com/html/?q=" + urllib.parse.quote(t)


def _esc(s):
    """Escape Markdown syntax so page text can't turn into formatting."""
    return re.sub(r"([\\`*_\[\]<>#~|])", r"\\\1", s)


def _img_src(base, src):
    src = (src or "").strip()
    if src.lower().startswith("data:image/"):
        return src if re.match(r"data:image/(png|jpe?g|gif|webp);base64,", src, re.I) and len(src) < 2_000_000 else None
    if not src or src.startswith("#") or src.lower().split("?")[0].endswith(".svg"):
        return None
    url = urllib.parse.urljoin(base, src)
    return url if url.startswith(("http://", "https://")) else None


def _clean_href(base, href):
    href = (href or "").strip()
    if not href or href.startswith("#") or href.lower().startswith(("javascript:", "data:", "mailto:", "tel:")):
        return None
    url = urllib.parse.urljoin(base, href)
    p = urllib.parse.urlparse(url)
    if p.scheme not in ("http", "https"):
        return None
    if p.netloc.endswith("duckduckgo.com") and p.path == "/l/":  # unwrap search-result redirects
        target = urllib.parse.parse_qs(p.query).get("uddg")
        if target:
            return target[0]
    return url.replace(" ", "%20").replace("(", "%28").replace(")", "%29")


VOID = {"img", "br", "hr", "input", "meta", "link", "source", "wbr", "area", "col", "embed", "param", "track", "base"}
# page furniture that isn't the content: cookie banners, adverts, share buttons, menus, newsletter boxes, pop-ups...
JUNK_WORDS = {"cookie", "cookies", "consent", "gdpr", "advert", "advertisement", "ads", "ad", "adslot", "ad-slot", "sponsored",
              "newsletter", "subscribe", "signup", "share", "sharing", "social", "sidebar", "related", "recommended",
              "popup", "modal", "overlay", "breadcrumb", "breadcrumbs", "navbar", "nav", "menu", "megamenu", "skip", "skiplink",
              "toolbar", "masthead", "site-header", "global-header", "site-footer", "global-footer", "paywall", "banner-ad", "outbrain", "taboola"}
JUNK_ROLES = {"navigation", "banner", "contentinfo", "complementary", "search", "dialog", "alertdialog", "menu", "menubar"}
NOT_PICTURES = re.compile(r"(pixel|spacer|1x1|blank\.gif|tracking|beacon|/ads?/|doubleclick|logo|icon|avatar|emoji|sprite|badge)", re.I)


def _best_from_srcset(srcset):
    """The candidate closest to 800px wide (sharp enough to read, small enough to load quickly)."""
    best, best_score = None, None
    for part in (srcset or "").split(","):
        bits = part.strip().split()
        if not bits:
            continue
        url, desc = bits[0], (bits[1] if len(bits) > 1 else "1x")
        try:
            w = float(desc[:-1]) * (1 if desc.endswith("w") else 400)
        except ValueError:
            w = 400
        score = abs(w - 800) + (400 if w > 1600 else 0)
        if best_score is None or score < best_score:
            best, best_score = url, score
    return best


class _MD(HTMLParser):
    def __init__(self, base, only_main, skip_chrome):
        super().__init__(convert_charrefs=True)
        self.base, self.only_main, self.skip_chrome = base, only_main, skip_chrome
        self.out, self.buf = [], []
        self.title, self.in_title = "", False
        self.skip = 0
        self.main_depth = 0
        self.pre = None
        self.heading = 0
        self.quote = 0
        self.lists = []          # stack of ["ul"|"ol", counter]
        self.li_prefix = None
        self.links = []          # stack of (href, buf_index)
        self.in_code = False
        self.first_h1 = ""
        self.stack = []          # open tags: (tag, hides_its_contents)
        self.hidden = 0
        self.seen_imgs = set()
        self.picture_srcset = None
        self.tables = []         # stack of {"rows": [[cell, ...]], "row": [...], "start": out index, "layout": bool}
        self.cell_start = None
        self.caption = 0

    # -- helpers
    def active(self):
        return self.skip == 0 and self.hidden == 0 and (not self.only_main or self.main_depth > 0)

    def _hides(self, tag, a):
        if "hidden" in a or (a.get("aria-hidden") or "").lower() == "true":
            return True
        st = (a.get("style") or "").replace(" ", "").lower()
        if "display:none" in st or "visibility:hidden" in st:
            return True
        if not self.skip_chrome:
            return False
        if (a.get("role") or "").lower() in JUNK_ROLES:
            return True
        words = set(re.split(r"[\s_]+", ((a.get("class") or "") + " " + (a.get("id") or "")).lower()))
        words |= {w2 for w in list(words) for w2 in w.split("-")}
        return bool(words & JUNK_WORDS) and tag not in ("body", "main", "article", "html")

    def flush(self):
        raw = "".join(self.buf)
        self.buf = []
        lines = [re.sub(r"[ \t]+", " ", l).strip() for l in raw.split("\n")]
        text = "\n".join(l for l in lines if l).strip()
        text = re.sub(r"(\s*·\s*)+$", "", re.sub(r"^(\s*·\s*)+", "", text))
        if not text or re.fullmatch(r"[\s·|]*", text):
            return
        if self.links:                      # text inside a link that also holds blocks (a card): keep it clickable
            href = self.links[-1][0]
            self.links[-1] = [href, 0, True]
            if href and "](" not in text:
                text = f"[{text}](<{href}>)" if " " in href else f"[{text}]({href})"
        prefix, kind = "", "p"
        if self.caption:
            kind = "cap"
        elif self.heading:
            prefix = "#" * self.heading + " "
        elif self.li_prefix is not None:
            prefix, kind = self.li_prefix, "li"
            self.li_prefix = None
        if self.quote:
            prefix = "> " * self.quote + prefix
        self.out.append((kind, prefix + text))

    def _sep(self):
        """Inside a link (a card), block tags become ' · ' so the card stays one clickable line."""
        if self.links:
            self.links[-1][2] = True
            start = self.links[-1][1]
            inside = "".join(self.buf[start:])
            if inside.strip() and not inside.rstrip().endswith("·"):
                self.buf.append(" · ")
            return True
        return False

    # -- parser callbacks
    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if tag == "title":
            self.in_title = True
            return
        if tag not in VOID:
            hides = self._hides(tag, a)
            self.stack.append((tag, hides))
            if hides:
                self.hidden += 1
        if tag in ("main", "article") and self.only_main:
            self.main_depth += 1
        if tag in SKIP or (self.skip_chrome and tag in SKIP_CHROME):
            if tag not in ("br", "hr"):
                self.skip += 1
            return
        if not self.active():
            return
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            if not self._sep():
                self.flush(); self.heading = int(tag[1])
        elif tag in ("ul", "ol"):
            if not self._sep():
                self.flush(); self.lists.append([tag, 0])
        elif tag == "li":
            if not self._sep():
                self.flush()
                if self.lists:
                    self.lists[-1][1] += 1
                    kind, n = self.lists[-1]
                    self.li_prefix = "  " * (len(self.lists) - 1) + ("- " if kind == "ul" else f"{n}. ")
                else:
                    self.li_prefix = "- "
        elif tag == "blockquote":
            self.flush(); self.quote += 1
        elif tag == "pre":
            self.flush(); self.pre = []
        elif tag == "a":
            self.links.append([_clean_href(self.base, a.get("href")), len(self.buf), False])   # [href, start, holds blocks]
        elif tag in ("b", "strong") and self.pre is None and not self.heading:
            self.buf.append("**")
        elif tag in ("i", "em") and self.pre is None:
            self.buf.append("*")
        elif tag == "picture":
            self.picture_srcset = None
        elif tag == "source" and a.get("srcset"):
            self.picture_srcset = a["srcset"]
        elif tag == "img":
            self._img(a)
        elif tag == "hr":
            self.flush(); self.out.append(("p", "---"))
        elif tag == "br":
            self.buf.append("\n")           # a line break stays inside its paragraph (addresses, poems, lyrics)
        elif tag == "table":
            self.flush()
            if self.tables:
                self.tables[-1]["layout"] = True        # a table inside a table: page layout, not data
            self.tables.append({"rows": [], "row": [], "start": len(self.out), "layout": False, "head": False})
        elif tag == "tr" and self.tables:
            self.flush(); self.tables[-1]["row"] = []
        elif tag in ("td", "th") and self.tables:
            self.flush(); self.cell_start = len(self.out)
            if tag == "th":
                self.tables[-1]["head"] = True
        elif tag in ("figcaption", "caption"):
            self.flush(); self.caption += 1
        elif tag == "code" and self.pre is None:
            self.buf.append("`"); self.in_code = True
        elif tag in BLOCKS:
            if not self._sep():
                self.flush()

    def _img(self, a):
        alt = re.sub(r"\s+", " ", a.get("alt") or "").strip()
        src = a.get("src") or ""
        lazy = a.get("data-src") or a.get("data-lazy-src") or a.get("data-original") or a.get("data-srcset", "").split(" ")[0]
        if lazy and (not src.startswith(("http", "/")) or src.startswith("data:") or "placeholder" in src.lower() or "blank" in src.lower()):
            src = lazy
        best = _best_from_srcset(a.get("srcset") or a.get("data-srcset") or self.picture_srcset)
        if best and (not src or src.startswith("data:") or (a.get("srcset") or self.picture_srcset)):
            src = best
        url = _img_src(self.base, src)
        size_tiny = any(a.get(k, "").isdigit() and int(a[k]) < 60 for k in ("width", "height"))
        decorative = NOT_PICTURES.search((a.get("class") or "") + " " + (src or "")) is not None or a.get("role") == "presentation"
        if url and url in self.seen_imgs:
            return                          # the same picture again (often a hidden copy for another screen size)
        if url and not size_tiny and not decorative and self.pre is None and not self.heading:
            self.seen_imgs.add(url)
            if not "".join(self.buf).strip():
                self.flush()
            self.out.append(("img", url + "\t" + alt))
        elif alt and not size_tiny and not decorative:
            self.buf.append(_esc(f"[image: {alt}]"))

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
            return
        if tag not in VOID and any(t == tag for t, _ in self.stack):
            while self.stack:                 # close it (and anything left open inside it)
                t, hides = self.stack.pop()
                if hides:
                    self.hidden = max(0, self.hidden - 1)
                if t == tag:
                    break
        if tag in ("main", "article") and self.only_main and self.main_depth:
            self.flush(); self.main_depth -= 1
        if tag in SKIP or (self.skip_chrome and tag in SKIP_CHROME):
            if self.skip:
                self.skip -= 1
            return
        if not self.active():
            if tag == "table" and self.tables:
                self.tables.pop()
            return
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            if self.links:
                self._sep()
            else:
                if tag == "h1" and not self.first_h1:
                    self.first_h1 = re.sub(r"\s+", " ", "".join(self.buf)).strip()
                self.flush(); self.heading = 0
        elif tag in ("ul", "ol"):
            if not self.links:
                self.flush()
                if self.lists:
                    self.lists.pop()
                if not self.lists:
                    self.out.append(("sep", ""))
        elif tag == "li":
            if not self._sep():
                self.flush()
        elif tag == "blockquote":
            self.flush(); self.quote = max(0, self.quote - 1)
        elif tag == "pre" and self.pre is not None:
            code = "".join(self.pre).strip("\n")
            self.pre = None
            fence = "~~~~" if "```" in code else "```"
            self.out.append(("p", f"{fence}\n{code}\n{fence}"))
        elif tag == "a" and self.links:
            href, start, card = self.links.pop()
            text = re.sub(r"^(\s*·\s*)+|(\s*·\s*)+$", "", "".join(self.buf[start:]))
            if href and text.strip() and "](" not in text:
                del self.buf[start:]
                label = re.sub(r"\s+", " ", text).strip()
                self.buf.append(f"[{label}](<{href}>)" if " " in href else f"[{label}]({href})")
            if card:                        # a card (a link wrapping a picture, title and label) is its own line
                self.flush()
        elif tag in ("b", "strong") and self.pre is None and not self.heading:
            self._close_mark("**")
        elif tag in ("i", "em") and self.pre is None:
            self._close_mark("*")
        elif tag in ("td", "th") and self.tables:
            self.flush()
            tb = self.tables[-1]
            cell = self.out[self.cell_start or 0:]
            if any(k == "img" for k, _ in cell):
                tb["layout"] = True
            tb["row"].append(" ".join(s for k, s in cell if k in ("p", "li", "cap")))
            self.cell_start = None
        elif tag == "tr" and self.tables:
            self.flush()
            tb = self.tables[-1]
            if any(c.strip() for c in tb["row"]):
                tb["rows"].append(tb["row"])
            tb["row"] = []
        elif tag == "table" and self.tables:
            self.flush()
            tb = self.tables.pop()
            rows = tb["rows"]
            cols = max((len(r) for r in rows), default=0)
            cells = [c for r in rows for c in r]
            # a real table of data: several rows and columns of short text. Anything else is page layout
            # (very common in emails), so its contents stay as ordinary paragraphs.
            data = (not tb["layout"] and len(rows) >= 2 and cols >= 2 and cols <= 8
                    and max((len(re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", c)) for c in cells), default=0) <= 120)
            if data:
                del self.out[tb["start"]:]
                self.out.append(("table", "\x1f".join("\x1e".join(r + [""] * (cols - len(r))) for r in rows) + ("\x1d" if tb["head"] else "")))
        elif tag in ("figcaption", "caption"):
            self.flush(); self.caption = max(0, self.caption - 1)
        elif tag == "code" and self.pre is None:
            self.buf.append("`"); self.in_code = False
        elif tag in BLOCKS or tag in ("tr", "table"):
            if not self._sep():
                self.flush()

    def _close_mark(self, mark):
        """Close **bold** / *italic*, or drop the opening mark if nothing was inside it."""
        for i in range(len(self.buf) - 1, -1, -1):
            if self.buf[i] == mark:
                inner = "".join(self.buf[i + 1:])
                if not inner.strip():
                    del self.buf[i]
                    return
                # markers must hug the words: "** word **" wouldn't show as bold
                lead, trail = inner[: len(inner) - len(inner.lstrip())], inner[len(inner.rstrip()):]
                self.buf[i:] = [lead, mark, inner.strip(), mark, trail]
                return

    def handle_data(self, data):
        if self.in_title:
            self.title += data
            return
        if not self.active():
            return
        if self.pre is not None:
            self.pre.append(data)
            return
        text = re.sub(r"\s+", " ", data)
        if not text.strip() and not self.buf:
            return
        self.buf.append(text.replace("`", "'") if self.in_code else _esc(text))

    def result(self):
        self.flush()
        while self.tables:
            self.tables.pop()
        return self.out


def html_to_blocks(source, base_url=""):
    """Returns (title, blocks) where blocks are (kind, text): kind p/li/img/sep. Headings are p starting with #."""
    only_main = bool(re.search(r"<(main|article)\b", source, re.I))
    for only_main_try, chrome_try in ((only_main, True), (False, True), (False, False)):
        p = _MD(base_url, only_main_try, chrome_try)
        try:
            p.feed(source)
            p.close()
        except Exception:
            pass
        blocks = p.result()
        text = "".join(t for _, t in blocks)
        if len(text.strip()) > 40 or (only_main_try is False and chrome_try is False):
            break
    title = re.sub(r"\s+", " ", _html.unescape(p.title)).strip() or p.first_h1
    out, n = [], 0
    for b in blocks:
        n += len(b[1])
        if n > MAX_PAGE:
            out.append(("p", "*The page continues; it was cut here to keep things fast. OPEN OUTSIDE shows the rest.*"))
            break
        out.append(b)
    return title, out


def blocks_to_markdown(blocks):
    parts, prev = [], None
    for kind, t in blocks:
        if kind == "img":
            alt = t.split("\t", 1)[1]
            if not alt:
                continue
            kind, t = "p", _esc(f"[image: {alt}]")
        if kind == "sep":
            prev = "sep"
            continue
        if kind == "table":
            rows = [r.split("\x1e") for r in t.rstrip("\x1d").split("\x1f")]
            lines = ["| " + " | ".join(c.replace("|", "/") for c in rows[0]) + " |", "|" + "---|" * len(rows[0])]
            lines += ["| " + " | ".join(c.replace("|", "/") for c in r) + " |" for r in rows[1:]]
            kind, t = "p", "\n".join(lines)
        if kind == "cap":
            kind, t = "p", f"*{t}*"
        parts.append(("\n" if kind == "li" and prev == "li" else "\n\n") + t if parts else t)
        prev = kind
    md = "".join(parts).strip()
    return re.sub(r"\n{3,}", "\n\n", md)


def html_to_markdown(source, base_url=""):
    """Returns (title, markdown) - shortened, for the AI."""
    title, blocks = html_to_blocks(source, base_url)
    md = blocks_to_markdown(blocks)
    if len(md) > MAX_MD:
        cut = md.rfind("\n\n", 0, MAX_MD)
        md = md[: cut if cut > MAX_MD // 2 else MAX_MD] + "\n\n---\n*The page continues; it was cut here to keep things fast. Press [OPEN OUTSIDE] to read the rest in your normal browser.*"
    return title, md


def _decode(raw, header_charset):
    cands = []
    if header_charset:
        cands.append(header_charset)
    m = re.search(rb"<meta[^>]+charset=[\"']?\s*([\w-]+)", raw[:4096], re.I)
    if m:
        cands.append(m.group(1).decode("ascii", "ignore"))
    cands.append("utf-8")
    for c in cands:
        try:
            return raw.decode(c)
        except (LookupError, UnicodeDecodeError):
            continue
    return raw.decode("utf-8", "replace")


def _inflate(raw, enc):
    enc = (enc or "").lower()
    if "gzip" in enc:
        return zlib.decompressobj(16 + zlib.MAX_WBITS).decompress(raw, MAX_BYTES * 3)
    if "deflate" in enc:
        try:
            return zlib.decompressobj().decompress(raw, MAX_BYTES * 3)
        except zlib.error:
            return zlib.decompressobj(-zlib.MAX_WBITS).decompress(raw, MAX_BYTES * 3)
    return raw


def load_page(url, timeout=TIMEOUT):
    """Fetch and convert. Always returns a dict: url, title, markdown, blocks, error (None or text)."""
    page = _load_page(url, timeout)
    if page.get("blocks") is None:
        page["blocks"] = [("p", page["markdown"])]
    return page


def _load_page(url, timeout):
    page = {"url": url, "title": "", "markdown": "", "error": None, "blocks": None}
    if not str(url).startswith(("http://", "https://")):
        page["error"] = "Only http and https pages can be opened."
        page["markdown"] = "**Only http and https pages can be opened here.**"
        return page
    def request(flip):
        return urllib.request.Request(url, headers={
            "User-Agent": ua_for(url, flip), "Accept": "text/html,application/xhtml+xml,text/plain;q=0.8,*/*;q=0.5",
            "Accept-Language": "en;q=0.9", "Accept-Encoding": "gzip, deflate"})
    status_note, body_resp = "", None
    try:
        try:
            body_resp = urllib.request.urlopen(request(False), timeout=timeout)
        except urllib.error.HTTPError as e:
            if e.code not in (403, 429):
                raise
            body_resp = urllib.request.urlopen(request(True), timeout=timeout)   # blocked: try saying it differently
    except urllib.error.HTTPError as e:
        body_resp, status_note = e, f"> **HTTP {e.code} {e.reason}**\n\n"
    except urllib.error.URLError as e:
        page["error"] = f"Could not connect: {e.reason}"
        page["markdown"] = f"**Could not connect to this page.**\n\n{_esc(str(e.reason))}"
        return page
    except Exception as e:
        page["error"] = str(e)
        page["markdown"] = f"**Could not load this page.**\n\n{_esc(str(e))}"
        return page
    try:
        with body_resp as r:
            ctype = r.headers.get_content_type() if r.headers else "text/html"
            charset = r.headers.get_content_charset() if r.headers else None
            enc = r.headers.get("Content-Encoding", "") if r.headers else ""
            page["url"] = r.geturl() if hasattr(r, "geturl") else url
            raw = r.read(MAX_BYTES + 1)
    except Exception as e:
        page["error"] = str(e)
        page["markdown"] = f"**The page stopped loading.**\n\n{_esc(str(e))}"
        return page
    try:
        raw = _inflate(raw[:MAX_BYTES], enc)
    except Exception:
        pass
    if ctype in ("text/html", "application/xhtml+xml") or not ctype:
        page["title"], page["blocks"] = html_to_blocks(_decode(raw, charset), page["url"])
        md = blocks_to_markdown(page["blocks"])
        page["markdown"] = md[:MAX_MD]
        if not page["blocks"]:
            page["blocks"] = [("p", "*This page has no text I can show. It probably needs JavaScript: press O to open it outside.*")]
        if not page["markdown"].strip():
            page["markdown"] = "*This page has no text I can show. It probably needs JavaScript. Use [open externally].*"
    elif ctype.startswith("text/") or ctype in ("application/json", "application/xml", "application/javascript"):
        text = _decode(raw, charset)[:MAX_MD]
        fence = "~~~~" if "```" in text else "```"
        page["markdown"] = f"{fence}\n{text}\n{fence}"
        page["title"] = page["url"].rsplit("/", 1)[-1] or page["url"]
    else:
        page["markdown"] = f"**This is a {_esc(ctype)} file, which can't be shown in the terminal.** Use [open externally]."
        page["title"] = page["url"].rsplit("/", 1)[-1] or page["url"]
    page["markdown"] = status_note + page["markdown"]
    if page["blocks"] is None:
        page["blocks"] = [("p", page["markdown"])]
    elif status_note:
        page["blocks"].insert(0, ("p", status_note.strip()))
    return page


def fetch_bytes(url, limit=3_000_000, timeout=8):
    """Download a picture (or decode a data: URI). Returns bytes or None."""
    if url.startswith("data:image/"):
        import base64
        try:
            return base64.b64decode(url.split(",", 1)[1])[:limit]
        except Exception:
            return None
    try:
        req = urllib.request.Request(url, headers={"User-Agent": ua_for(url), "Accept": "image/avif,image/webp,image/png,image/jpeg,*/*;q=0.5"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            if not (r.headers.get_content_type() or "").startswith("image/"):
                return None
            data = r.read(limit + 1)
            return data if len(data) <= limit else None
    except Exception:
        return None


# ---------------------------------------------------------------- web search (DuckDuckGo, no account, no key)
class _DDG(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.results, self.cur, self.mode = [], None, None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = a.get("class", "") or ""
        if tag == "a" and "result__a" in cls:
            href = _clean_href("https://duckduckgo.com/", a.get("href"))
            self.cur = {"title": "", "url": href or "", "snippet": ""}
            self.results.append(self.cur)
            self.mode = "title"
        elif tag in ("a", "div") and "result__snippet" in cls and self.cur is not None:
            self.mode = "snippet"

    def handle_endtag(self, tag):
        if tag in ("a", "div"):
            self.mode = None

    def handle_data(self, data):
        if self.cur is not None and self.mode:
            self.cur[self.mode] += data


def search(query, n=10, timeout=10, years=None):
    """Top web results: [{title, url, snippet}]. years=(from, to) asks the search engine for pages from those years."""
    from armstrong.services.music import country
    region = {"GB": "uk-en", "US": "us-en", "IE": "ie-en", "AU": "au-en", "CA": "ca-en", "NZ": "nz-en", "IN": "in-en", "DE": "de-de",
              "FR": "fr-fr", "ES": "es-es", "IT": "it-it", "NL": "nl-nl"}.get(country(), "wt-wt")
    params = {"q": query, "kl": region}
    if years:
        params["df"] = f"{years[0]}-01-01..{years[1]}-12-31"
    url = "https://html.duckduckgo.com/html/?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en;q=0.9"})
    page = urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8", "replace")
    p = _DDG()
    p.feed(page)
    out = []
    for r in p.results:
        r = {k: re.sub(r"\s+", " ", v).strip() for k, v in r.items()}
        if r["url"].startswith("http") and r["title"] and "duckduckgo.com/y.js" not in r["url"]:
            out.append(r)
        if len(out) >= n:
            break
    return out


def page_text(url, limit=6000):
    """Readable text of a page, for the AI to read."""
    p = load_page(url)
    text = re.sub(r"\]\([^)]*\)", "]", p["markdown"]).replace("\\", "")
    return (p["title"] + "\n\n" if p["title"] else "") + text[:limit]


# ---------------------------------------------------------------- research: sources with checked publication dates
_DATE_RES = [
    re.compile(r"<meta[^>]+(?:property|name|itemprop)=[\"'](?:article:published_time|og:published_time|datePublished|date|pubdate|publishdate|"
               r"publish-date|dc\.date|dc\.date\.issued|dcterms\.date|sailthru\.date|parsely-pub-date|cXenseParse:recs:publishtime)[\"'][^>]*?"
               r"content=[\"']([^\"']+)", re.I),
    re.compile(r"<meta[^>]+content=[\"']([^\"']+)[\"'][^>]*?(?:property|name|itemprop)=[\"'](?:article:published_time|datePublished|date|pubdate)[\"']", re.I),
    re.compile(r"[\"']datePublished[\"']\s*:\s*[\"']([^\"']+)", re.I),
    re.compile(r"<time[^>]+datetime=[\"']([^\"']+)", re.I),
]


def _ymd(text):
    m = re.search(r"((?:19|20)\d{2})(?:[-/.](\d{1,2})(?:[-/.](\d{1,2}))?)?", text or "")
    if not m:
        return None
    y, mo, d = m.group(1), m.group(2), m.group(3)
    return y + (f"-{int(mo):02d}" if mo and 1 <= int(mo) <= 12 else "") + (f"-{int(d):02d}" if d and mo and 1 <= int(d) <= 31 else "")


def page_date(html, url=""):
    """When a page says it was published (from its meta tags or structured data), or from a /2009/05/ style address."""
    head = html[:200_000]
    for rx in _DATE_RES:
        m = rx.search(head)
        if m and _ymd(m.group(1)):
            return _ymd(m.group(1))
    m = re.search(r"/((?:19|20)\d{2})/(\d{1,2})/", url)
    return _ymd(f"{m.group(1)}-{m.group(2)}") if m else None


def fetch_html(url, timeout=8, limit=600_000):
    def req(flip):
        return urllib.request.Request(url, headers={"User-Agent": ua_for(url, flip), "Accept": "text/html,*/*;q=0.5",
                                                    "Accept-Language": "en;q=0.9", "Accept-Encoding": "gzip, deflate"})
    try:
        try:
            r = urllib.request.urlopen(req(False), timeout=timeout)
        except urllib.error.HTTPError as e:
            if e.code not in (403, 429):
                raise
            r = urllib.request.urlopen(req(True), timeout=timeout)
        with r:
            raw = _inflate(r.read(limit), r.headers.get("Content-Encoding", ""))
            return _decode(raw, r.headers.get_content_charset())
    except Exception:
        return ""


def research(topic, count=3, start=None, end=None):
    """Find sources on a topic, open each one and check when it was published.
    Returns (matches, others): lists of {title, url, date, excerpt}; matches fall inside the years asked for."""
    from concurrent.futures import ThreadPoolExecutor
    years = (int(start), int(end)) if start and end else None
    hits = search(topic, 20, years=years)
    if years and len(hits) < 6:                              # the engine ignored the date filter: widen the net
        hits += [h for h in search(f"{topic} {years[0]}", 12) if h["url"] not in {x["url"] for x in hits}]

    def look(h):
        html = fetch_html(h["url"])
        date = page_date(html, h["url"]) if html else None
        excerpt = h.get("snippet", "")
        if html:
            title, blocks = html_to_blocks(html, h["url"])
            paras = [re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", t).replace("\\", "") for k, t in blocks if k == "p" and len(t) > 80 and not t.startswith(("#", "```"))]
            excerpt = (paras[0][:220] + "...") if paras else excerpt
            h = dict(h, title=title or h["title"])
        return dict(h, date=date, excerpt=excerpt)

    with ThreadPoolExecutor(6) as ex:
        checked = list(ex.map(look, hits[:16]))
    if not years:
        return checked[:count], []
    inside = [c for c in checked if c["date"] and years[0] <= int(c["date"][:4]) <= years[1]]
    others = [c for c in checked if c not in inside]
    return inside[:count], others[:count]
