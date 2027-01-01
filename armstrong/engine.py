"""The desktop app's engine: ARMSTRONG's Python services, driven by the Rust/Tauri desktop app.

    python -m armstrong.engine

The desktop app (ARMSTRONG Desktop.exe) starts this with the same Python and the same private data folder as the
terminal app, so settings, memories, widgets, music and home set-ups are shared. It talks JSON, one message per line:

  app -> engine   {"id": 7, "method": "chat.send", "params": {"text": "hello"}}
  engine -> app   {"id": 7, "result": {...}}      or {"id": 7, "error": "what went wrong"}
  engine -> app   {"event": "ai.delta", "data": {...}}     (pushed at any time: replies, now playing, stats...)

Nothing here listens on the network: the only way in is the desktop app's own pipe.
"""
import datetime
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import traceback
import urllib.parse
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path

PROTOCOL = 1
_OUT = sys.stdout            # the pipe to the desktop app: only protocol messages go here
sys.stdout = sys.stderr      # anything else that prints goes to the app's log instead

from armstrong import VERSION                                          # noqa: E402
from armstrong.commands import Commands, Reply                         # noqa: E402
from armstrong.core import art, events, layout, richhtml, store, themes  # noqa: E402
from armstrong.core import platform as P                               # noqa: E402
from armstrong.services import music                                   # noqa: E402
from armstrong.session import Session                                  # noqa: E402

RPC = {}


def rpc(name):
    def deco(fn):
        RPC[name] = fn
        return fn
    return deco


def bg(fn, *a, **k):
    t = threading.Thread(target=fn, args=a, kwargs=k, daemon=True)
    t.start()
    return t


# ====================================================================== the engine
class Engine:
    def __init__(self):
        self._wlock = threading.Lock()
        self.pool = ThreadPoolExecutor(16)
        self.cmd = Commands(music.provider)
        self.session = Session(self.cmd, say=self.say, open_url=lambda u: self.action("open_url", u),
                               widgets_changed=self.widgets_changed)
        from armstrong.services.ai import Chat
        self.chat = Chat(self.session.run_tool)
        self.busy = False
        self.ai_id = 0
        self.safe = bool(os.environ.get("ARMSTRONG_SAFE"))
        self.cols, self.rows, self.compact = 120, 40, False
        self.started = False
        self.focused = True
        self.weather_txt = ""
        self.widgets = WidgetHost(self)
        self.viz = VizHost(self)
        self.web = WebHost(self)
        self.no_gpu = False
        self.switching = False
        self.announced_update = None

    # ---------------------------------------------------------------- talking to the app
    def send(self, obj):
        line = json.dumps(obj, ensure_ascii=False, default=str)
        with self._wlock:
            _OUT.write(line + "\n")
            _OUT.flush()

    def emit(self, event, data=None):
        self.send({"event": event, "data": data})

    def say(self, text, kind="system", key=None):
        """A line in the chat. kind: system, dim, alert, accent, user. key: update this line in place later."""
        self.emit("say", {"text": str(text), "kind": kind, "key": key})

    def action(self, name, arg=None):
        """Something only the interface can do (open the page viewer, the mailbox, settings...)."""
        self.emit("action", {"name": name, "arg": arg})

    def status(self, key, text):
        """A status line in a settings page (by its box id)."""
        self.emit("status", {"key": key, "text": "" if text is None else str(text)})

    def widgets_changed(self):
        self.widgets.sync()
        self.emit("settings_changed", {})

    # ---------------------------------------------------------------- the loop
    def serve(self):
        self.emit("hello", {"protocol": PROTOCOL, "version": VERSION})
        for raw in sys.stdin:
            raw = raw.strip()
            if not raw:
                continue
            try:
                msg = json.loads(raw)
            except ValueError:
                continue
            if msg.get("method") == "engine.quit":
                self.send({"id": msg.get("id"), "result": True})
                break
            self.pool.submit(self._handle, msg)
        self.viz.stop()
        os._exit(0)

    def _handle(self, msg):
        mid, method, params = msg.get("id"), msg.get("method", ""), msg.get("params") or {}
        fn = RPC.get(method)
        if fn is None:
            return self.send({"id": mid, "error": f"unknown method {method}"})
        try:
            res = fn(self, **params)
            self.send({"id": mid, "result": res})
        except Exception as e:
            traceback.print_exc()
            self.send({"id": mid, "error": str(e) or type(e).__name__})


E = None


# ====================================================================== start-up and the periodic jobs
def _theme_payload():
    t = themes.current()
    bg_, fg, al = t["background"], t["primary"], t["alert"]
    return dict(t, raised=themes.mix(bg_, fg, 0.07), arr=themes.mix(bg_, fg, 0.16), pick=themes.mix(bg_, al, 0.40),
                sel=themes.mix(bg_, fg, 0.17), focus=themes.mix(bg_, fg, 0.14), muted=themes.muted(t),
                ai=themes.mix(fg, bg_, 0.3), code_bg=themes.mix(bg_, fg, 0.07), name=store.get("theme", "Phosphor"))


@rpc("app.start")
def app_start(E, cols=120, rows=40, desktop_version=""):
    """The desktop app has opened: settings, theme and the opening chat lines. Starts the background jobs once."""
    E.cols, E.rows = int(cols), int(rows)
    E.compact = layout.is_compact(E.cols, E.rows)
    msgs = []
    if not store.get("model"):
        msgs.append(("No AI model is chosen yet: commands work, and you can pick a model in Settings > AI model.", "alert"))
    msgs.append((f"{store.get('bot_name')} {VERSION} ready. Type 'help' for commands.", "dim"))
    last = store.get("last_version")
    if last and last != VERSION:
        msgs.append((f"Updated from {last} to {VERSION}. Press PATCH NOTES (or type 'patch notes') to see what's new.", "accent"))
    if last != VERSION:
        store.save({"last_version": VERSION})
        try:
            P.sync_apps_entry(VERSION)
        except Exception:
            pass
    try:
        sp = events.say_once()
    except Exception:
        sp = None
    if sp:
        msgs.append((sp, "accent"))
    if E.safe:
        msgs.append(("SAFE MODE: visualizer, stats, weather and music checks are off.", "alert"))
    if desktop_version:
        store.save({"desktop": {"version": desktop_version}})
    if not E.started:
        E.started = True
        E.widgets.sync()
        _start_jobs(E)
    s = store.settings()
    return {"version": VERSION, "protocol": PROTOCOL, "bot_name": s["bot_name"], "theme": _theme_payload(),
            "settings": _settings_for_ui(), "messages": msgs, "safe": E.safe, "compact": E.compact,
            "splash": dict(s["splash"], lines=art.splash_lines()), "music_on": music.provider().name != "none",
            "home_buttons": _home_buttons(), "hidden": sorted(layout.hidden()), "widgets": E.widgets.listing()}


def _start_jobs(E):
    _diag(E)
    if E.safe:
        return
    bg(_loop, 5.0, lambda: _stats(E))
    bg(_loop, 2.0, lambda: _poll_music(E))
    bg(_loop, 1800.0, lambda: _weather(E))
    bg(_loop, 60.0, lambda: _greeting_check(E), first=60.0)
    bg(_loop, 60.0, P.trim_memory, first=60.0)
    bg(lambda: E.session.warm_up(lambda tag, auto: bg(_switch_model, E, tag, auto)))
    if store.get("updates.check_on_start", True):
        bg(_loop, 6 * 3600.0, lambda: _check_updates(E, quiet=True))
    if store.get("visualizer.enabled", True):
        E.viz.start(store.get("visualizer", {}))


def _loop(every, fn, first=0.0):
    if first:
        time.sleep(first)
    while True:
        try:
            fn()
        except Exception:
            traceback.print_exc()
        time.sleep(every)


def _diag(E):
    try:
        import platform as _pf
        lines = [f"ARMSTRONG {VERSION} (desktop app, engine protocol {PROTOCOL})", f"Python {_pf.python_version()} ({sys.executable})",
                 _pf.platform(), f"desktop app {store.get('desktop.version', '?')}", f"safe mode {'on' if E.safe else 'off'}",
                 f"data folder: {store.home()}"]
        store.write_private(store.path("last-run-desktop.txt"), "\n".join(lines) + "\n")
    except Exception:
        pass


def _stats(E):
    pct, _ = P.memory()
    util = None
    if not E.no_gpu:
        _, _, util = P.gpu()
        if util is None:
            E.no_gpu = True
    E.emit("stats", {"ram": pct, "gpu": util})


def _poll_music(E):
    if not E.focused and not E.viz.running:
        pass
    m = music.provider()
    if m.name == "none":
        return E.emit("np", None)
    try:
        np = m.now_playing()
        vol = m.volume() if np else None
    except Exception:
        np, vol = None, None
    E.emit("np", ({"title": np.get("title", ""), "artist": np.get("artist", ""), "remaining": int(np.get("remaining", 0) or 0),
                   "volume": vol} if np else None))


def _weather(E):
    if not store.get("weather", True):
        E.weather_txt = ""
        return E.emit("weather", "")
    try:
        town = store.get("weather_location", "").strip()
        loc = urllib.parse.quote(town)
        raw = urllib.request.urlopen(urllib.request.Request(f"https://wttr.in/{loc}?format=%l|%C|%t", headers={"User-Agent": "curl"}),
                                     timeout=6).read().decode().strip()
        place, cond, temp = raw.split("|")
        c = cond.lower()
        sym = ("*" if "snow" in c else "!" if "thunder" in c else "~" if ("rain" in c or "drizzle" in c or "shower" in c)
               else "=" if ("cloud" in c or "overcast" in c or "fog" in c or "mist" in c) else "o")
        where = ""
        if store.get("weather_show_place", False):
            where = (town or place).split(",")[0].strip().title()[:24]
        E.weather_txt = (f"{where}  " if where else "") + f"{sym} {temp.lstrip('+')}"
    except Exception:
        E.weather_txt = ""
    E.emit("weather", E.weather_txt)


@rpc("app.weather")
def app_weather(E):
    bg(_weather, E)
    return True


def _greeting_check(E):
    now = events.banner_text()
    if now != getattr(E, "_greeting_was", None):
        E._greeting_was = now
        E.emit("banner_changed", {"text": now})
    try:
        msg = events.say_once()
    except Exception:
        msg = None
    if msg:
        E.say(msg, "accent")


@rpc("app.size")
def app_size(E, cols, rows):
    """The main window's size in character cells (widgets are drawn to fit)."""
    E.cols, E.rows = max(20, int(cols)), max(8, int(rows))
    E.compact = layout.is_compact(E.cols, E.rows)
    E.widgets.repaint_all()
    return {"compact": E.compact}


@rpc("app.focus")
def app_focus(E, focused=True):
    E.focused = bool(focused)
    E.viz.paused = not E.focused
    return True


@rpc("app.open_external")
def app_open_external(E, url):
    return P.open_external(url)


@rpc("app.log")
def app_log(E, text):
    """The desktop interface's own errors go into desktop-engine.log too, for troubleshooting."""
    print(f"[interface] {str(text)[:2000]}", file=sys.stderr, flush=True)
    return True


@rpc("app.copy")
def app_copy(E, text):
    """Fallback clipboard copy (the desktop app normally copies itself)."""
    return False


# ====================================================================== the look: theme, banner, start-up art
@rpc("look.theme")
def look_theme(E):
    return _theme_payload()


@rpc("look.banner")
def look_banner(E, room=80, compact=False):
    t = themes.current()
    lines = art.greeting(int(room), compact=bool(compact)).splitlines()
    return {"html": richhtml.text_html(themes.fade(lines, t["primary"], t["gradient"]), t), "rows": len(lines),
            "width": max([len(l) for l in lines] + [0])}


@rpc("look.splash")
def look_splash(E):
    s, t = store.get("splash", {}), themes.current()
    color = s.get("color") if (s.get("color") and not s.get("use_theme", True)) else t["primary"]
    return {"lines": art.splash_lines(), "color": color, "show_loader": s.get("show_loader", True), "enabled": s.get("enabled", True)}


@rpc("help.html")
def help_html(E, cols=100):
    from armstrong.commands import help_table
    return richhtml.to_html(help_table(), max(40, int(cols)))


@rpc("changelog.html")
def changelog_html(E, cols=96):
    from armstrong import changelog
    return richhtml.to_html(changelog.text(VERSION), max(40, int(cols)))


# ====================================================================== chat
def _reply_dict(r: Reply):
    return {"text": r.text or "", "items": [str(x) for x in (r.items or [])], "title": r.title or "", "grid": bool(getattr(r, "grid", False))}


@rpc("chat.send")
def chat_send(E, text):
    """What you typed: a command, or a message for the AI. The answer arrives as events."""
    text = (text or "").strip()
    if not text:
        return {"kind": "empty"}
    if Commands.is_command(text):
        bg(_run_command, E, text)
        return {"kind": "command"}
    if E.busy:
        E.say("Still thinking about the last message... (press Esc to stop it)", "dim")
        return {"kind": "busy"}
    bg(_run_ai, E, text)
    return {"kind": "ai"}


@rpc("chat.stop")
def chat_stop(E):
    if E.busy:
        E.chat.cancelled = True
        E.emit("ai.status", {"id": E.ai_id, "text": "(stopped)"})
    return True


def _run_command(E, text):
    try:
        r = E.cmd.handle(text)
    except Exception as ex:
        traceback.print_exc()
        return E.say(f"That didn't work: {ex}", "alert")
    if r is None:
        if E.busy:
            return E.say("Still thinking about the last message... (press Esc to stop it)", "dim")
        return _run_ai(E, text)
    _after_command(E, r)


def _after_command(E, r):
    a = r.action
    if a in ("open_url", "web_search", "mailbox", "home", "settings", "patch_notes", "quit", "arrange", "restart"):
        E.action(a, r.arg)
    elif a == "widgets_changed":
        E.widgets_changed()
    elif a == "model_switch":
        bg(_switch_model, E, r.arg)
    elif a == "clear":
        E.chat.reset()
        E.action("clear")
    elif a == "update":
        bg(_check_updates, E, False)
    elif a == "update_install":
        bg(_install_update, E)
    elif a == "brain_setup":
        bg(_brain_setup, E, r.arg or "")
    elif a == "brain_move":
        bg(_brain_move, E, r.arg)
    elif a == "timer":
        secs, label = r.arg
        bg(_timer, E, secs, label)
    elif a in ("theme", "renamed", "refresh"):
        E.emit("settings_changed", {})
    if a == "help":
        E.emit("reply", {"help": True, "title": "COMMANDS", "text": "", "items": [], "grid": False})
        return
    if r.text or r.items or r.title:
        E.emit("reply", _reply_dict(r))


def _brain_setup(E, arg=""):
    """ARMSTRONG's own engine: download llama.cpp and the two models, test them and switch over. Steps go to the chat,
    details to the 'brain-status' line and 'brain-prog' bar in Settings > AI model."""
    from armstrong.services import brain
    if getattr(E, "brain_busy", False):
        return E.say("ARMSTRONG's own engine is already being set up.", "dim")
    E.brain_busy = True
    last = {"step": "", "pct": -10}

    def prog(text, pct=None):
        E.status("brain-status", text + (f"  {pct}%" if pct is not None else ""))
        E.emit("progress", {"key": "brain-prog", "pct": pct if pct is not None else 0})
        step = text.rstrip(".")
        if step != last["step"]:                  # the chat gets each step once, not every percent
            last.update(step=step, pct=-10)
            E.say(text if text.endswith("...") else text + "...", "dim", key="brain-step")
        elif pct is not None and pct >= last["pct"] + 10:
            last["pct"] = pct
            E.say(f"{step}... {pct}%", "dim", key="brain-step")
    try:
        ok, msg = brain.run_setup(prog, update_runtime=(arg == "update"))
    finally:
        E.brain_busy = False
    E.status("brain-status", msg)
    E.say(msg, "accent" if ok else "alert")
    E.emit("settings_changed", {})


def _brain_move(E, folder):
    from armstrong.services import brain
    try:
        msg = brain.move_to(folder, lambda t, p=None: E.status("brain-status", t + (f"  {p}%" if p is not None else "")))
    except Exception as ex:
        msg = f"Couldn't move the engine's files: {ex}"
    E.status("brain-status", msg)
    E.say(msg, "accent")
    E.emit("settings_changed", {})


@rpc("brain.move")
def brain_move_rpc(E, folder):
    bg(_brain_move, E, folder)
    return f"Moving the engine's files to {__import__('armstrong.services.brain', fromlist=['x']).target_for(folder)}..."


@rpc("brain.status")
def brain_status(E):
    from armstrong.services import brain
    return dict(brain.status(), text=brain.status_text(), busy=bool(getattr(E, "brain_busy", False)))


@rpc("brain.setup")
def brain_setup_rpc(E, update=False):
    bg(_brain_setup, E, "update" if update else "")
    return True


@rpc("brain.use")
def brain_use(E, engine):
    from armstrong.services import brain
    msg = brain.use(engine)
    E.emit("settings_changed", {})
    return msg


@rpc("brain.set")
def brain_set(E, name, value):
    from armstrong.services import brain
    brain.set_option(name, value)
    return True


@rpc("brain.unload")
def brain_unload(E):
    from armstrong.services import brain
    brain.stop()
    return "Both models are unloaded, so the graphics memory is free. They load again with your next message."


def _timer(E, secs, label):
    time.sleep(max(0, float(secs)))
    E.emit("timer", {"label": label})
    E.say(f"TIMER: {label} - time's up!", "alert")


def _run_ai(E, text):
    from armstrong.services import models as _m
    E.busy = True
    E.ai_id += 1
    aid = E.ai_id
    E.emit("ai.start", {"id": aid})
    state = {"text": "", "think": 0, "last_status": 0.0}

    def on_text(chunk):
        state["text"] += chunk
        E.emit("ai.delta", {"id": aid, "text": chunk})

    def on_think(chunk):
        state["think"] += len(chunk.split())
        now = time.time()
        if now - state["last_status"] > 0.25:
            state["last_status"] = now
            E.emit("ai.status", {"id": aid, "text": f"thinking... ({state['think']} words so far; Esc stops)"})

    def on_tool(name, args):
        if not state["text"]:
            state["text"] += f"\n\n`> {name}`\n\n"
            E.emit("ai.delta", {"id": aid, "text": f"\n\n`> {name}`\n\n"})

    E.chat.on_think = on_think
    E.session.new_turn()
    model = store.get("model")
    try:
        if model and _m.ollama_running() and not _m.loaded(model):
            E.emit("ai.status", {"id": aid, "text": "loading the AI into memory (the first reply after a break takes 10-30 seconds)..."})
    except Exception:
        pass
    started = time.time()
    try:
        msg = E.chat.turn(text, E.session.available(), on_text, on_tool)
        if msg:
            state["text"] = msg
            E.emit("ai.replace", {"id": aid, "text": msg})
    except Exception as ex:
        state["text"] = f"Something went wrong talking to the AI: {ex}"
        E.emit("ai.replace", {"id": aid, "text": state["text"]})
    if state["think"] > 60 and not store.get("think", False) and not getattr(E, "_told_thinking", False):
        E._told_thinking = True
        secs = int(time.time() - started)
        alt = _m.fast_alternative(model or "")
        E.say(f"That took {secs} s because this model always writes about {state['think']:,} words of hidden 'thinking' before answering. "
              + (f"A version that answers straight away is available ({alt}): type 'model fast' to switch. Same abilities, a one-time download."
                 if alt else "Pick a model without thinking in Settings > AI model for faster replies."), "alert")
    E.emit("ai.done", {"id": aid, "text": state["text"]})
    E.busy = False


def _switch_model(E, tag, auto=False):
    from armstrong.services import models as _m
    if E.switching:
        return
    E.switching = True
    old = store.get("model") or ""
    st = {"t0": time.time(), "last": 0.0}

    def show(text, kind="dim"):
        E.say(text, kind, key="model-switch")

    def prog(done, total, status):
        now = time.time()
        if now - st["last"] < 0.5 and done < total:
            return
        st["last"] = now
        if total and done:
            secs = max(0.5, now - st["t0"])
            speed = done / secs
            left = (total - done) / speed if speed else 0
            show(f"Downloading the fast version: {done / 1024 ** 3:.1f} of {total / 1024 ** 3:.1f} GB ({done * 100 // total}%), "
                 f"{speed / 1024 ** 2:.0f} MB/s, about {max(1, int(left // 60))} min left. You can keep chatting meanwhile.")
        else:
            show(f"Downloading the fast version: {status or 'starting'}...")
    try:
        if not _m.ollama_running() and not _m.start_ollama():
            raise RuntimeError(_m.start_problem_text())
        if not any(m == tag for m in _m.installed()):
            show("Downloading the fast version: connecting...")
            _m.pull(tag, prog)
    except Exception as ex:
        show(f"Couldn't download {tag}: {ex}" + (" ARMSTRONG will try again next time it starts." if auto else ""), "alert")
        E.switching = False
        return
    store.save({"model": tag, "previous_model": ""})
    E.chat.reset()
    removed = ""
    if old and _m.fast_alternative(old) == tag:
        try:
            _m.delete(old)
            removed = " The slow version was removed to free its space."
        except Exception:
            store.save({"previous_model": old})
            removed = " Type 'model delete old' to free the slow version's space."
    show(f"Done: now using the fast version ({tag}). Same abilities, much quicker replies.{removed}", "accent")
    E.switching = False
    try:
        from armstrong.services.ai import ctx_size
        _m.warm_up(tag, store.get("keep_alive", "30m"), ctx_size())
    except Exception:
        pass


# ====================================================================== updates (the ARMSTRONG program, and the desktop app itself)
def _friendly_update_error(m):
    from armstrong.services import updater
    return updater.friendly_error(m) if hasattr(updater, "friendly_error") else m


def _check_updates(E, quiet=False):
    from armstrong.services import updater
    newer, m = updater.check()
    if newer:
        if E.announced_update != m["version"]:
            E.announced_update = m["version"]
            E.emit("update_available", {"version": m["version"], "notes": m.get("notes", "")})
    elif not quiet:
        E.say(_friendly_update_error(m) if isinstance(m, str) else f"You're on the latest version ({VERSION}).", "system")
    return newer, m


def _install_update(E):
    from armstrong.services import updater
    E.say("Checking for updates...", "dim")
    newer, m = updater.check()
    if not newer:
        return E.say(_friendly_update_error(m) if isinstance(m, str) else f"You're on the latest version ({VERSION}).", "system")
    last = [-25]

    def prog(p):
        if p >= last[0] + 25 or p == 100:
            last[0] = p
            E.say(f"Downloading ARMSTRONG {m['version']}... {p}%", "dim", key="update")
    try:
        updater.apply(m, prog)
    except Exception as ex:
        return E.say(f"Update failed, nothing was changed: {ex}", "alert")
    E.say(f"Updated to {m['version']}. Restarting...", "accent")
    time.sleep(1.5)
    E.action("restart")


@rpc("updates.check")
def updates_check(E):
    from armstrong.services import updater
    newer, m = updater.check()
    if newer:
        return f"Version {m['version']} is available: {m.get('notes', '')}"
    return _friendly_update_error(m) if isinstance(m, str) else f"You're up to date ({VERSION})."


@rpc("updates.install")
def updates_install(E):
    """Settings > Updates > UPDATE NOW. Progress goes to the 'up-status' line; the app restarts the engine afterwards."""
    from armstrong.services import updater
    E.status("up-status", "Checking...")
    newer, m = updater.check()
    if not newer:
        E.status("up-status", _friendly_update_error(m) if isinstance(m, str) else f"You're up to date ({VERSION}).")
        return False
    try:
        updater.apply(m, lambda p: E.status("up-status", f"Downloading {m['version']}... {p}%"))
    except Exception as ex:
        E.status("up-status", f"Update failed, nothing was changed: {ex}")
        return False
    E.status("up-status", f"Updated to {m['version']}. Restarting...")
    time.sleep(1.2)
    E.action("restart")
    return True


@rpc("updates.rollback")
def updates_rollback(E):
    from armstrong.services import updater
    msg = updater.rollback()
    if msg.startswith("Went back"):
        E.status("up-status", msg.replace("Restart ARMSTRONG.", "Restarting..."))
        time.sleep(1.2)
        E.action("restart")
        return True
    E.status("up-status", msg)
    return False


@rpc("updates.run_install")
def updates_run_install(E):
    bg(_install_update, E)
    return True


def _desktop_dir():
    from armstrong.services import updater
    return updater.APP / "desktop"


@rpc("desktop.check")
def desktop_check(E, current):
    """Is a newer desktop app published (the "desktop" entry in latest.json)?"""
    from armstrong.services import updater
    _, m = updater.check()
    if not isinstance(m, dict):
        return {"newer": False, "message": _friendly_update_error(m)}
    d = m.get("desktop") or {}
    if not d.get("version") or not d.get("url") or not d.get("sha256"):
        return {"newer": False, "message": "No desktop app update is published."}
    newer = updater._v(d["version"]) > updater._v(current or "0")
    return {"newer": newer, "version": d["version"], "notes": d.get("notes", ""),
            "message": f"Desktop app {d['version']} is available." if newer else f"The desktop app is up to date ({current})."}


@rpc("desktop.update")
def desktop_update(E, current):
    """Download the newer desktop app, check its fingerprint and swap it in. The running files are renamed to *.old
    (Windows allows that) and removed the next time the app starts. The app then relaunches itself."""
    from armstrong.services import updater
    info = desktop_check(E, current)
    if not info.get("newer"):
        return {"ok": False, "message": info.get("message")}
    _, m = updater.check()
    d = m["desktop"]
    target = _desktop_dir()
    msg = updater.install_desktop(d, target, lambda p: E.status("desk-status", f"Downloading the desktop app {d['version']}... {p}%"),
                                  replace_running=True)
    exe = target / "ARMSTRONG Desktop.exe"
    return {"ok": True, "message": msg, "exe": str(exe)}


# ====================================================================== settings (shared with the terminal app's Settings)
def _settings_for_ui():
    s = store.settings()
    out = json.loads(json.dumps(s, default=str))
    out["_secrets"] = {"cider_token": store.get_secret("cider_token", "") or "",
                       "spotify_connected": bool((store.get_secret("spotify_tokens") or {}).get("refresh_token"))}
    return out


@rpc("settings.get")
def settings_get(E):
    return _settings_for_ui()


@rpc("settings.set")
def settings_set(E, path, value):
    """Save one setting, e.g. path='visualizer.fps'. Secrets go to the encrypted store."""
    if path == "cider_token":
        store.set_secret("cider_token", str(value).strip())
        return True
    if path == "hidden_tiles":
        cur = store.read_json("settings.json", {}) or {}
        cur["hidden_tiles"] = sorted(set(value or []))
        store.write_json("settings.json", cur)
        return True
    d = value
    for p in reversed(path.split(".")):
        d = {p: d}
    store.save(d)
    if path.startswith("visualizer."):
        E.viz.restart_if_running()
    return True


@rpc("settings.status")
def settings_status(E):
    from armstrong.services import home, mail, memory, updater
    s = store.settings()
    prov = s["music_provider"]
    if prov == "cider":
        music_ok = bool(store.get_secret("cider_token"))
    elif prov == "spotify":
        music_ok = bool((store.get_secret("spotify_tokens") or {}).get("refresh_token"))
    else:
        try:
            music_ok = prov != "none" and music.provider().ready()[0]
        except Exception:
            music_ok = False
    return {"custom": True, "startup": None, "music": music_ok, "home": s["home_enabled"] and bool(home.devices()),
            "model": bool(s["model"]) or (s.get("engine") == "native" and bool((s.get("brain") or {}).get("models", {}).get("main"))), "mail": mail.configured(), "web": bool(s["web"]["overview"] and (s["model"] or s.get("engine") == "native")),
            "updates": bool(updater.channel_url()), "help": None, "memory": memory.enabled(), "desktop": None}


@rpc("settings.static")
def settings_static(E):
    """Fixed lists the settings pages are built from (labels, choices, help text)."""
    from armstrong import setup_texts
    from armstrong.services import audio, home, models, widgets as WG
    return {"theme_keys": list(themes.KEYS), "theme_labels": themes.LABELS, "frames": [[k, art.frame_label(k)] for k in art.FRAMES],
            "frame_gallery": art.frame_gallery(), "viz_styles": list(audio.STYLES.items()), "windows": P.WIN,
            "viz_sources": [["all", "Everything you hear"]] + ([] if audio.WIN else [[n, n] for n, _ in audio.linux_apps()]),
            "home_kinds": list(home.KINDS.items()), "home_forms": setup_texts.HOME_FORMS, "mail_help": setup_texts.MAIL_HELP,
            "features": list(models.FEATURES.items()), "widget_kinds": [[k, v[0], v[1], v[2]] for k, v in WG.KINDS.items()],
            "widget_frames": WG.FRAMES, "big_fonts": WG.BIG_FONTS, "needs_content": sorted(WG.NEEDS_CONTENT),
            "builtin_tiles": [[k, v[0]] for k, v in layout.BUILTIN.items()], "version": VERSION,
            "memory_max": __import__("armstrong.services.memory", fromlist=["x"]).MAX_LEN,
            "encrypted": store.WIN, "help_html": help_html(E, 96)}


# ---------------------------------------------------------------- themes
@rpc("themes.list")
def themes_list(E):
    return {"names": list(themes.all_themes()), "presets": list(themes.PRESETS), "current": store.get("theme", "Phosphor"),
            "colors": themes.current()}


def _slider(fg, bg_):
    return {"level": themes.lightness(fg), "contrast": themes.contrast(fg, bg_),
            "ramp": [themes.with_lightness(fg, i / 39) for i in range(40)]}


@rpc("themes.pick")
def themes_pick(E, name):
    store.save({"theme": name})
    c = themes.current()
    return {"colors": c, "name": name, "theme": _theme_payload(), "slider": _slider(c["primary"], c["background"])}


def _save_edit(name, edit):
    name = name if name not in themes.PRESETS else name + " (custom)"
    name = themes.save_custom(name, edit)
    store.save({"theme": name})
    c = themes.current()
    return {"name": name, "colors": c, "theme": _theme_payload(), "slider": _slider(c["primary"], c["background"])}


@rpc("themes.set_color")
def themes_set_color(E, key, color):
    edit = dict(themes.current())
    edit[key] = themes.norm(color, edit.get(key))
    return _save_edit(store.get("theme", "Phosphor"), edit)


@rpc("themes.text_level")
def themes_text_level(E, level=None, fix=False):
    edit = dict(themes.current())
    if fix:
        level = themes.readable_level(edit["primary"], edit["background"])
    delta = float(level) - themes.lightness(edit["primary"])
    edit["primary"] = themes.with_lightness(edit["primary"], float(level))
    edit["secondary"] = themes.with_lightness(edit["secondary"], themes.lightness(edit["secondary"]) + delta)
    out = _save_edit(store.get("theme", "Phosphor"), edit)
    out["message"] = f"Text adjusted: contrast {themes.contrast(edit['primary'], edit['background']):.1f}:1" if fix else ""
    return out


@rpc("themes.slider")
def themes_slider(E):
    c = themes.current()
    return _slider(c["primary"], c["background"])


@rpc("themes.save")
def themes_save(E, name):
    name = themes.save_custom(name or "My theme", dict(themes.current()))
    store.save({"theme": name})
    return {"name": name, "theme": _theme_payload()}


@rpc("themes.delete")
def themes_delete(E):
    name = store.get("theme", "Phosphor")
    if name in themes.PRESETS:
        return {"ok": False, "message": "Built-in themes can't be deleted."}
    themes.delete_custom(name)
    store.save({"theme": "Phosphor"})
    return {"ok": True, "theme": _theme_payload()}


# ---------------------------------------------------------------- start-up art
def _art_current():
    p = store.path("splash.txt")
    return art.clean(p.read_text(encoding="utf-8", errors="replace")) if p.exists() else art.clean(art.DEFAULT_ART)


@rpc("art.preview")
def art_preview(E):
    sp = store.get("splash")
    lines = art.frame(_art_current(), sp.get("frame", "none"), 1, sp.get("double_width", False))
    col = sp.get("color") if (sp.get("color") and not sp.get("use_theme", True)) else themes.current()["primary"]
    return {"lines": lines, "color": col}


@rpc("art.load")
def art_load(E, path):
    lines = art.load_file(path)
    if not lines:
        raise RuntimeError("That doesn't contain any art.")
    art.save_art(lines)
    return art_preview(E)


@rpc("art.paste")
def art_paste(E, text):
    lines = art.clean(text)
    if not lines:
        raise RuntimeError("That doesn't contain any art.")
    art.save_art(lines)
    return art_preview(E)


@rpc("art.default")
def art_default(E):
    art.reset_art()
    return art_preview(E)


# ---------------------------------------------------------------- special days
@rpc("events.check")
def events_check(E, birthday=None, custom=None):
    """Check dates typed in Settings > Customisation > Special days; save them if they can be read."""
    if birthday is not None:
        v = birthday.strip()
        if v and not events.parse_day(v):
            return "Birthday: type it like '21 Mar' or '21/03'."
        store.save({"events": {"birthday": v}})
        return ""
    if custom is not None:
        lines = [l for l in custom.splitlines() if l.strip()]
        bad = [l for l in lines if not events.parse_day(l)]
        store.save({"events": {"custom": custom[:4000]}})
        return f"I can't read the date in: {bad[0][:40]}" if bad else ""
    return ""


# ---------------------------------------------------------------- hotkey and which app it opens
@rpc("hotkey.set")
def hotkey_set(E, key):
    return P.set_hotkey(key)


@rpc("hotkey.clear")
def hotkey_clear(E):
    store.save({"hotkey": ""})
    return P.set_hotkey("")


# ====================================================================== the main screen's widgets
@rpc("layout.get")
def layout_get(E, compact=False, banner_rows=4):
    ids = list(layout.BUILTIN) + [w["id"] for w in layout.custom_widgets()]
    return {"positions": {tid: layout.position(tid, bool(compact), int(banner_rows)) for tid in ids},
            "hidden": sorted(layout.hidden()), "saved": sorted((store.get("layout", {}) or {}).keys())}


@rpc("layout.save")
def layout_save(E, tid, pos):
    layout.save_position(tid, {"anchor": pos.get("anchor", "left"), "x": int(pos.get("x", 0)), "y": int(pos.get("y", 0))})
    return True


@rpc("layout.reset")
def layout_reset(E):
    layout.reset_layout()
    return True


@rpc("layout.set_hidden")
def layout_set_hidden(E, tid, hide):
    layout.set_hidden(tid, bool(hide))
    return sorted(layout.hidden())


class WidgetHost:
    """Draws your own widgets and pushes them to the app when they change (clocks tick, animations move, command,
    web and 'Ask ARMSTRONG' widgets refresh in the background)."""

    def __init__(self, engine):
        self.E = engine
        self.items = {}            # id -> {"w", "tick", "next", "html", "slow_next"}
        self.lock = threading.Lock()
        self.thread = None

    def listing(self):
        return [{"id": w["id"], "kind": w["kind"], "title": w.get("title", "")} for w in layout.custom_widgets()]

    def sync(self):
        from armstrong.services import widgets as WG
        want = {w["id"]: w for w in layout.custom_widgets()}
        strip = lambda w: {k: v for k, v in w.items() if k != "_last"}
        with self.lock:
            for wid in list(self.items):
                if wid not in want:
                    self.items.pop(wid)
            for wid, w in want.items():
                cur = self.items.get(wid)
                if cur and strip(cur["w"]) == strip(w):
                    continue
                keep = cur["w"].get("_last") if cur else None
                if keep and w.get("kind") in ("command", "web", "ai"):
                    w["_last"] = keep
                self.items[wid] = {"w": w, "tick": 0, "next": 0.0, "html": None, "slow_next": 0.0, "slow_busy": False}
        if self.thread is None:
            self.thread = bg(self._run)
        self.repaint_all()
        return self.listing()

    def repaint_all(self):
        with self.lock:
            for it in self.items.values():
                it["html"] = None
                it["next"] = 0.0

    def _render(self, it):
        from armstrong.services import widgets as WG
        txt = WG.render(it["w"], tick=it["tick"], max_width=max(10, self.E.cols - 2))
        return richhtml.text_html(txt)

    def _run(self):
        from armstrong.services import widgets as WG
        while True:
            now = time.time()
            with self.lock:
                items = list(self.items.items())
            for wid, it in items:
                w = it["w"]
                k = w.get("kind")
                if k in ("command", "web", "ai") and not it["slow_busy"] and now >= it["slow_next"]:
                    it["slow_busy"] = True
                    it["slow_next"] = now + WG.slow_every(w)

                    def slow(it=it):
                        try:
                            WG.refresh_slow(it["w"])
                        finally:
                            it["slow_busy"] = False
                            it["next"] = 0.0
                    bg(slow)
                if now < it["next"]:
                    continue
                every = WG.refresh_every(w)
                if it["html"] is not None and every:
                    it["tick"] += 1
                it["next"] = now + (every if every else (2.0 if k in ("command", "web", "ai") else 3600.0))
                try:
                    html = self._render(it)
                except Exception as e:
                    html = f"({e})"
                if html != it["html"]:
                    it["html"] = html
                    self.E.emit("widget", {"id": wid, "html": html})
            time.sleep(0.05)


@rpc("widgets.sync")
def widgets_sync(E):
    return E.widgets.sync()


@rpc("widgets.list")
def widgets_list(E):
    from armstrong.services import widgets as WG
    return [dict(w, label=WG.label(w["kind"])) for w in layout.custom_widgets()]


@rpc("widgets.preview")
def widgets_preview(E, spec, tick=0, max_width=60):
    from armstrong.services import widgets as WG
    w = dict(spec)
    if w.get("kind") in ("command", "web", "ai"):
        w["_last"] = {"command": "(the command's output shows here)", "web": "(the page's text shows here)",
                      "ai": "(ARMSTRONG's answer shows here)"}[w["kind"]]
    elif w.get("kind") == "picture" and not w.get("picture"):
        w = dict(w, kind="text", content="(pick a picture to see it here)")
    try:
        return richhtml.text_html(WG.render(w, tick=int(tick), max_width=max(30, int(max_width))))
    except Exception as e:
        return f"(can't show this yet: {e})"


@rpc("widgets.save")
def widgets_save(E, spec, editing=None):
    from armstrong.services import widgets as WG
    w = dict(spec)
    kind = w.get("kind")
    if kind == "picture" and not w.get("picture"):
        return {"ok": False, "message": "Pick a picture first (BROWSE), and wait for the preview."}
    if kind in WG.NEEDS_CONTENT - {"picture"} and not str(w.get("content", "")).strip():
        return {"ok": False, "message": "Fill in the box first."}
    if kind == "ai" and not store.get("model"):
        return {"ok": False, "message": "An 'Ask ARMSTRONG' widget needs an AI model: pick one in Settings > AI model."}
    if kind == "web" and w.get("content", "").strip() and not w["content"].strip().startswith(("http://", "https://")):
        w["content"] = "https://" + w["content"].strip()
    if editing:
        ws = layout.custom_widgets()
        for i, old in enumerate(ws):
            if old["id"] == editing:
                ws[i] = dict(w, id=old["id"])
        layout.save_custom(ws)
        msg = "Saved. Close settings to see it."
    else:
        layout.add_custom(w)
        msg = "Added. Close settings to see it, or press ARRANGE ON SCREEN to place it."
    E.widgets.sync()
    return {"ok": True, "message": msg}


@rpc("widgets.delete")
def widgets_delete(E, wid):
    layout.delete_custom(wid)
    E.widgets.sync()
    return True


@rpc("widgets.share")
def widgets_share(E, wid):
    from armstrong.services import widgets as WG
    w = next((x for x in layout.custom_widgets() if x["id"] == wid), None)
    if not w:
        raise RuntimeError("That widget no longer exists.")
    return WG.share_code(w)


@rpc("widgets.import")
def widgets_import(E, code):
    from armstrong.services import widgets as WG
    w = WG.from_code(code)
    return {"widget": w, "risky": WG.risky(w)}


@rpc("widgets.picture")
def widgets_picture(E, path, cols=30, rows=10, mode="ascii"):
    from armstrong.services import widgets as WG
    try:
        return {"ok": True, "markup": WG.make_picture(path, int(cols), int(rows), mode),
                "message": "Picture ready. It's stored inside the widget, so you can move or delete the file."}
    except ValueError as e:
        return {"ok": False, "markup": "", "message": str(e)}


@rpc("widgets.ai_design")
def widgets_ai_design(E, description):
    from armstrong.services import widgets as WG
    if not store.get("model"):
        raise RuntimeError("Asking ARMSTRONG needs an AI model: pick one in Settings > AI model.")
    return WG.ai_design(description)


# ====================================================================== the audio visualizer
class VizHost:
    def __init__(self, engine):
        self.E = engine
        self.capture, self.cfg, self.running, self.paused = None, {}, False, False
        self._gen = 0
        self._lock = threading.Lock()

    def start(self, cfg):
        self.stop()
        cfg = dict(cfg or {})
        if not cfg.get("enabled", True):
            return
        from armstrong.services.audio import Capture
        fps = max(5, min(60, int(cfg.get("fps", 15))))
        if (os.cpu_count() or 4) <= 4:
            fps = min(fps, 10)
        with self._lock:
            self._gen += 1
            gen = self._gen
            self.cfg = cfg
            self.capture = Capture(bands=max(8, int(cfg.get("width", 16))), source=cfg.get("source", "all"), fps=fps)
            self.running = True
        bg(self._run, gen, fps)

    def restart_if_running(self):
        if self.running:
            self.start(dict(self.cfg, **{k: v for k, v in (store.get("visualizer", {}) or {}).items() if k != "enabled"}))

    def stop(self):
        with self._lock:
            self._gen += 1
            if self.capture:
                self.capture.stop()
            self.capture, self.running = None, False

    def _run(self, gen, fps):
        from armstrong.services.audio import render
        last = None
        while gen == self._gen and self.capture is not None:
            time.sleep(1 / fps)
            if self.paused:
                continue
            cap = self.capture
            if cap is None:
                break
            lv = list(cap.levels)
            q = tuple(round(v * 16) for v in lv)
            if q == last:
                continue
            last = q
            t = themes.current()
            cfg = self.cfg
            col = cfg.get("color") or t["primary"]
            peak = cfg.get("peak_color") or t["secondary"]
            nrows = max(1, min(6, int(cfg.get("rows", 2))))
            rows = render(lv, int(cfg.get("width", 16)), nrows, cfg.get("style", "bars"))
            quiet = not any(v > 0.02 for v in lv)
            colors = [t["dim"] if quiet else (peak if (r == 0 and nrows > 1) or (nrows == 1 and max(lv) > 0.85) else col)
                      for r in range(nrows)]
            self.E.emit("viz", {"rows": rows, "colors": colors, "status": getattr(cap, "status", "")})


@rpc("viz.start")
def viz_start(E, force=False):
    cfg = dict(store.get("visualizer", {}))
    if force:
        cfg["enabled"] = True
    E.viz.start(cfg)
    return True


@rpc("viz.stop")
def viz_stop(E):
    E.viz.stop()
    return True


# ====================================================================== music
def _home_buttons():
    from armstrong.services import home
    if not home.enabled() or not home.devices():
        return []
    devs = [d for d in home.devices() if d["type"] != "scene" and not d.get("hidden")][:5]
    return [{"id": d["id"], "label": d["name"].upper()[:14]} for d in devs]


@rpc("music.transport")
def music_transport(E, action):
    return music.provider().transport(action)


@rpc("music.volume")
def music_volume(E, delta=None, value=None):
    m = music.provider()
    if value is None:
        value = (m.volume() or 50) + int(delta or 0)
    m.set_volume(max(0, min(100, int(value))))
    bg(_poll_music, E)
    return True


@rpc("music.cider_test")
def music_cider_test(E):
    store.save({"music_provider": "cider"})
    return music.Cider().ready()[1]


@rpc("music.spotify_connect")
def music_spotify_connect(E, client_id):
    store.save({"music_provider": "spotify", "spotify_client_id": client_id.strip()})
    return music.Spotify().login(client_id.strip(), int(store.get("spotify_port", 8888)))[1]


@rpc("music.spotify_disconnect")
def music_spotify_disconnect(E):
    store.set_secret("spotify_tokens", None)
    return "Disconnected."


@rpc("music.refresh_playlists")
def music_refresh_playlists(E):
    return f"{len(music.provider().playlists(refresh=True))} playlists found."


@rpc("music.show")
def music_show(E, show=True):
    r = E.cmd.handle("music show" if show else "music hide")
    return r.text if r else ""


# ====================================================================== home
@rpc("home.state")
def home_state(E):
    from armstrong.services import home
    return {"enabled": home.enabled(), "devices": home.devices(), "hubs": home.hubs(), "neutral": home.NEUTRAL,
            "buttons": _home_buttons()}


@rpc("home.states")
def home_states(E):
    from armstrong.services import home
    return home.states()


@rpc("home.set")
def home_set(E, id, on=None, level=None, temp=None):
    from armstrong.services import home
    d = next((x for x in home.devices() if x["id"] == id), None)
    if not d:
        raise RuntimeError("That device is no longer set up.")
    home.set_device(d, on=on, level=level, temp=temp)
    return True


@rpc("home.control")
def home_control(E, target, state="toggle", level=None):
    from armstrong.services import home
    return home.control(target, state, level)


@rpc("home.rename")
def home_rename(E, id, name):
    from armstrong.services import home
    home.rename_device(id, name)
    return True


@rpc("home.hide")
def home_hide(E, id, hidden):
    from armstrong.services import home
    home.set_hidden(id, bool(hidden))
    return True


@rpc("home.remove")
def home_remove(E, id):
    from armstrong.services import home
    home.remove_device(id)
    return True


@rpc("home.sync")
def home_sync(E, hub_id):
    from armstrong.services import home
    hub = next((h for h in home.hubs() if h["id"] == hub_id), None)
    if not hub:
        raise RuntimeError("Pick a connection first.")
    return f"{home.sync(hub)} devices and scenes."


@rpc("home.remove_hub")
def home_remove_hub(E, hub_id):
    from armstrong.services import home
    hub = next((h for h in home.hubs() if h["id"] == hub_id), None)
    if hub:
        home.remove_hub(hub_id)
        return f"Disconnected {hub['name']} and forgot its key."
    return "Pick a connection first."


@rpc("home.find")
def home_find(E, kind):
    from armstrong.services import home
    found = home.discover_dirigera() if kind == "dirigera" else home.discover_hue()
    if not found:
        return {"address": "", "message": "Nothing found. Type the IP address instead (it's in the maker's app)."}
    return {"address": found[0], "message": f"Found it at {found[0]}." + (f" (also: {', '.join(found[1:])})" if found[1:] else "")
            + " Now press CONNECT & IMPORT."}


@rpc("home.connect")
def home_connect(E, kind, a, b="", c=""):
    """Connect a hub (or add a single web-link device). Progress goes to the 'dev-add-status' line."""
    from armstrong import setup_texts
    from armstrong.services import home
    say = lambda m: E.status("dev-add-status", m)
    a, b, c = (a or "").strip(), (b or "").strip(), (c or "").strip()
    if not a:
        return "Fill in the " + setup_texts.HOME_FORMS[kind][0].lower() + " first."

    def done(hub):
        n = home.sync(hub)
        store.save({"home_enabled": True})
        return f"Connected. Imported {n} devices and scenes. Type 'home' to control them."
    if kind == "http":
        if not (b and c):
            return "Fill in the name and both links."
        home.add_device({"name": c, "kind": "http", "type": "plug", "on_url": a, "off_url": b})
        store.save({"home_enabled": True})
        return f"Added {c}."
    if kind == "dirigera":
        tok, msg = home.dirigera_pair(a, on_waiting=lambda: say("Now press the action button on the bottom of the hub (you have 90 seconds)..."))
        return done(home.add_hub(kind, a, tok)) if tok else msg
    if kind == "hue":
        say("Press the round button on the Hue bridge now (30 seconds)...")
        key, msg = home.hue_pair(a)
        return done(home.add_hub(kind, a, key)) if key else msg
    if kind == "tradfri":
        if not b:
            return "Type the security code from the bottom of the gateway."
        say("Pairing (the first time this installs a small extra package; it can take a minute)...")
        cred, msg = home.tradfri_pair(a, b)
        return done(home.add_hub(kind, a, cred)) if cred else msg
    url = a if a.startswith(("http://", "https://")) else "http://" + a
    if not b:
        return "Paste a long-lived token from Home Assistant."
    say("Connecting to Home Assistant...")
    try:
        home.ha_check(url, b)
    except Exception as e:
        return f"Home Assistant said no: {e}. Check the address and the token."
    return done(home.add_hub(kind, url, b, "Apple Home (via Home Assistant)" if kind == "applehome" else "Home Assistant"))


# ====================================================================== mail
def _msg_out(m):
    from armstrong.core.pagerender import short_date
    d = dict(m)
    d["date_short"] = short_date(m.get("when"))
    d["when"] = m["when"].isoformat() if m.get("when") else ""
    return d


@rpc("mail.state")
def mail_state(E):
    from armstrong.services import mail
    return {"configured": mail.configured(), "enabled": store.get("mail_enabled", False),
            "accounts": [{"id": a["id"], "address": a["address"], "server": a["server"]} for a in mail.accounts()]}


@rpc("mail.gather")
def mail_gather(E, count=40, before=None, search=None):
    from armstrong.services import mail
    try:
        msgs, errs = mail.gather(int(count), before=before or None, search=search or None)
    except Exception as e:
        msgs, errs = [], [str(e)]
    return {"msgs": [_msg_out(m) for m in msgs], "errors": errs, "multi": len(mail.accounts()) > 1, "accounts": len(mail.accounts())}


@rpc("mail.read")
def mail_read(E, key, cols=100):
    from rich.style import Style
    from armstrong.core.pagerender import linkify, render_page
    from armstrong.services import mail, web
    e = mail.read(key)
    t = themes.current()
    links = []
    if e.get("html"):
        _, blocks = web.html_to_blocks(e["html"], "")
        body = render_page(blocks, {}, t, links, "off", width=max(40, min(110, int(cols))))
    else:
        body = linkify(e["body"] or "(this email has no text)", Style(color=t["primary"]), t, links)
    out = {k: e.get(k) for k in ("subject", "from", "to", "cc", "date", "account")}
    out["attachments"] = [{"name": a["name"], "size": a["size"]} for a in e.get("attachments", [])]
    out["body_html"] = richhtml.to_html(body, max(40, min(110, int(cols))))
    out["links"] = links
    out["multi"] = len(mail.accounts()) > 1
    return out


@rpc("mail.save_attachments")
def mail_save_attachments(E, key):
    from armstrong.services import mail
    saved = mail.save_attachments(key)
    return f"Saved {len(saved)} file(s) to Downloads." if saved else "This email has no attachments."


@rpc("mail.add")
def mail_add(E, address, password, server=""):
    from armstrong.services import mail
    address, server = address.strip(), (server or "").strip()
    if "@" not in address or not password:
        return {"ok": False, "message": "Type the email address and its app password."}
    if mail.is_microsoft(address) and not server:
        return {"ok": False, "message": "Outlook.com / Hotmail don't allow app passwords for other apps any more, so they can't be added."}
    server = server or mail.guess_server(address)
    acct = mail.add_account(address, password, server)
    try:
        n = mail.test(acct)
    except Exception as e:
        mail.remove_account(acct["id"])
        return {"ok": False, "server": server, "message": f"Couldn't sign in: {e}. Check the app password and the server."}
    store.save({"mail_enabled": True})
    return {"ok": True, "server": server, "message": f"Added. {n} emails in the inbox. Type 'mailbox' to read them."}


@rpc("mail.test")
def mail_test(E, id):
    from armstrong.services import mail
    a = next((x for x in mail.accounts() if x["id"] == id), None)
    return f"Connected: {mail.test(a)} emails in the inbox." if a else "Pick an account first."


@rpc("mail.remove")
def mail_remove(E, id):
    from armstrong.services import mail
    a = next((x for x in mail.accounts() if x["id"] == id), None)
    if not a:
        return "Pick an account first."
    mail.remove_account(id)
    return f"Removed {a['address']} and forgot its password."


@rpc("mail.help")
def mail_help(E, address=""):
    from armstrong import setup_texts
    from armstrong.services import mail
    return setup_texts.MAIL_HELP[setup_texts.mail_help_key(address, mail.is_microsoft)]


# ====================================================================== steam
@rpc("steam.find_games")
def steam_find_games(E):
    from armstrong.services import steam
    return f"{len(steam.games())} installed games found."


@rpc("steam.nicknames")
def steam_nicknames(E):
    from armstrong.services import steam
    return [[k, v["name"]] for k, v in sorted(steam.nicknames().items())]


@rpc("steam.nick_add")
def steam_nick_add(E, short, game):
    from armstrong.services import steam
    short, game = short.strip(), game.strip()
    if not short or not game:
        return {"ok": False, "message": "Type a nickname and part of the game's name."}
    g = steam.find(game)
    if not g:
        m = steam.matches(game)
        return {"ok": False, "message": ("Be more specific: " + ", ".join(x[1]["name"] for x in m[:3])) if m else f"No installed game matches '{game}'."}
    k = steam.set_nickname(short, g)
    return {"ok": True, "message": f"'{k}' now starts {g['name']}."}


# ====================================================================== web (search + page viewer)
class WebHost:
    def __init__(self, engine):
        self.E = engine
        self.gen = 0
        self.pgen = 0
        self.cache = {}

    def search(self, q):
        from armstrong.services import ai, web
        self.gen += 1
        gen = self.gen
        try:
            res = web.search(q, 8)[:5]
        except Exception as e:
            self.E.emit("web.ai", {"gen": gen, "note": f"The search didn't work: {e}"})
            return {"gen": gen, "results": []}
        bg(self._overview, q, res, gen)
        return {"gen": gen, "results": res}

    def _overview(self, q, res, gen):
        from armstrong.services import ai, web
        if not res:
            return self.E.emit("web.ai", {"gen": gen, "note": "No results."})
        problem = ai.overview_problem()
        if problem:
            return self.E.emit("web.ai", {"gen": gen, "note": problem})
        self.E.emit("web.ai", {"gen": gen, "note": "Reading the top results..."})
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
        got = {"any": False}

        def on_text(chunk):
            if gen == self.gen:
                got["any"] = True
                self.E.emit("web.ai", {"gen": gen, "text": chunk})
        try:
            ai.overview(q, sources, on_text, cancelled=lambda: gen != self.gen)
        except Exception as e:
            self.E.emit("web.ai", {"gen": gen, "note": f"No AI overview: {e}"})
            return
        if gen == self.gen and not got["any"]:
            self.E.emit("web.ai", {"gen": gen, "note": "The AI had nothing to add. The results are below."})

    def page(self, url, cols):
        from armstrong.core.pagerender import MAX_PICS, render_page
        from armstrong.services import picture, web
        self.pgen += 1
        gen = self.pgen
        page = self.cache.get(url) or web.load_page(url)
        self.cache[page["url"]] = page
        if len(self.cache) > 6:
            self.cache.pop(next(iter(self.cache)))
        mode = store.get("web.pictures", "ascii")
        pics = {}
        width = max(40, min(110, int(cols) - 8))
        t = themes.current()

        def paint():
            links = []
            txt = render_page(page["blocks"], pics, t, links, mode, width=width)
            return richhtml.to_html(txt, width + 2), links
        html, links = paint()
        imgs = [(i, s.split("\t", 1)[0]) for i, (k, s) in enumerate(page["blocks"]) if k == "img"]
        if mode != "off" and imgs:
            if not picture.available():
                for i, _ in imgs:
                    pics[i] = False
                html, links = paint()
            else:
                for i, _ in imgs[MAX_PICS:]:
                    pics[i] = False
                pcols = max(24, min(100, int(cols) - 8))

                def load_all():
                    state = {"last": 0.0, "dirty": False}

                    def load(item):
                        i, src = item
                        if gen != self.pgen:
                            return
                        data = web.fetch_bytes(src)
                        a = picture.to_text(data, pcols, mode, t["primary"], t["background"]) if data else None
                        pics[i] = a if a is not None else False
                        state["dirty"] = True
                        if time.time() - state["last"] > 0.3 and gen == self.pgen:
                            state["last"] = time.time()
                            state["dirty"] = False
                            h, l = paint()
                            self.E.emit("web.page", {"gen": gen, "html": h, "links": l})
                    with ThreadPoolExecutor(4) as ex:
                        list(ex.map(load, imgs[:MAX_PICS]))
                    if gen == self.pgen and state["dirty"]:
                        h, l = paint()
                        self.E.emit("web.page", {"gen": gen, "html": h, "links": l})
                bg(load_all)
        return {"gen": gen, "url": page["url"], "title": page.get("title", ""), "html": html, "links": links}


@rpc("web.search")
def web_search(E, q):
    return E.web.search(q)


@rpc("web.page")
def web_page(E, url, cols=110):
    return E.web.page(url, cols)


@rpc("web.cancel")
def web_cancel(E):
    E.web.gen += 1
    E.web.pgen += 1
    return True


@rpc("web.normalize")
def web_normalize(E, text):
    from armstrong.services import web
    return web.normalize_url(text)


# ====================================================================== AI models
@rpc("models.info")
def models_info(E, wanted=None):
    from armstrong.services import models
    wanted = wanted or ["chat", "tools"]
    if not hasattr(E, "_hw"):
        E._hw = models.hardware()
    hw = E._hw
    best, _ = models.recommend(wanted, hw)
    needs = models.needs_text(wanted) + (f"\nRecommended for this computer: {best['name']} ({best['tag']})" if best
                                         else "\nNothing with those features fits this computer.")
    rec = []
    for u, label in (("gaming", "While gaming   "), ("work", "Work / everyday")):
        m, why = models.recommend_for(u, wanted, hw)
        rec.append(f"{label}  {m['name']} ({m['size']:.1f} GB): {why}" if m else f"{label}  {why}")
    marks = {"gpu": "[+]", "cpu": "[~]", None: "[x]"}
    shown = [m for m in models.CATALOG if set(wanted) | {"chat"} <= set(m["features"])]
    rows = [{"tag": m["tag"], "template_from": m.get("template_from"),
             "label": f"{marks[models.fits(m, hw)]} {m['name']:<32} {m['size']:>4.1f} GB   RAM {m['ram']:>2} GB   GPU {m['vram']:>2} GB"
                      + ("   * recommended" if best and m is best else "")} for m in shown]
    gpu = f"{hw['gpu']} with {hw['vram']:.0f} GB" if hw["gpu"] else "no NVIDIA GPU found (models run on the CPU)"
    return {"computer": f"{hw['ram']:.0f} GB RAM, {hw['cpus']} CPU threads, {gpu}", "needs": needs, "rec": "\n".join(rec),
            "catalog": rows, "current": store.get("model") or "none"}


@rpc("models.installed")
def models_installed(E):
    from armstrong.services import models
    names = models.installed()
    running = bool(names) or models.ollama_running()
    items = [{"tag": n, "label": models.display_name(n) + (f"   ({n})" if models.display_name(n) != n else "")
              + ("   <- in use" if n == store.get("model") else "")} for n in names]
    if items:
        return {"items": items, "note": ""}
    if running:
        return {"items": [], "note": "None yet: pick one above and press INSTALL."}
    if models.find_ollama():
        ok = models.start_ollama(60)
        if ok:
            return models_installed(E)
        return {"items": [], "note": "Ollama didn't start: the reason is just below.", "problem": models.start_problem_text()}
    return {"items": [], "note": "Ollama isn't installed. Get it free from ollama.com (it runs the AI), then come back here."}


@rpc("models.install")
def models_install(E, tag, template_from=None):
    """Download and use a model. Progress goes to 'model-status' (text) and 'model-prog' (percent) events."""
    from armstrong.services import models
    need = next((m["size"] for m in models.CATALOG if m["tag"] == tag), 0) * 1024 ** 3
    free = models.free_space(models.models_dir())
    if need and 0 <= free < need + 512 * 1024 ** 2:
        return (f"Not enough space: {tag} needs {need / 1024 ** 3:.1f} GB but only {free / 1024 ** 3:.1f} GB is free there. "
                "Pick another drive under WHERE AI MODELS ARE KEPT (further down).")
    if not models.ollama_running():
        E.status("model-status", "Starting Ollama (the AI engine, up to a minute the first time)... the download begins by itself.")
        if not models.start_ollama(60):
            return models.start_problem_text()

    def prog(done, total, status):
        if total:
            E.emit("progress", {"key": "model-prog", "pct": done * 100 / total})
        E.status("model-status", f"{tag}: {status}")
    models.pull(tag, prog)
    use = tag
    if template_from:
        models.pull(template_from, prog)
        use = "armstrong-" + tag.split("/")[-1].split(":")[0].lower()[:40]
        models.make_alias(use, tag, template_from)
    store.save({"model": use})
    E.emit("progress", {"key": "model-prog", "pct": None})
    return f"Installed. {store.get('bot_name')} now uses {use}."


@rpc("models.use")
def models_use(E, tag):
    from armstrong.services import models
    store.save({"model": tag})
    E.chat.reset()
    return f"Now using {models.display_name(tag)}."


@rpc("models.rename")
def models_rename(E, tag, name):
    from armstrong.services import models
    models.set_display_name(tag, name.strip())
    return f"Renamed to {name.strip()}." if name.strip() else f"Back to its real name, {tag}."


@rpc("models.drives")
def models_drives(E):
    from armstrong.services import models
    cur = models.models_dir()
    free = models.free_space(cur)
    here = os.path.splitdrive(os.path.abspath(cur))[0].upper()
    drives = []
    for root, fr, tot in models.drives():
        tag = "   <- models are here" if os.path.splitdrive(root)[0].upper() == here else ""
        warn = "   (nearly full)" if fr < 8 * 1024 ** 3 else ""
        drives.append({"root": root, "label": f"{root:<6} {fr / 1024 ** 3:>7.1f} GB free of {tot / 1024 ** 3:>6.0f} GB{warn}{tag}"})
    strays = models.stray_models()
    stray = ""
    if strays:
        d, size = strays[0]
        stray = (f"Found {size / 1024 ** 3:.1f} GB of models in {d} that Ollama can't see (they were downloaded before the "
                 "models folder changed). Press MOVE THEM HERE to use them" + (" and free space on that drive." if size else "."))
    return {"where": f"Now: {cur}" + (f"   ({free / 1024 ** 3:.1f} GB free on that drive)" if free >= 0 else ""),
            "drives": drives, "stray": stray, "stray_dir": strays[0][0] if strays else ""}


def _drive_target(root):
    sysdrive = os.environ.get("SystemDrive", "C:").upper()
    if os.path.splitdrive(root)[0].upper() == sysdrive:
        return os.path.join(os.path.expanduser("~"), ".ollama", "models")
    return os.path.join(root, "AI models")


@rpc("models.move_plan")
def models_move_plan(E, root=None, folder=None):
    """First press of a move button: where the models would go and how much would move (nothing is changed yet)."""
    from armstrong.services import models
    if folder is not None:
        if not folder.strip():
            return {"ok": False, "message": "Type a folder or press BROWSE first."}
        target = models.models_target(folder.strip())
        if not models.writable(target):
            return {"ok": False, "message": f"Windows won't let ARMSTRONG write to {target}. Pick a folder you own (not Program Files)."}
    elif root:
        target = _drive_target(root)
    else:
        return {"ok": False, "message": "Pick a drive in the list first."}
    if os.path.normcase(os.path.abspath(target)) == os.path.normcase(os.path.abspath(models.models_dir())):
        return {"ok": False, "message": "Your AI models are already kept there."}
    cur = os.path.normcase(os.path.abspath(models.models_dir()))
    if os.path.normcase(os.path.abspath(target)).startswith(cur + os.sep):
        return {"ok": False, "message": "Pick a folder outside the one your models are in now."}
    have = models.folder_size(models.models_dir()) if os.path.isdir(models.models_dir()) else 0
    return {"ok": True, "target": target, "message": f"Models will go in {target}" + (f" ({have / 1024 ** 3:.1f} GB to move)" if have else "")
            + ". Ollama stops for a moment. Press again to go ahead."}


@rpc("models.move")
def models_move(E, target):
    from armstrong.services import models

    def prog(done, total, msg):
        E.emit("progress", {"key": "drive-prog", "pct": done * 100 / max(1, total)})
        E.status("drive-status", msg)
    msg = models.move_models(target, prog)
    E.emit("progress", {"key": "drive-prog", "pct": None})
    return msg


@rpc("models.stray_move")
def models_stray_move(E, src):
    from armstrong.services import models

    def prog(done, total, msg):
        E.emit("progress", {"key": "drive-prog", "pct": done * 100 / max(1, total)})
        E.status("drive-status", msg)
    msg = models.bring_models_from(src, prog)
    E.emit("progress", {"key": "drive-prog", "pct": None})
    return msg


# ====================================================================== memory
@rpc("memory.info")
def memory_info(E):
    from armstrong.services import memory
    items = memory.all_items()
    n, size = memory.stats()
    return {"settings": memory.settings(), "items": [{"id": it["id"], "text": it["text"], "you": it.get("source") == "you"} for it in items],
            "count": (f"{n} memor{'y' if n == 1 else 'ies'}, using {max(1, size // 1024) if n else 0} KB." if n else "Nothing remembered yet.")}


@rpc("memory.add")
def memory_add(E, text):
    from armstrong.services import memory
    if not text.strip():
        return "Type something to remember first."
    it, how = memory.add(text.strip(), source="you")
    return {"added": "Remembered.", "updated": "Updated a similar memory.", "same": "Already remembered."}.get(how, "")


@rpc("memory.update")
def memory_update(E, id, text):
    from armstrong.services import memory
    memory.update(id, text)
    return "Saved."


@rpc("memory.remove")
def memory_remove(E, id):
    from armstrong.services import memory
    memory.remove(id)
    return "Deleted."


@rpc("memory.clear")
def memory_clear(E):
    from armstrong.services import memory
    memory.clear()
    return "Everything forgotten."


@rpc("memory.smart_get")
def memory_smart_get(E):
    from armstrong.services import memory, models
    if memory.smart_ready():
        return "Smart recall is installed."
    if not models.ollama_running() and not models.start_ollama():
        return "Ollama isn't running, so the helper can't be downloaded yet."
    last = [0]

    def prog(done, total, status):
        pct = int(done * 100 / total) if total else 0
        if pct != last[0]:
            last[0] = pct
            E.status("mem-smart-status", f"Downloading... {pct}%")
    models.pull(memory.EMBED_MODEL, prog)
    store.save({"memory": {"smart": True}})
    return "Done: smart recall is on."


# ====================================================================== run
def main():
    global E
    if sys.platform == "win32":
        try:
            sys.stdin.reconfigure(encoding="utf-8")
            _OUT.reconfigure(encoding="utf-8")
        except Exception:
            pass
    E = Engine()
    E.serve()


if __name__ == "__main__":
    main()
