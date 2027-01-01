"""Web mode. 'search <words>' shows an AI overview and the top 5 results; arrow keys + Enter open one in the
page viewer, which shows the whole page (pictures as ASCII art) and scrolls freely. [< BACK] returns."""
import re
import threading
from concurrent.futures import ThreadPoolExecutor, wait
from urllib.parse import urlparse

from rich.style import Style
from rich.text import Text
from textual import on
from textual.binding import Binding
from textual.containers import Horizontal, VerticalScroll
from textual.screen import ModalScreen, Screen
from textual.widgets import ContentSwitcher, Input, OptionList, Static
from textual.widgets.option_list import Option

from armstrong.core import platform as P
from armstrong.core import store, themes
from armstrong.services import web
from armstrong.ui.widgets import Btn

from armstrong.core.pagerender import CITE, INLINE, MAX_PICS, _unesc, inline, render_page, render_table  # noqa: F401


class LinkPicker(ModalScreen):
    DEFAULT_CSS = """
    LinkPicker { align: center middle; }
    #lp-box { width: 80%; height: 70%; }
    #lp-list { height: 1fr; }
    """
    BINDINGS = [Binding("escape", "dismiss(None)", show=False)]

    def __init__(self, links):
        super().__init__()
        self.links = links

    def compose(self):
        with VerticalScroll(id="lp-box", classes="panel"):
            yield Static("LINKS ON THIS PAGE  (enter opens, esc closes)", classes="title")
            yield OptionList(*[Option(Text(f"{label[:70]}  ", style=themes.current()["primary"]) + Text(urlparse(u).netloc, style=themes.current()["dim"]))
                               for u, label in self.links], id="lp-list")

    def on_mount(self):
        self.query_one("#lp-list").focus()

    @on(OptionList.OptionSelected, "#lp-list")
    def _pick(self, e):
        self.dismiss(e.option_index)


class WebScreen(Screen):
    DEFAULT_CSS = """
    #wb-bar { height: 2; margin: 0 0 1 0; }
    #wb-q { width: 1fr; }
    #wb-status { width: auto; max-width: 50; padding: 0 1; }
    #wb-switch { height: 1fr; }
    #wb-over, #wb-page { padding: 0 2; }
    #wb-ai { height: auto; margin: 0 0 1 0; }
    #wb-results { height: auto; }
    #wb-text { height: auto; max-width: 112; }
    #wb-keys { height: 1; }
    """
    BINDINGS = [Binding("escape", "back", show=False), Binding("alt+left", "back", show=False), Binding("backspace", "back", show=False),
                Binding("slash", "find", show=False), Binding("o", "outside", show=False), Binding("l", "links", show=False)]

    def __init__(self, query=None, url=None):
        super().__init__()
        self.start_query, self.start_url = query, url
        self.results, self.stack, self.cache = [], [], {}
        self.page, self.pics, self.links = None, {}, []
        self.gen = self.pgen = 0
        self._ai, self._ai_dirty, self._page_dirty = "", False, False

    def compose(self):
        with Horizontal(id="wb-bar"):
            yield Btn("< BACK", on_press=self.action_back, id="wb-back")
            yield Input(placeholder="search the web, or type an address", id="wb-q")
            yield Static("", id="wb-status", classes="dim", markup=False)
            yield Btn("OPEN OUTSIDE", on_press=self.action_outside)
        with ContentSwitcher(initial="wb-over", id="wb-switch"):
            with VerticalScroll(id="wb-over"):
                yield Static("AI OVERVIEW", classes="title")
                yield Static("", id="wb-ai")
                yield Static("TOP RESULTS", classes="title")
                yield OptionList(id="wb-results")
            with VerticalScroll(id="wb-page"):
                yield Static("", id="wb-text")
        yield Static("", id="wb-keys", classes="dim", markup=False)

    def on_mount(self):
        self.set_interval(0.15, self._tick)
        if self.start_query:
            self.search(self.start_query)
        elif self.start_url:
            self.open_page(self.start_url)

    # ---------------------------------------------------------------- helpers
    def _status(self, text):
        self.query_one("#wb-status", Static).update(text)

    def _keys(self, mode):
        self.query_one("#wb-keys", Static).update(
            "up/down choose   enter open   click [1] for a source   / new search   esc back" if mode == "over" else
            "up/down/pgup/pgdn scroll   L list links   O open outside   esc/backspace back")

    def _show(self, which):
        self.query_one("#wb-switch", ContentSwitcher).current = which
        self._keys("over" if which == "wb-over" else "page")

    def _tick(self):
        if self._ai_dirty:
            self._ai_dirty = False
            self._paint_ai()
        if self._page_dirty:
            self._page_dirty = False
            self._paint_page()

    # ---------------------------------------------------------------- search + overview
    def search(self, q):
        self.gen += 1
        gen = self.gen
        self.query_one("#wb-q", Input).value = q
        self.stack, self.results = [], []
        self.query_one("#wb-results", OptionList).clear_options()
        self._ai = ""
        self._set_ai_note("Searching...")
        self._status("searching...")
        self._show("wb-over")
        self.query_one("#wb-results").focus()
        threading.Thread(target=self._search_worker, args=(q, gen), daemon=True).start()

    def _search_worker(self, q, gen):
        from armstrong.services import ai
        try:
            res = web.search(q, 8)[:5]
        except Exception as e:
            self.app.call_from_thread(self._set_ai_note, f"The search didn't work: {e}")
            self.app.call_from_thread(self._status, "")
            return
        if gen != self.gen:
            return
        self.app.call_from_thread(self._show_results, res, gen)
        if not res:
            return
        problem = ai.overview_problem()
        if problem:
            self.app.call_from_thread(self._set_ai_note, problem)
            return
        self.app.call_from_thread(self._set_ai_note, "Reading the top results...")
        sources = [dict(r) for r in res]
        with ThreadPoolExecutor(3) as ex:
            futs = {ex.submit(web.page_text, r["url"], 1800): r for r in sources[:3]}
            done, _ = wait(futs, timeout=8)
            for f in done:
                try:
                    futs[f]["text"] = f.result()
                except Exception:
                    pass
        if gen != self.gen:
            return

        def on_text(chunk):
            self._ai += chunk
            self._ai_dirty = True
        try:
            ai.overview(q, sources, on_text, cancelled=lambda: gen != self.gen)
        except Exception as e:
            self.app.call_from_thread(self._set_ai_note, f"No AI overview: {e}")
        if gen == self.gen and not self._ai.strip():
            self.app.call_from_thread(self._set_ai_note, "The AI had nothing to add. The results are below.")

    def _set_ai_note(self, text):
        self._ai = ""
        self.query_one("#wb-ai", Static).update(Text(text, style=themes.current()["dim"]))

    def _paint_ai(self):
        t = themes.current()
        out, pos = Text(), 0
        for m in CITE.finditer(self._ai):
            out.append(self._ai[pos:m.start()], t["primary"])
            n = int(m.group(1))
            if 1 <= n <= len(self.results):
                out.append(m.group(0), Style(color=t["secondary"], bold=True) + Style.from_meta({"@click": f"screen.open_result({n - 1})"}))
            else:
                out.append(m.group(0), t["primary"])
            pos = m.end()
        out.append(self._ai[pos:], t["primary"])
        self.query_one("#wb-ai", Static).update(out)

    def _show_results(self, res, gen):
        if gen != self.gen:
            return
        self.results = res
        t = themes.current()
        ol = self.query_one("#wb-results", OptionList)
        ol.clear_options()
        if not res:
            self._set_ai_note("No results.")
        import textwrap
        width = max(40, self.size.width - 10)
        opts = []
        for i, r in enumerate(res, 1):
            txt = Text()
            txt.append(f"{i}. {r['title']}\n", Style(color=t["secondary"], bold=True))
            txt.append(f"   {urlparse(r['url']).netloc}\n", themes.muted(t))
            txt.append("\n".join(textwrap.wrap(r["snippet"][:240], width, initial_indent="   ", subsequent_indent="   ")), t["primary"])
            opts.append(Option(txt, id=str(i - 1)))
            if i < len(res):
                opts.append(None)
        ol.add_options(opts)
        if res:
            ol.highlighted = 0
        self._status(f"{len(res)} results")

    def open_result(self, i):
        if 0 <= i < len(self.results):
            self.stack = []
            self.open_page(self.results[i]["url"])

    @on(OptionList.OptionSelected, "#wb-results")
    def _picked(self, e):
        self.open_result(int(e.option.id))

    # ---------------------------------------------------------------- page viewer
    def open_page(self, url, push=True):
        self.pgen += 1
        gen = self.pgen
        if push:
            self.stack.append(url)
        self._show("wb-page")
        self._status("loading " + (urlparse(url).netloc or url))
        self.query_one("#wb-text", Static).update(Text("Loading...", style=themes.current()["dim"]))
        self.query_one("#wb-page").focus()

        def go():
            page = self.cache.get(url) or web.load_page(url)
            self.app.call_from_thread(self._got_page, page, gen)
        threading.Thread(target=go, daemon=True).start()

    def _got_page(self, page, gen):
        if gen != self.pgen:
            return
        self.cache[page["url"]] = page
        if len(self.cache) > 6:
            self.cache.pop(next(iter(self.cache)))
        self.page, self.pics = page, {}
        self._status((page["title"] or urlparse(page["url"]).netloc)[:48])
        self._paint_page()
        self.query_one("#wb-page").scroll_home(animate=False)
        mode = store.get("web.pictures", "ascii")
        imgs = [(i, s.split("\t", 1)[0]) for i, (k, s) in enumerate(page["blocks"]) if k == "img"]
        if mode == "off" or not imgs:
            return
        from armstrong.services import picture
        if not picture.available():
            self.pics = {i: False for i, _ in imgs}
            self._page_dirty = True
            return
        for i, _ in imgs[MAX_PICS:]:
            self.pics[i] = False
        cols = max(24, min(100, self.size.width - 8))      # wide enough to make out what a picture shows
        t = themes.current()

        def load(item):
            i, src = item
            if gen != self.pgen:
                return
            data = web.fetch_bytes(src)
            art = picture.to_text(data, cols, mode, t["primary"], t["background"]) if data else None
            self.pics[i] = art if art is not None else False
            self._page_dirty = True

        def run():
            with ThreadPoolExecutor(4) as ex:
                list(ex.map(load, imgs[:MAX_PICS]))
        threading.Thread(target=run, daemon=True).start()

    def _paint_page(self):
        if not self.page:
            return
        self.links = []
        t = themes.current()
        txt = render_page(self.page["blocks"], self.pics, t, self.links, store.get("web.pictures", "ascii"),
                          width=max(40, min(110, self.size.width - 8)))
        head = Text()
        if self.page["title"]:
            head.append(self.page["title"] + "\n", Style(color=t["secondary"], bold=True))
        head.append(self.page["url"] + "\n\n", t["dim"])
        self.query_one("#wb-text", Static).update(head + txt)

    def follow(self, i):
        if 0 <= i < len(self.links):
            url = self.links[i][0]
            if url.startswith(("http://", "https://")):
                self.open_page(url)

    # ---------------------------------------------------------------- actions
    def action_back(self):
        if self.query_one("#wb-switch", ContentSwitcher).current == "wb-page":
            self.pgen += 1
            if len(self.stack) > 1:
                self.stack.pop()
                return self.open_page(self.stack[-1], push=False)
            self.stack = []
            if self.results or self.start_query:
                self._show("wb-over")
                self._status(f"{len(self.results)} results")
                self.query_one("#wb-results").focus()
                return
        self.gen += 1
        self.app.pop_screen()

    def action_outside(self):
        if self.query_one("#wb-switch", ContentSwitcher).current == "wb-page" and self.page:
            P.open_external(self.page["url"])
        else:
            ol = self.query_one("#wb-results", OptionList)
            if ol.highlighted_option is not None and ol.highlighted_option.id:
                P.open_external(self.results[int(ol.highlighted_option.id)]["url"])

    def action_find(self):
        q = self.query_one("#wb-q", Input)
        q.focus()
        q.select_all() if hasattr(q, "select_all") else None

    def action_links(self):
        if self.query_one("#wb-switch", ContentSwitcher).current == "wb-page" and self.links:
            self.app.push_screen(LinkPicker(self.links), lambda i: self.follow(i) if i is not None else None)

    @on(Input.Submitted, "#wb-q")
    def _go(self, e):
        v = e.value.strip()
        if not v:
            return
        url = web.normalize_url(v)
        if "duckduckgo.com/html" in url:
            self.search(v)
        else:
            self.stack = []
            self.open_page(url)
