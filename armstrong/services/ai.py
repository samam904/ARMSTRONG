"""Chat with the local model, streaming, with tool calling: through ARMSTRONG's own engine (llama.cpp, see brain.py)
when it's set up, otherwise through Ollama's HTTP API. No extra libraries."""
import datetime
import json
import urllib.error
import urllib.request

from armstrong.core import store
from armstrong.services import models


def spelling():
    from armstrong.services.music import country
    return "British" if country() in ("GB", "IE", "AU", "NZ", "ZA", "IN") else "American"


def system_prompt(tools_on, memory_note="", can_remember=False):
    s = store.settings()
    bot, user = s["bot_name"] or "ARMSTRONG", s.get("user_name") or ""
    # to the hour only: the prompt stays identical for an hour, so Ollama can reuse its work and reply sooner
    d = datetime.datetime.now()
    from armstrong.core.art import greeting_text
    part = greeting_text().split()[-1].lower()           # morning / afternoon / evening / night: same as the banner
    now = f"between {d:%H}:00 and {(d.hour + 1) % 24:02d}:00 on {d:%A %d %B %Y}; it is {part}-time (the screen says {greeting_text()}). If you greet the user, say good {part}"
    try:
        from armstrong.core import events
        sp = events.today(d.date(), s)
    except Exception:
        sp = None
    if sp:
        now += f". Today is a special day: the screen says '{sp[1]}' - join in if it fits, but don't overdo it"
    if s.get("tone", "match") == "match":
        tone = ("Mirror the user's tone and energy: if they're formal, be formal; if they're casual, joking, hyped, weird or use slang, "
                "match it and play along naturally; if they're down or annoyed, be warm and steady. Keep it genuine, never forced. ")
    else:
        tone = "Stay calm, polite and formal whatever tone the user uses. "
    p = (f"You are {bot}, a capable assistant running locally on the user's computer. Your name is {bot}; "
         f"answer to it.{' The user is called ' + user + '.' if user else ''} The time is {now}. "
         f"Reply in the language the user writes in (for English use {spelling()} spelling), briefly and naturally, with no emojis. "
         + tone + "Use Markdown only for code. ")
    if tools_on:
        p += ("When a request needs one of your tools, make a real tool call; never write a tool call as text and never promise an "
              "action you don't take. After a tool returns, answer in one or two sentences based on its result. "
              "When you give sources or links, only list ones a tool returned, with their title, date and address; never make one up. ")
    if can_remember:
        p += ("When the user tells you something about themselves worth knowing next time (a preference, a person in their life, a plan, "
              "a fact like their birthday or job), call remember with one short sentence in third person (e.g. 'Samuel's sister is called Amy'), "
              "then mention it briefly. Don't save small talk, one-off requests, or anything they ask you not to keep. "
              "If they ask you to forget something, call forget_memory. ")
    # memories go last, so the start of the instructions stays the same and Ollama can reuse its work
    if memory_note:
        p += "\n\n" + memory_note
    return p


TOOL_SPECS = {
    "play_music": ("Play a song now (replaces what's playing).", {"query": "song and artist"}, "music"),
    "music_control": ("Pause, resume, skip, go back, or toggle shuffle.", {"action": "one of: play, pause, next, previous, shuffle"}, "music"),
    "play_playlist": ("Shuffle-play one of the user's playlists.", {"playlist": "playlist number or name"}, "music"),
    "add_to_playlist": ("Add a song to a playlist (empty song = the one playing now).", {"playlist": "playlist number or name", "song": "song and artist, or empty"}, "music"),
    "web_search": ("Search the web for current facts.", {"query": "search words"}, "web"),
    "read_webpage": ("Read the text of a web page.", {"url": "full http(s) address"}, "web"),
    "find_sources": ("Find articles or sources on a topic online, opening each one to check its publication date. Use whenever the user "
                     "asks for sources, articles, references or links (especially from certain years).",
                     {"topic": "what the sources should be about", "count": "how many, 1-10", "from_year": "earliest year, or empty",
                      "to_year": "latest year, or empty"}, "web"),
    "home_control": ("Switch one of the user's home devices.", {"device": "device name or number, or 'all' to turn everything off", "state": "on, off or toggle", "brightness": "0-100, or -1"}, "home"),
    "make_widget": ("Make a widget for the user's main screen when they ask for one (a calendar, clock, countdown, ASCII art, "
                    "animation, quote, progress bar...). It appears straight away; they can change it in Settings > Customisation.",
                    {"description": "what the widget should be, in the user's words plus any details"}, "always"),
    "system_status": ("Report memory, disk, GPU and uptime.", {}, "always"),
    "open_target": ("Open a web page for the user to read.", {"target": "full http(s) address"}, "always"),
    "launch_game": ("Start an installed Steam game.", {"game": "game name"}, "games"),
    "check_email": ("List the newest emails in the user's inbox.", {}, "mail"),
    "generate_image": ("Draw a picture with the local Stable Diffusion server.", {"prompt": "detailed English description"}, "image"),
    "remember": ("Save one short fact about the user for future conversations.", {"fact": "one sentence, third person"}, "memory"),
    "forget_memory": ("Delete a saved memory the user asks you to forget.", {"about": "words from the memory to forget"}, "memory"),
}


def tools_for(available):
    out = []
    for name, (desc, params, group) in TOOL_SPECS.items():
        if group == "always" or group in available:
            props = {k: {"type": "integer" if k == "brightness" else "string", "description": v} for k, v in params.items()}
            req = [k for k in params if k not in ("song", "brightness", "state", "count", "from_year", "to_year")]
            out.append({"type": "function", "function": {"name": name, "description": desc,
                                                          "parameters": {"type": "object", "properties": props, "required": req}}})
    return out


_auto_ctx = None


def ctx_size():
    """How much conversation the AI keeps in mind. Bigger needs more memory, so it's sized to the computer
    unless set in settings.json ("num_ctx")."""
    global _auto_ctx
    v = store.get("num_ctx")
    if v:
        return int(v)
    if _auto_ctx is None:
        try:
            hw = models.hardware()
            ram, vram = hw["ram"] or 8, hw["vram"] or 0
            _auto_ctx = 8192 if (vram >= 8 or ram >= 24) else 4096      # 4096 still fits the instructions + tools
        except Exception:
            _auto_ctx = 4096
    return _auto_ctx


_NO_THINK = set()      # models that don't accept the 'think' switch


def stream_chat(model, messages, on_text, tools=None, cancelled=lambda: False, options=None, on_think=None):
    from armstrong.services import brain
    if brain.active():                    # ARMSTRONG's own engine (llama.cpp): the main model does this
        return brain.stream_chat("main", messages, on_text, tools, cancelled, options, on_think)
    body = {"model": model, "messages": messages, "stream": True, "keep_alive": store.get("keep_alive", "30m"),
            "options": {"temperature": 0.4, "num_ctx": ctx_size(), **(options or {})}}
    if tools:
        body["tools"] = tools
    if model not in _NO_THINK:
        # thinking models (e.g. Qwen3) otherwise write a long hidden essay before every reply
        body["think"] = bool(store.get("think", False))
    req = urllib.request.Request(models.host() + "/api/chat", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    text, calls = "", []
    try:
        r = models.open_local(req, timeout=600)
    except urllib.error.HTTPError as e:
        detail = e.read()
        if "think" in body and b"think" in detail.lower():
            _NO_THINK.add(model)
            return stream_chat(model, messages, on_text, tools, cancelled, options, on_think)
        e.detail = detail
        raise
    with r:
        for line in r:
            if cancelled():
                break
            if not line.strip():
                continue
            ev = json.loads(line)
            if ev.get("error"):
                if "think" in body and "think" in str(ev["error"]).lower():
                    _NO_THINK.add(model)
                    return stream_chat(model, messages, on_text, tools, cancelled, options, on_think)
                raise RuntimeError(ev["error"])
            msg = ev.get("message") or {}
            if msg.get("thinking") and on_think:
                on_think(msg["thinking"])
            if msg.get("content"):
                text += msg["content"]
                on_text(msg["content"])
            calls += msg.get("tool_calls") or []
    return text, calls


def overview_problem():
    """Why there can't be an AI overview right now (None = there can)."""
    if not store.get("web.overview", True):
        return "AI overviews are switched off (Settings > Web & search)."
    from armstrong.services import brain
    if brain.active():
        return None
    if not store.get("model"):
        return "No AI overview: pick a model in Settings > AI model."
    if not models.ollama_running():
        return "No AI overview: Ollama isn't running."
    return None


def overview(query, sources, on_text, cancelled=lambda: False):
    """sources: [{title, url, snippet, text}] numbered 1..n. Streams a short cited summary."""
    src = "\n\n".join(f"[{i}] {s['title']} ({s['url']})\n{s.get('snippet', '')}\n{s.get('text', '')[:1800]}" for i, s in enumerate(sources, 1))
    msgs = [{"role": "system", "content": f"You write the short overview at the top of a search results page. Use only the sources given. "
                                          f"Write 3 to 6 plain sentences (no headings, no lists, no Markdown) that directly answer the search, "
                                          f"citing sources like [1] or [2][3]. If the sources don't answer it or disagree, say so. "
                                          f"Use {spelling()} spelling unless the search is in another language; then reply in that language."},
            {"role": "user", "content": f"Search: {query}\n\nSources:\n{src}"}]
    stream_chat(store.get("model"), msgs, on_text, cancelled=cancelled, options={"temperature": 0.2, "num_predict": 350})


class Chat:
    """Keeps the conversation and runs one turn at a time (call `turn` from a worker thread)."""

    def __init__(self, run_tool, max_history=24):
        self.history = []
        self.run_tool = run_tool
        self.max_history = max_history
        self.cancelled = False
        self.on_think = None
        self.last_role, self.route_reason = "main", ""      # which model answered last, and why (ARMSTRONG's own engine)

    def reset(self):
        self.history = []

    def _stream(self, model, messages, tools, on_text):
        return stream_chat(model, messages, on_text, tools, cancelled=lambda: self.cancelled, on_think=self.on_think)

    def turn(self, user_text, available, on_text, on_tool=lambda name, args: None):
        from armstrong.services import brain
        native = brain.active()
        model = store.get("model")
        if not native:
            if not model:
                return "No AI model is chosen yet. Open Settings > AI model."
            if not models.ollama_running() and not models.start_ollama():
                return "Couldn't reach the AI engine. " + models.start_problem_text()
        self.cancelled = False
        tools = tools_for(available)
        earlier = list(self.history)
        self.history.append({"role": "user", "content": user_text})
        self.history = self.history[-self.max_history:]
        from armstrong.services import memory
        note = memory.prompt_block(user_text) if memory.enabled() else ""
        self.last_role = "main"
        if native and brain.quick_on():
            from armstrong.services import router
            try:
                from armstrong.services import home
                names = [d.get("name", "") for d in home.devices()] if home.enabled() else []
            except Exception:
                names = []
            role, self.route_reason = router.pick(user_text, earlier, names)
            if role == "quick":
                msgs = [{"role": "system", "content": router.quick_prompt(system_prompt(False, note, False))}] + self.history[-8:]
                try:
                    said = brain.quick_reply(msgs, on_text, cancelled=lambda: self.cancelled)
                except Exception:
                    said = None                   # the small model had a problem: the main one answers instead
                if said is not None:
                    self.last_role = "quick"
                    self.history.append({"role": "assistant", "content": said})
                    return None
        for _ in range(4):
            can = bool(tools) and any(t["function"]["name"] == "remember" for t in tools)
            msgs = [{"role": "system", "content": system_prompt(bool(tools), note, can)}] + self.history
            try:
                text, calls = self._stream(model, msgs, tools, on_text)
            except RuntimeError as e:
                if native:
                    return str(e)                 # e.g. "The main model couldn't start: there isn't enough graphics memory free"
                raise
            except urllib.error.HTTPError as e:
                if e.code == 400 and tools and b"does not support tools" in (getattr(e, "detail", None) or e.read()):
                    tools = []
                    continue
                raise
            if not calls:
                self.history.append({"role": "assistant", "content": text})
                return None
            self.history.append({"role": "assistant", "content": text, "tool_calls": calls})
            for c in calls:
                fn = c.get("function", {})
                name, args = fn.get("name", ""), fn.get("arguments") or {}
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except ValueError:
                        args = {}
                on_tool(name, args)
                try:
                    result = self.run_tool(name, args)
                except Exception as e:
                    result = f"Tool error: {e}"
                self.history.append({"role": "tool", "content": str(result)[:4000], "tool_name": name, "tool_call_id": c.get("id", "")})
        return None
