# ARMSTRONG Desktop (source)

The desktop app for ARMSTRONG, written in Rust with [Tauri 2](https://tauri.app). It gives ARMSTRONG its own
window, tray icon and self-updater, in the same green retro style as the terminal version, with every feature.

It doesn't have a second copy of ARMSTRONG's brain. It starts the installed terminal ARMSTRONG's engine
(`python -m armstrong.engine`) in the background and talks to it, so both versions share one set of settings,
memories, widgets, music and home set-ups, and every fix to ARMSTRONG fixes both.

```
ARMSTRONG Desktop.exe  (Rust + Tauri: window, tray, single instance, dialogs, notifications, relaunch)
   │  draws ui/ (HTML, CSS, JavaScript; no web framework, nothing loaded from the internet)
   │
   └─ JSON lines over stdin/stdout ─►  venv\Scripts\python.exe -u -m armstrong.engine
                                         (the same Python services the terminal version uses)
```

## Folders

| Path | What it is |
|---|---|
| `src-tauri/src/main.rs` | The Rust app: finds ARMSTRONG, starts and restarts the engine, routes messages, tray menu, window close/hide, self-update relaunch, cleans up `*.old` files after an update |
| `src-tauri/tauri.conf.json` | Window (1100×700, min 640×380, dark), app name and id |
| `src-tauri/capabilities/default.json` | The only window, dialog and notification permissions the interface may use |
| `ui/` | The interface: `js/core.js` (engine calls, theme, helpers), `js/main.js` (dashboard, chat, widgets, arrange mode, keys), `js/screens.js` (web search and reader, mailbox, home panel, colour picker), `js/settings.js` (all settings tabs), `js/md.js` (safe markdown) |

## Where it looks for ARMSTRONG

1. `ARMSTRONG_APP_DIR` if set, otherwise the folder above the exe (`...\ARMSTRONG\desktop\ARMSTRONG Desktop.exe`),
   otherwise `%LOCALAPPDATA%\Programs\ARMSTRONG`.
2. Python: `ARMSTRONG_PYTHON` if set, otherwise `venv\Scripts\python.exe` (Windows) or `venv/bin/python`.
3. Data: `%APPDATA%\ARMSTRONG` (or `ARMSTRONG_HOME`), the same folder the terminal version uses.
   The engine's log is `desktop-engine.log` there.

## The engine protocol

One JSON object per line. Requests `{"id": 1, "method": "chat.send", "params": {...}}` get
`{"id": 1, "result": ...}` or `{"id": 1, "error": "..."}`. The engine also sends events at any time:
`{"event": "ai.delta", "data": {...}}` (streaming replies, now playing, stats, weather, widgets, visualizer,
update notices and so on). `armstrong/engine.py` in the main ARMSTRONG folder lists every method.

## Building it

**On GitHub (easiest):** Actions > *Build the desktop app* > *Run workflow*. When it finishes, download
`ARMSTRONG-Desktop-windows` from the run's page. It only runs when you start it.

**On Windows:** install Rust from rustup.rs (with the Visual Studio C++ build tools it asks for), then

```
cd desktop-src\src-tauri
cargo build --release
```

The app is `target\release\armstrong-desktop.exe`. Rename it to `ARMSTRONG Desktop.exe` and put it in
`%LOCALAPPDATA%\Programs\ARMSTRONG\desktop\`.

**On Linux:** the same `cargo build --release` works (it needs the `libwebkit2gtk-4.1-dev` and
`libayatana-appindicator3-dev` packages), and the app runs against a Linux ARMSTRONG install.

## Publishing a new desktop version

1. Change `version` in `src-tauri/Cargo.toml` (the app reads its version from there) and in `src-tauri/tauri.conf.json`.
2. Build it, then zip `ARMSTRONG Desktop.exe` (plus `WebView2Loader.dll` if your build has one) and
   `README.txt` as `ARMSTRONG-Desktop-<version>.zip`.
3. In the main ARMSTRONG folder, run
   `python tools/make_release.py --base-url https://github.com/samam904/ARMSTRONG/releases/download/v<armstrong version>/ --desktop-zip ARMSTRONG-Desktop-<version>.zip --desktop-version <version>`
   and attach everything it makes to that release. Desktop users then see the update in Settings > Updates.

## Privacy

The app has no accounts, analytics or telemetry. The interface is built into the exe and never loads
anything from the internet. Everything a person sets up stays in their own `%APPDATA%\ARMSTRONG` folder.
