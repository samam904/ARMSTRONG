"""Mailbox mode: every connected account in one list. Arrow keys + Enter open an email in a reader that takes the
right 65% of the screen while the list stays on the left. '/' searches all accounts. Read-only."""
import datetime
import re
import threading

from rich.style import Style
from rich.text import Text
from textual import on
from textual.binding import Binding
from textual.containers import Horizontal, VerticalScroll
from textual.screen import Screen
from textual.widgets import Input, OptionList, Static
from textual.widgets.option_list import Option

from armstrong.core import themes
from armstrong.services import mail
from armstrong.ui.widgets import Btn

from armstrong.core.pagerender import PAGE, URL, linkify, short_date  # noqa: F401


class MailboxScreen(Screen):
    DEFAULT_CSS = """
    #mb-bar { height: 2; margin: 0 0 1 0; }
    #mb-title { width: auto; padding: 0 2 0 1; }
    #mb-q { width: 1fr; max-width: 60; }
    #mb-status { width: 1fr; padding: 0 1; }
    #mb-body { height: 1fr; }
    #mb-list { width: 100%; height: 100%; padding: 0 1; }
    MailboxScreen.-reading #mb-list { width: 35%; }
    #mb-read { width: 65%; height: 100%; padding: 0 2; display: none; }
    MailboxScreen.-reading #mb-read { display: block; }
    #mb-head, #mb-text { height: auto; }
    #mb-keys { height: 1; padding: 0 1; }
    """
    BINDINGS = [Binding("escape", "back", show=False), Binding("slash", "find", show=False), Binding("r", "refresh", show=False),
                Binding("right", "to_reader", show=False), Binding("tab", "swap", show=False, priority=True), Binding("left", "to_list", show=False),
                Binding("s", "save", show=False)]

    def __init__(self):
        super().__init__()
        self.msgs, self.open_key, self.query_text = [], None, ""
        self.links, self.gen, self.rgen, self._loading, self._done = [], 0, 0, False, False

    def compose(self):
        with Horizontal(id="mb-bar"):
            yield Btn("< BACK", on_press=self.action_back)
            yield Static("MAILBOX", id="mb-title", classes="title")
            yield Input(placeholder="search all accounts  ( / )", id="mb-q")
            yield Static("", id="mb-status", classes="dim", markup=False)
            yield Btn("REFRESH", on_press=self.action_refresh)
        with Horizontal(id="mb-body"):
            yield OptionList(id="mb-list")
            with VerticalScroll(id="mb-read", classes="pane-split"):
                yield Static("", id="mb-head")
                yield Static("", id="mb-text")
        yield Static("", id="mb-keys", classes="dim", markup=False)

    def on_mount(self):
        self._keys()
        self.query_one("#mb-list").focus()
        self.load()

    # ---------------------------------------------------------------- list
    def _keys(self):
        self.query_one("#mb-keys", Static).update(
            "enter read   right/tab scroll email   left list   S save files   / search   R refresh   esc close"
            if self.has_class("-reading") else "up/down choose   enter read   / search   R refresh   esc back   (read-only: your mail is never changed)")

    def _status(self, text):
        self.query_one("#mb-status", Static).update(text)

    def load(self, more=False):
        if self._loading or (more and self._done):
            return
        self._loading = True
        if not more:
            self.gen += 1
            self._done = False
        gen, q = self.gen, self.query_text
        before = {}
        if more:
            for m in self.msgs:
                aid, uid = m["key"].split(":")
                before[aid] = min(int(uid), before.get(aid, 10 ** 12))
        self._status(("searching for '%s'..." % q) if q and not more else "loading older mail..." if more else "loading...")

        def go():
            try:
                msgs, errs = mail.gather(PAGE, before=before or None, search=q or None)
            except Exception as e:
                msgs, errs = [], [str(e)]
            self.app.call_from_thread(self._got, msgs, errs, gen, more)
        threading.Thread(target=go, daemon=True).start()

    def _got(self, msgs, errs, gen, more):
        self._loading = False
        if gen != self.gen:
            return
        if more and not msgs:
            self._done = True
        self.msgs = (self.msgs + msgs) if more else msgs
        self._build(keep=more)
        multi = len(mail.accounts()) > 1
        what = f"{len(self.msgs)} results for '{self.query_text}'" if self.query_text else f"{len(self.msgs)} emails" + (f" from {len(mail.accounts())} accounts" if multi else "")
        self._status(what + ("   ! " + "; ".join(errs) if errs else ""))

    def _row(self, m, t, multi):
        t = dict(t, dim=themes.muted(t))
        txt = Text(no_wrap=True, overflow="ellipsis")
        txt.append("* " if m["unread"] else "  ", Style(color=t["secondary"], bold=True))
        txt.append(f"{m['from'][:28]:<29}", Style(color=t["secondary"] if m["unread"] else t["primary"], bold=m["unread"]))
        txt.append(short_date(m["when"]), t["dim"])
        txt.append("\n  " + m["subject"], t["primary"] if m["unread"] else t["dim"] if self.open_key and m["key"] != self.open_key else t["primary"])
        if multi:
            txt.append(f"\n  {m['account']}", t["dim"])
        return txt

    def _build(self, keep=False):
        t = themes.current()
        ol = self.query_one("#mb-list", OptionList)
        hi = ol.highlighted if keep else None
        ol.clear_options()
        multi = len(mail.accounts()) > 1
        opts = []
        for i, m in enumerate(self.msgs):
            opts.append(Option(self._row(m, t, multi), id=m["key"]))
            if i < len(self.msgs) - 1:
                opts.append(None)
        if not opts:
            opts = [Option(Text("No emails match." if self.query_text else "Your inbox is empty.", style=t["dim"]), disabled=True)]
        ol.add_options(opts)
        if self.msgs:
            ol.highlighted = hi if hi is not None and hi < len(self.msgs) else 0

    @on(OptionList.OptionHighlighted, "#mb-list")
    def _moved(self, e):
        if e.option.id and self.msgs and e.option.id == self.msgs[-1]["key"] and len(self.msgs) >= PAGE:
            self.load(more=True)

    @on(OptionList.OptionSelected, "#mb-list")
    def _picked(self, e):
        if e.option.id:
            self.open_mail(e.option.id)

    # ---------------------------------------------------------------- reader
    def open_mail(self, key):
        self.rgen += 1
        gen, self.open_key = self.rgen, key
        self.add_class("-reading")
        self._keys()
        t = themes.current()
        m = next((x for x in self.msgs if x["key"] == key), None)
        self.query_one("#mb-head", Static).update(Text(m["subject"] if m else "", style=Style(color=t["secondary"], bold=True)))
        self.query_one("#mb-text", Static).update(Text("Opening...", style=t["dim"]))
        self.query_one("#mb-read").scroll_home(animate=False)

        def go():
            try:
                e = mail.read(key)
            except Exception as ex:
                e = {"error": str(ex)}
            self.app.call_from_thread(self._show_mail, e, gen)
        threading.Thread(target=go, daemon=True).start()

    def _show_mail(self, e, gen):
        if gen != self.rgen:
            return
        t = themes.current()
        if e.get("error"):
            return self.query_one("#mb-text", Static).update(Text(f"Couldn't open this email: {e['error']}", style=t["alert"]))
        self.links = []
        head = Text()
        head.append(e["subject"] + "\n\n", Style(color=t["secondary"], bold=True))
        for label, val in (("From", e["from"]), ("To", e["to"]), ("Cc", e["cc"]), ("Date", e["date"]), ("Account", e["account"] if len(mail.accounts()) > 1 else "")):
            if val:
                head.append(f"{label + ':':<9}", t["dim"])
                head.append(val + "\n", t["primary"])
        if e["attachments"]:
            head.append(f"{'Files:':<9}", t["dim"])
            head.append(", ".join(f"{a['name']} ({max(1, a['size'] // 1024)} KB)" for a in e["attachments"]), t["secondary"])
            head.append("   press S to save them to Downloads\n", t["dim"])
        head.append("─" * 40, t["dim"])
        self.query_one("#mb-head", Static).update(head)
        if e.get("html"):
            from armstrong.services import web
            from armstrong.ui.webview import render_page
            _, blocks = web.html_to_blocks(e["html"], "")
            body = render_page(blocks, {}, t, self.links, "off", width=max(40, min(110, self.size.width - 8)))
        else:
            body = linkify(e["body"] or "(this email has no text)", Style(color=t["primary"]), t, self.links)
        self.query_one("#mb-text", Static).update(body)
        for m in self.msgs:
            if m["key"] == self.open_key:
                m["unread"] = False          # only on screen; the server is never changed
        self._repaint_open()

    def _repaint_open(self):
        try:
            m = next(x for x in self.msgs if x["key"] == self.open_key)
            self.query_one("#mb-list", OptionList).replace_option_prompt(m["key"], self._row(m, themes.current(), len(mail.accounts()) > 1))
        except Exception:
            pass

    def follow(self, i):
        if 0 <= i < len(self.links):
            from armstrong.ui.webview import WebScreen
            self.app.push_screen(WebScreen(url=self.links[i][0]))

    # ---------------------------------------------------------------- actions
    def action_back(self):
        if self.focused is self.query_one("#mb-q", Input):
            return self.query_one("#mb-list").focus()
        if self.has_class("-reading"):
            self.remove_class("-reading")
            self.open_key = None
            self._keys()
            return self.query_one("#mb-list").focus()
        if self.query_text:
            self.query_text = ""
            self.query_one("#mb-q", Input).value = ""
            return self.load()
        self.app.pop_screen()

    def action_find(self):
        self.query_one("#mb-q", Input).focus()

    def action_refresh(self):
        self.load()

    def action_to_reader(self):
        if self.has_class("-reading"):
            self.query_one("#mb-read").focus()

    def action_to_list(self):
        self.query_one("#mb-list").focus()

    def action_swap(self):
        if self.focused is self.query_one("#mb-q", Input):
            return self.query_one("#mb-list").focus()
        if self.has_class("-reading") and self.focused is self.query_one("#mb-list"):
            self.query_one("#mb-read").focus()
        else:
            self.query_one("#mb-list").focus()

    def action_save(self):
        if not self.open_key:
            return
        key = self.open_key
        self._status("saving attachments...")

        def go():
            try:
                saved = mail.save_attachments(key)
                msg = f"Saved {len(saved)} file(s) to Downloads." if saved else "This email has no attachments."
            except Exception as e:
                msg = f"Couldn't save: {e}"
            self.app.call_from_thread(self._status, msg)
        threading.Thread(target=go, daemon=True).start()

    @on(Input.Submitted, "#mb-q")
    def _search(self, e):
        self.query_text = e.value.strip()
        self.remove_class("-reading")
        self.open_key = None
        self._keys()
        self.query_one("#mb-list").focus()
        self.load()
