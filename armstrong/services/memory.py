"""ARMSTRONG's memory: short facts about you, kept only on this computer.

Stored in your private ARMSTRONG folder as memory.json. On Windows the contents are encrypted with your Windows login
(the same protection as your saved passwords), so another account on this PC can't read them. Nothing is sent anywhere:
the few memories that matter for a message are added to the AI's instructions on this computer only.
"""
import base64
import json
import math
import re
import threading
import time
import uuid

from armstrong.core import store

FILE = "memory.json"
MAX_ITEMS = 2000           # far more than anyone needs; keeps the file small (about 0.4 MB at most)
MAX_LEN = 300              # one memory is a sentence, not an essay
ALL_UNDER = 15             # with this few memories, all of them go to the AI (cheap); above it, only the relevant ones
TOP_K = 8
EMBED_MODEL = "nomic-embed-text"

_lock = threading.RLock()

# ---------------------------------------------------------------- settings
def settings():
    m = store.get("memory", {}) or {}
    return {"enabled": m.get("enabled", True), "auto": m.get("auto", True), "smart": m.get("smart", False)}


def enabled():
    return settings()["enabled"]


def auto_allowed(model=""):
    """Can the AI save memories by itself? Only bigger models: tiny ones save junk."""
    if not (enabled() and settings()["auto"]):
        return False
    if not model:
        from armstrong.services import brain
        if brain.active():
            return True                   # ARMSTRONG's own engine saves memories with its main model (9B)
    return not small_model(model or store.get("model") or "")


def small_model(model):
    m = model.lower()
    return bool(re.search(r"[:\-_](0\.5|0\.6|1|1\.5|1\.7|1\.8|2)b\b", m))


# ---------------------------------------------------------------- storage (encrypted on Windows)
def _load():
    raw = store.read_json(FILE, None)
    if not raw:
        return []
    try:
        if isinstance(raw, dict) and raw.get("enc", "").startswith("dpapi:"):
            data = json.loads(store._dpapi(base64.b64decode(raw["enc"][6:]), False))
        elif isinstance(raw, dict) and "items" in raw:
            data = raw["items"]
        else:
            data = raw
        return [x for x in data if isinstance(x, dict) and x.get("text")]
    except Exception:
        return []


def _save(items):
    items = items[-MAX_ITEMS:]
    if store.WIN:
        blob = store._dpapi(json.dumps(items, ensure_ascii=False).encode(), True)
        store.write_json(FILE, {"v": 1, "enc": "dpapi:" + base64.b64encode(blob).decode()})
    else:
        store.write_json(FILE, {"v": 1, "items": items})


def all_items():
    with _lock:
        return _load()


# ---------------------------------------------------------------- words
_STOP = set("""a an the and or but if then so to of in on at by for with from up down out over into onto about as is am are was were be been
being do does did doing have has had having i me my mine myself you your yours we us our they them their he him his she her it its this
that these those there here what which who whom whose when where why how all any both each few more most other some such no nor not only
own same than too very can will just should now really like likes liked get got gets want wants please tell know remember forget
think thing things stuff something anything also yeah yes ok okay""".split())


def _stem(w):
    for suf in ("ing", "ed", "es", "s"):
        if len(w) > len(suf) + 2 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def words(text):
    return [_stem(w) for w in re.findall(r"[a-z0-9']+", str(text).lower().replace("'s", "")) if w not in _STOP and len(w) > 1]


def _norm(text):
    return " ".join(re.findall(r"[a-z0-9]+", str(text).lower()))


def _similar(a, b):
    wa, wb = set(words(a)), set(words(b))
    if not wa or not wb:
        return _norm(a) == _norm(b)
    return len(wa & wb) / len(wa | wb)


def _same_fact(old, new, score):
    """Is 'new' an update of 'old'? Only when nearly identical, or when just the numbers changed
    ('lights at 30%' -> 'lights at 40%'). 'Mum's birthday is 4 March' and 'Dad's birthday is 4 March' stay separate."""
    if score >= 0.85:
        return True
    diff = set(words(old)) ^ set(words(new))
    return score >= 0.5 and bool(diff) and all(any(c.isdigit() for c in w) for w in diff)


# ---------------------------------------------------------------- add / change / remove
def clean_text(text):
    t = " ".join(str(text).split()).strip().strip('"').strip()
    t = re.sub(r"^(please\s+)?(remember|note|don't forget|dont forget)( that)?[:,]?\s+", "", t, flags=re.I)
    t = t[:MAX_LEN].rstrip()
    if t and t[-1] not in ".!?":
        t += "."
    return t[:1].upper() + t[1:] if t else t


def add(text, source="you"):
    """Save a memory. A near-duplicate replaces the old one (so 'lights at 40%' updates 'lights at 30%').
    Returns (item, 'added' | 'updated' | 'same')."""
    t = clean_text(text)
    if len(t) < 3:
        return None, "empty"
    with _lock:
        items = _load()
        for it in items:
            if _norm(it["text"]) == _norm(t):
                return it, "same"
        best, score = None, 0.0
        for it in items:
            s = _similar(it["text"], t)
            if s > score:
                best, score = it, s
        now = time.strftime("%Y-%m-%d %H:%M")
        if best is not None and _same_fact(best["text"], t, score):
            best.update(text=t, updated=now, source=source)
            best.pop("vec", None)
            _save(items)
            return best, "updated"
        it = {"id": uuid.uuid4().hex[:8], "text": t, "created": now, "source": source}
        items.append(it)
        _save(items)
        return it, "added"


def update(mid, text):
    t = clean_text(text)
    with _lock:
        items = _load()
        for it in items:
            if it["id"] == mid:
                it.update(text=t, updated=time.strftime("%Y-%m-%d %H:%M"))
                it.pop("vec", None)
                _save(items)
                return it
    return None


def remove(mid):
    with _lock:
        items = _load()
        keep = [it for it in items if it["id"] != mid]
        if len(keep) == len(items):
            return False
        _save(keep)
        return True


def find(text_or_number):
    """The memory meant by a list number ('3') or by some of its words ('the lights one')."""
    items = all_items()
    q = str(text_or_number).strip()
    if q.isdigit():
        i = int(q)
        return items[i - 1] if 1 <= i <= len(items) else None
    qw = set(words(q))
    if not qw:
        return None
    scored = sorted(((len(qw & set(words(it["text"]))) / len(qw), it) for it in items), key=lambda x: -x[0])
    return scored[0][1] if scored and scored[0][0] >= 0.5 else None


def forget(text_or_number):
    it = find(text_or_number)
    return it if it and remove(it["id"]) else None


def clear():
    with _lock:
        _save([])


# ---------------------------------------------------------------- recall
def _embed(texts):
    """Vectors from the small helper model in Ollama, or None if it isn't installed."""
    try:
        from armstrong.services import models
        import urllib.request
        req = urllib.request.Request(models.host() + "/api/embed", data=json.dumps({"model": EMBED_MODEL, "input": texts, "keep_alive": "5m"}).encode(),
                                     headers={"Content-Type": "application/json"})
        with models.open_local(req, timeout=20) as r:
            return json.loads(r.read())["embeddings"]
    except Exception:
        return None


def smart_ready():
    try:
        from armstrong.services import models
        return any(m.split(":")[0] == EMBED_MODEL for m in models.installed())
    except Exception:
        return False


def _cos(a, b):
    num = sum(x * y for x, y in zip(a, b))
    den = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return num / den if den else 0.0


def relevant(message, k=TOP_K):
    """The memories worth giving the AI for this message: all of them when there are only a few,
    otherwise the best matches plus the two newest."""
    if not enabled():
        return []
    items = all_items()
    if len(items) <= ALL_UNDER:
        return [it["text"] for it in items]
    scores = {it["id"]: 0.0 for it in items}
    # word match, rarer words count for more
    qw = set(words(message))
    if qw:
        df = {}
        for it in items:
            for w in set(words(it["text"])):
                df[w] = df.get(w, 0) + 1
        n = len(items)
        for it in items:
            iw = set(words(it["text"]))
            scores[it["id"]] += sum(math.log(1 + n / df[w]) for w in qw & iw)
    # meaning match, if smart recall is on and its helper model is installed
    if settings()["smart"] and smart_ready():
        with _lock:
            items = _load()
            missing = [it for it in items if not it.get("vec")]
            if missing:
                vecs = _embed([it["text"] for it in missing])
                if vecs:
                    for it, v in zip(missing, vecs):
                        it["vec"] = [round(x, 5) for x in v]
                    _save(items)
        qv = _embed([message])
        if qv:
            for it in items:
                if it.get("vec"):
                    s = _cos(qv[0], it["vec"])
                    if s > 0.45:
                        scores[it["id"]] += s * 6
    ranked = [it for it in sorted(items, key=lambda it: -scores[it["id"]]) if scores[it["id"]] > 0][:k]
    for it in items[-2:]:
        if it not in ranked:
            ranked.append(it)
    return [it["text"] for it in ranked]


def prompt_block(message):
    mem = relevant(message)
    if not mem:
        return ""
    return ("Things you remember about the user (from earlier conversations; use them naturally when they help, don't list them, "
            "and never mention this note). Ones the user typed are in their words, so 'I' and 'my' mean the user:\n" + "\n".join(f"- {m}" for m in mem))


def stats():
    items = all_items()
    try:
        size = store.path(FILE).stat().st_size
    except OSError:
        size = 0
    return len(items), size
