"""Read-only email over IMAP (standard library), for any number of accounts. ARMSTRONG never changes,
moves or deletes mail. Gmail, iCloud, Yahoo, Fastmail and most providers work with an 'app password'
(your normal password won't). Passwords are stored encrypted on this computer.

Outlook.com / Hotmail can't be used: Microsoft switched off app-password access for other apps."""
import datetime
import email
import email.header
import email.utils
import imaplib
import re
import ssl
import uuid
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path

from armstrong.core import store

PRESETS = {"gmail.com": "imap.gmail.com", "googlemail.com": "imap.gmail.com", "icloud.com": "imap.mail.me.com", "me.com": "imap.mail.me.com",
           "mac.com": "imap.mail.me.com", "yahoo.com": "imap.mail.yahoo.com", "yahoo.co.uk": "imap.mail.yahoo.com", "aol.com": "imap.aol.com",
           "fastmail.com": "imap.fastmail.com", "gmx.com": "imap.gmx.com", "gmx.co.uk": "imap.gmx.com", "zoho.com": "imap.zoho.com"}
MICROSOFT = ("outlook.", "hotmail.", "live.", "msn.com")
EPOCH = datetime.datetime(1970, 1, 1, tzinfo=datetime.timezone.utc)


def guess_server(address):
    dom = address.split("@")[-1].lower()
    return PRESETS.get(dom, "imap." + dom)


def is_microsoft(address):
    return address.split("@")[-1].lower().startswith(MICROSOFT)


# ---------------------------------------------------------------- accounts
def accounts():
    return list(store.get("mail_accounts") or [])


def add_account(address, password, server="", port=993):
    acct = {"id": uuid.uuid4().hex[:8], "address": address.strip(), "server": server.strip() or guess_server(address), "port": int(port or 993)}
    store.set_secret("mail:" + acct["id"], password)
    cur = store.read_json("settings.json", {}) or {}
    cur["mail_accounts"] = [a for a in accounts() if a["address"].lower() != acct["address"].lower()] + [acct]
    cur["mail_enabled"] = True
    store.write_json("settings.json", cur)
    return acct


def remove_account(acct_id):
    cur = store.read_json("settings.json", {}) or {}
    cur["mail_accounts"] = [a for a in accounts() if a["id"] != acct_id]
    store.write_json("settings.json", cur)
    store.set_secret("mail:" + acct_id, "")


def _ready():
    return [a for a in accounts() if store.get_secret("mail:" + a["id"])]


def configured():
    return bool(store.get("mail_enabled") and _ready())


# ---------------------------------------------------------------- IMAP
def _dec(v):
    out = []
    for part, enc in email.header.decode_header(v or ""):
        try:
            out.append(part.decode(enc or "utf-8", "replace") if isinstance(part, bytes) else part)
        except LookupError:
            out.append(part.decode("utf-8", "replace"))
    return re.sub(r"\s+", " ", "".join(out)).strip()


def _connect(acct):
    # Python's imaplib does NOT check the server's certificate unless told to: always verify it, so nobody on
    # the network (e.g. public Wi-Fi) can pretend to be your mail server and catch the password
    m = imaplib.IMAP4_SSL(acct["server"], int(acct.get("port", 993)), ssl_context=ssl.create_default_context(), timeout=20)
    m.login(acct["address"], store.get_secret("mail:" + acct["id"]))
    m.select("INBOX", readonly=True)
    return m


def test(acct):
    m = _connect(acct)
    try:
        _, data = m.uid("search", None, "ALL")
        return len(data[0].split())
    finally:
        m.logout()


def _search(m, unread_only=False, search=None):
    if search:
        words = re.sub(r'["\\\r\n]', " ", search).strip()[:80]
        if words.isascii():
            _, data = m.uid("search", None, "TEXT", f'"{words}"')
        else:
            m.literal = words.encode("utf-8")
            _, data = m.uid("search", "CHARSET", "UTF-8", "TEXT")
    else:
        _, data = m.uid("search", None, "UNSEEN" if unread_only else "ALL")
    return sorted((int(x) for x in data[0].split()), reverse=True)


def _parse_headers(acct, data):
    """One FETCH response for many messages -> list of header dicts."""
    recs, cur = [], None
    for item in data:
        if isinstance(item, tuple):
            cur = [item[0], item[1]]
            recs.append(cur)
        elif isinstance(item, bytes) and cur is not None:
            cur[0] += item                                 # some servers send FLAGS after the headers
    out = []
    for meta, raw in recs:
        mu = re.search(rb"UID (\d+)", meta)
        if not mu:
            continue
        h = email.message_from_bytes(raw)
        name, addr = email.utils.parseaddr(_dec(h.get("From")))
        try:
            when = email.utils.parsedate_to_datetime(h.get("Date"))
            when = when if when.tzinfo else when.replace(tzinfo=datetime.timezone.utc)
        except Exception:
            when = None
        out.append({"key": f"{acct['id']}:{int(mu.group(1))}", "uid": str(int(mu.group(1))), "account": acct["address"], "from": name or addr, "addr": addr,
                    "subject": _dec(h.get("Subject")) or "(no subject)", "when": when, "date": (h.get("Date") or "")[:22],
                    "unread": b"\\Seen" not in meta})
    return out


def headers(acct, count=40, before=None, unread_only=False, search=None):
    """Newest `count` messages (older than uid `before`) of one account."""
    m = _connect(acct)
    try:
        uids = [u for u in _search(m, unread_only, search) if before is None or u < int(before)][:count]
        if not uids:
            return []
        _, data = m.uid("fetch", ",".join(map(str, uids)), "(UID FLAGS BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
        return _parse_headers(acct, data)
    finally:
        m.logout()


def gather(count=40, before=None, unread_only=False, search=None, only=None):
    """All accounts at once (in parallel). before = {account id: oldest uid already shown}.
    Returns (messages newest first, errors)."""
    accts = [a for a in _ready() if not only or a["id"] in only]
    out, errs = [], []

    def one(a):
        try:
            return headers(a, count, (before or {}).get(a["id"]), unread_only, search), None
        except Exception as e:
            return [], f"{a['address']}: {e}"
    with ThreadPoolExecutor(max(1, min(4, len(accts)))) as ex:
        for msgs, err in ex.map(one, accts):
            out += msgs
            if err:
                errs.append(err)
    out.sort(key=lambda x: x["when"] or EPOCH, reverse=True)
    return out, errs


def inbox(n=10, unread_only=False, search=None):
    """Newest emails across all accounts (for the 'mail' commands and the AI)."""
    if not configured():
        raise RuntimeError("Email isn't set up. Open Settings > Mail & games.")
    msgs, errs = gather(n, unread_only=unread_only, search=search)
    if not msgs and errs:
        raise RuntimeError(errs[0])
    return msgs[:n]


class _Txt(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.skip = [], 0

    def handle_starttag(self, tag, a):
        if tag in ("script", "style", "head"):
            self.skip += 1
        if tag in ("br", "p", "div", "tr", "li", "h1", "h2", "h3"):
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head") and self.skip:
            self.skip -= 1

    def handle_data(self, d):
        if not self.skip:
            self.out.append(d)


def _fetch_raw(key):
    acct_id, uid = key.split(":", 1)
    acct = next((a for a in accounts() if a["id"] == acct_id), None)
    if not acct:
        raise RuntimeError("That account was removed.")
    m = _connect(acct)
    try:
        _, msg = m.uid("fetch", uid.encode(), "(BODY.PEEK[])")
        return acct, next((x[1] for x in msg if isinstance(x, tuple)), b"")
    finally:
        m.logout()


def read(key, limit=200_000):
    """The whole email. key = 'account:uid' (from a list). Returns from, to, cc, date, subject, text, html, attachments."""
    if ":" not in str(key):
        key = f"{_ready()[0]['id']}:{key}"
    acct, raw = _fetch_raw(key)
    e = email.message_from_bytes(raw)
    text, html, files = None, None, []
    for part in e.walk():
        if part.get_content_maintype() == "multipart":
            continue
        fname = part.get_filename()
        if fname or (part.get("Content-Disposition") or "").lower().startswith("attachment"):
            payload = part.get_payload(decode=True) or b""
            files.append({"name": _dec(fname) or "attachment", "size": len(payload)})
            continue
        payload = part.get_payload(decode=True) or b""
        try:
            body = payload.decode(part.get_content_charset() or "utf-8", "replace")
        except LookupError:
            body = payload.decode("utf-8", "replace")
        if part.get_content_type() == "text/plain" and text is None:
            text = body
        elif part.get_content_type() == "text/html" and html is None:
            html = body
    plain = text
    if plain is None and html:
        p = _Txt(); p.feed(html); plain = "".join(p.out)
    plain = re.sub(r"\n{3,}", "\n\n", (plain or "").replace("\r", "")).strip()
    return {"from": _dec(e.get("From")), "to": _dec(e.get("To")), "cc": _dec(e.get("Cc")), "date": e.get("Date", ""),
            "subject": _dec(e.get("Subject")) or "(no subject)", "account": acct["address"], "body": plain[:limit],
            "text": (text or "")[:limit], "html": (html or "")[:limit * 2] if not text else "", "attachments": files}


def save_attachments(key, folder=None):
    """Save an email's attachments to the Downloads folder. Returns the paths."""
    _, raw = _fetch_raw(key)
    folder = Path(folder or (Path.home() / "Downloads"))
    folder.mkdir(parents=True, exist_ok=True)
    saved = []
    for part in email.message_from_bytes(raw).walk():
        fname = part.get_filename()
        if not fname or part.get_content_maintype() == "multipart":
            continue
        name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", _dec(fname)).strip(". ") or "attachment"
        dest, n = folder / name, 1
        while dest.exists():
            dest, n = folder / f"{Path(name).stem} ({n}){Path(name).suffix}", n + 1
        dest.write_bytes(part.get_payload(decode=True) or b"")
        saved.append(str(dest))
    return saved
