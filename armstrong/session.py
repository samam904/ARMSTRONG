"""One ARMSTRONG conversation's working parts, shared by the terminal app and the desktop app.

The AI's tools (and the privacy locks on them) live here, once, so both apps behave exactly the same:
  - after reading email, the web tools are off for the rest of that reply (nothing read can be sent anywhere);
  - after reading web pages or email, memory can't be changed and widgets can't be made (no planted instructions);
  - the AI may open web pages, never files or programs.

The app passes in how to show things: say(text, kind), open_url(url) and widgets_changed(). These may be called
from the AI's worker thread, so the app's versions must be safe to call from there.
"""
import threading

from armstrong.core import platform as P
from armstrong.core import store
from armstrong.services import music


class Session:
    def __init__(self, cmd, say=None, open_url=None, widgets_changed=None):
        self.cmd = cmd
        self.say = say or (lambda text, kind="system": None)
        self.open_url = open_url or (lambda url: None)
        self.widgets_changed = widgets_changed or (lambda: None)
        self.turn_read_mail = False        # this reply has read email
        self.turn_read_outside = False     # this reply has read web pages or email

    def new_turn(self):
        self.turn_read_mail = False
        self.turn_read_outside = False

    # ------------------------------------------------------------------ what the AI may use right now
    def available(self):
        from armstrong.services import home, mail, memory
        av = {"web", "games", "image"}
        if music.provider().name != "none":
            av.add("music")
        if home.enabled() and home.devices():
            av.add("home")
        if mail.configured():
            av.add("mail")
        if memory.auto_allowed():
            av.add("memory")
        return av

    # ------------------------------------------------------------------ the AI's tools (runs in the AI worker thread)
    def run_tool(self, name, a):
        # Text the AI reads (emails, web pages) could contain hidden instructions. Once it has read your email in a
        # reply, it can't reach the internet for the rest of that reply, so nothing it read can be sent anywhere.
        if name in ("web_search", "read_webpage", "open_target", "find_sources") and self.turn_read_mail:
            return "Not allowed: after reading email, web tools are off for the rest of this reply (privacy protection)."
        if name in ("web_search", "read_webpage", "find_sources", "check_email"):
            self.turn_read_outside = True
        if name in ("remember", "forget_memory"):
            from armstrong.services import memory
            # text from web pages or emails could try to plant or wipe memories, so after reading any, memory is locked for this reply
            if self.turn_read_outside:
                return "Not allowed: memory can't be changed in a reply that read web pages or email. Ask the user to say it again."
            if name == "remember":
                it, how = memory.add(a.get("fact", ""), source="armstrong")
                if not it:
                    return "Nothing to remember."
                self.say(f"(remembered: {it['text']})", "dim")
                return {"added": "Saved.", "updated": "Updated the old memory.", "same": "Already remembered."}[how]
            it = memory.forget(a.get("about", ""))
            if it:
                self.say(f"(forgot: {it['text']})", "dim")
                return "Forgotten."
            return "No memory matched. Ask the user which one (they can type 'memories' to see the list)."
        if name == "make_widget":
            # a web page or email could try to put something on your screen: only make widgets when you asked directly
            if self.turn_read_outside:
                return "Not allowed: widgets can't be made in a reply that read web pages or email. Ask the user to say it again."
            from armstrong.core import layout
            from armstrong.services import widgets as WG
            try:
                w = layout.add_custom(WG.ai_design(a.get("description", "")))
            except Exception as e:
                return f"Couldn't make the widget: {e}"
            self.widgets_changed()
            return (f"Made a {WG.label(w['kind']).lower()} widget titled '{w.get('title', '')}' on the main screen. "
                    "Tell the user they can move it with 'arrange' or change it in Settings > Customisation.")
        m = music.provider()
        if name == "play_music":
            res = m.search(a.get("query", ""), 5)
            if not res:
                return "No song found."
            ok = m.play_track(res[0])
            self.cmd.pending = {"kind": "songs", "items": res}
            return f"Now playing {res[0]['title']} by {res[0]['artist']}." if ok else "The music app didn't start the song."
        if name == "music_control":
            act = {"resume": "play", "skip": "next", "back": "previous"}.get(a.get("action", ""), a.get("action", "toggle"))
            m.transport(act)
            return f"Done: {act}."
        if name in ("play_playlist", "add_to_playlist"):
            r = self.cmd.handle(f"playlist {a.get('playlist', '')}" if name == "play_playlist" else
                                (f"add song {a['song']} to playlist {a.get('playlist', '')}" if a.get("song") else f"add to playlist {a.get('playlist', '')}"))
            return r.text if r else "Couldn't do that."
        if name == "web_search":
            from armstrong.services import web
            res = web.search(a.get("query", ""), 6)
            return "\n".join(f"{i}. {r['title']} ({r['url']})\n   {r['snippet']}" for i, r in enumerate(res, 1)) or "No results."
        if name == "read_webpage":
            from armstrong.services import web
            return web.page_text(a.get("url", ""))
        if name == "find_sources":
            from armstrong.commands import format_sources
            from armstrong.services import web
            n = max(1, min(10, int(str(a.get("count") or 3).strip() or 3) if str(a.get("count") or "3").strip().isdigit() else 3))
            y1, y2 = (str(a.get(k) or "").strip()[:4] for k in ("from_year", "to_year"))
            y1, y2 = (y1 or y2 or None), (y2 or y1 or None)
            inside, others = web.research(a.get("topic", ""), n, y1 if (y1 or "").isdigit() else None, y2 if (y2 or "").isdigit() else None)
            return format_sources(inside, others, y1, y2)
        if name == "home_control":
            from armstrong.services import home
            b = a.get("brightness")
            return home.control(a.get("device", ""), a.get("state", "toggle"), b if isinstance(b, int) and 0 <= b <= 100 else None)
        if name == "system_status":
            return P.system_status_text()
        if name == "open_target":
            tgt = a.get("target", "")
            if tgt.startswith(("http://", "https://")):
                self.open_url(tgt)
                return f"Opened {tgt} in the page viewer."
            # the AI may not open files or programs: only you can, with the 'open' command
            return "Not allowed: the assistant can only open web pages. Use the 'open' command to open a file yourself."
        if name == "launch_game":
            from armstrong.services import steam
            g = steam.find(a.get("game", ""))
            if g:
                return steam.launch(g)
            mt = steam.matches(a.get("game", ""))
            if mt:
                return "Several games fit: " + ", ".join(x[1]["name"] for x in mt[:5]) + ". Ask the user which one."
            found = steam.store_lookup(a.get("game", ""))
            if found:
                self.cmd.pending = {"kind": "confirm", "action": "install_game", "game": found, "items": []}
                return f"{found['name']} isn't installed. Tell the user, and ask if they want to install it: they answer Y or N."
            return "That game isn't installed, and it wasn't found on the Steam store."
        if name == "check_email":
            self.turn_read_mail = True
            from armstrong.services import mail
            return "\n".join(f"- {e['from']}: {e['subject']}" for e in mail.inbox(8)) or "Inbox is empty."
        if name == "generate_image":
            from armstrong.services import imagegen
            return imagegen.generate(a.get("prompt", ""))
        return f"Unknown tool {name}."

    # ------------------------------------------------------------------ start-up jobs (run in a background thread)
    def music_background(self):
        """Keep Cider / Spotify running out of sight, so music commands work without their window open."""
        try:
            m = music.provider()
            if not store.get("music_background", True) or m.name not in ("cider", "spotify"):
                return
            if m.name == "cider" and not store.get_secret("cider_token"):
                return
            if m.name == "spotify" and not (store.get_secret("spotify_tokens") or {}).get("refresh_token"):
                return
            m.start_hidden()
        except Exception:
            pass

    def warm_up(self, switch_model):
        """Start Ollama if needed, move off slow 'thinking' models, find a model if none is chosen, and load it.
        switch_model(tag, auto) is the app's way of downloading and switching to another model."""
        from armstrong.services import models as _m
        threading.Thread(target=self.music_background, daemon=True).start()
        from armstrong.services import brain
        if brain.active():                    # ARMSTRONG's own engine: load the small model, then the main one
            if store.get("warm_up", True):
                for role in (("quick", "main") if brain.quick_on() else ("main",)):
                    try:
                        brain.start(role)
                    except Exception as e:
                        self.say(f"ARMSTRONG's own engine: {e}", "warning")
                        break
            return
        model = store.get("model")
        if not _m.ollama_running():
            _m.start_ollama()                 # installed but not running (e.g. its tray icon was closed): start it quietly
        alt = _m.fast_alternative(model or "")
        if alt and not store.get("think", False) and _m.ollama_running():
            # the old Heavy models were the slow 'thinking' version: move to the fast one by itself (same abilities)
            self.say("Your AI model is the slow 'thinking' version, so ARMSTRONG is switching to the fast one: same abilities, "
                     "much quicker replies. It's a one-time download.", "accent")
            switch_model(alt, True)
            return
        if not model and not _m.installed() and _m.stray_models():
            d, size = _m.stray_models()[0]
            self.say(f"Found {size / 1024 ** 3:.1f} GB of AI models in {d}, where Ollama no longer looks. "
                     "Moving them to your models folder so they can be used...", "accent")
            self.say(_m.bring_models_from(d), "accent")
        if not model and _m.ollama_running():
            # setup was skipped or its download failed, but Ollama already has models: use one instead of saying "none"
            pick = _m.pick_installed(_m.installed())
            if pick:
                store.save({"model": pick})
                model = pick
                self.say(f"Using {pick}, which was already installed in Ollama. Change it any time in Settings > AI model.", "accent")
        if model and store.get("warm_up", True) and _m.ollama_running() and not _m.loaded(model):
            from armstrong.services.ai import ctx_size
            _m.warm_up(model, store.get("keep_alive", "30m"), ctx_size())
