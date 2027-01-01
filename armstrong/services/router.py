"""Which of ARMSTRONG's two models answers a message.

quick  the tiny model: greetings, thanks, reactions and small talk, answered almost instantly
main   the bigger model: anything that needs a tool (music, home, mail, web, games, widgets, memory, pictures), facts,
       current information, maths, code, advice, long messages, and follow-ups to something it was doing
Simple commands ('pause', 'vol 50', 'playlist 3') never get here: ARMSTRONG's command reader does them with no AI.
The small model can still hand anything back ("HANDOFF") if it turns out to be harder than it looked.
"""
import re

_W = lambda *words: re.compile(r"\b(" + "|".join(words) + r")\b", re.I)

NEEDS_TOOL = [
    _W("play", "playing", "song", "songs", "track", "album", "artist", "playlists?", "music", "spotify", "cider", "pause",
       "resume", "skip", "shuffle", "queue", "tune", "listen", "volume"),                                           # music
    _W("turn", "switch", "lights?", "lamps?", "dim", "brighten", "brightness", "plugs?", "heating", "thermostat", "blinds?",
       "scene", "devices?"),                                                                                          # home
    _W("search", "google", "look ?up", "find", "latest", "news", "today", "tonight", "tomorrow", "yesterday", "current(ly)?",
       "price", "costs?", "weather", "forecast", "scores?", "results?", "won", "release date", "sources?", "articles?",
       "links?", "website", "online", "open"),                                                                        # web
    _W("e-?mails?", "inbox", "mail"),                                                                                 # mail
    _W("games?", "steam", "launch", "start up"),                                                                      # games
    _W("widgets?", "calendar", "countdown", "clock"),                                                                 # widgets
    _W("remember", "forget", "my name is", "i'?m called", "call me", "my birthday", "i (like|love|hate|prefer)"),     # memory
    _W("draw", "picture", "image", "paint", "generate"),                                                              # pictures
    _W("ram", "gpu", "cpu", "disk", "memory usage", "uptime", "system status"),                                       # system
]
LINK = re.compile(r"https?://|www\.|\.(com|co\.uk|org|net|io)\b", re.I)
HARD = [
    _W("explain", "why", "how (do|does|did|can|could|would|should|to)", "compare", "difference", "versus", "vs",
       "write", "essay", "story", "poem", "letter", "summari[sz]e", "translate", "plan", "analy[sz]e", "debug", "fix",
       "code", "script", "function", "error", "bug", "recommend", "should i", "advice", "pros and cons", "step by step",
       "calculate", "solve", "equation", "convert", "list"),
    re.compile(r"```|\bdef |\bclass |;\s*$|\bSELECT\b|\d\s*[-+*/^x×÷]\s*\d", re.I),
]
SMALL_TALK = re.compile(
    r"^\W*(h(i|ey|ello|iya|owdy)|yo|sup|oi|hey there|good (morning|afternoon|evening|night)|morning|evening|night|gn|"
    r"thanks?( you)?( so much| a lot| mate| man| bro)?|ty|cheers|ta|nice one|appreciate it|"
    r"how are (you|u)|how'?s it going|how you doing|what'?s up|wassup|wyd|you (ok|good|alright)|"
    r"lol|lmao|haha+|hehe+|xd|cool|nice|sweet|awesome|great|brilliant|perfect|amazing|wow|damn|oof|"
    r"ok(ay)?|k|sure|yes|yeah|yep|yup|no|nah|nope|fair|fair enough|true|right|alright|got it|makes sense|"
    r"bye|goodbye|see (you|ya)|later|cya|night night|sleep well|love you|you'?re (the best|great|funny|awesome)|"
    r"who are you|what'?s your name|what are you|are you (there|awake|real|alive))(\W+\w+){0,4}\W*$", re.I)


def needs_tool(text, device_names=()):
    if LINK.search(text) or any(rx.search(text) for rx in NEEDS_TOOL):
        return True
    low = text.lower()
    return any(n and len(n) > 2 and n.lower() in low for n in device_names)


def is_hard(text):
    return len(text) > 160 or text.count("?") > 1 or any(rx.search(text) for rx in HARD)


def pick(text, history=(), device_names=()):
    """('quick' | 'main', reason)."""
    t = (text or "").strip()
    if not t:
        return "main", "empty"
    if needs_tool(t, device_names):
        return "main", "needs a tool"
    if is_hard(t):
        return "main", "needs thought"
    # a short reply in the middle of something the main model was doing ("yes", "the second one", "do it")
    recent = [m for m in list(history)[-4:] if m.get("role") in ("assistant", "tool")]
    if recent and (recent[-1].get("role") == "tool" or recent[-1].get("tool_calls") or str(recent[-1].get("content", "")).rstrip().endswith("?")):
        return "main", "follow-up"
    if SMALL_TALK.match(t) and len(t) <= 80:
        return "quick", "small talk"
    return "main", "default"


def quick_prompt(base_prompt):
    """The small model's instructions: ARMSTRONG's usual ones, plus when to hand over."""
    return (base_prompt + "\n\nYou are answering as the quick voice: reply in one or two short, natural sentences. "
            "If the message asks for an action (music, lights, email, games, widgets, pictures, the web), needs facts you "
            "aren't completely sure of, current information, maths, code, advice, or more than two sentences, reply with "
            "exactly HANDOFF and nothing else.")
