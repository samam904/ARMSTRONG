//! ARMSTRONG Desktop: the window, tray, single instance and the bridge to ARMSTRONG's engine.
//!
//! The engine is ARMSTRONG's own Python code (`python -m armstrong.engine`), started from the same installation as the
//! terminal app, so both apps share one set of settings, memories, widgets, music and home set-ups. This program talks
//! to it over its stdin/stdout pipe, one JSON message per line. Nothing listens on the network.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use serde_json::{json, Value};
use std::collections::HashMap;
use std::io::{BufRead, BufReader, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::mpsc;
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};
use tauri::menu::{Menu, MenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Emitter, Manager, State, WindowEvent};

const VERSION: &str = env!("CARGO_PKG_VERSION");

type Reply = mpsc::Sender<Result<Value, String>>;

#[derive(Default)]
struct Engine {
    child: Option<Child>,
    stdin: Option<ChildStdin>,
    pending: HashMap<u64, Reply>,
    generation: u64,
    restarts: Vec<Instant>,
    problem: String,
}

struct Shared {
    engine: Arc<Mutex<Engine>>,
    next_id: AtomicU64,
    close_to_tray: AtomicBool,
    quitting: AtomicBool,
}

// ---------------------------------------------------------------- finding ARMSTRONG
/// The ARMSTRONG installation: the folder holding the `armstrong` package (and the `venv` the installer made).
fn app_dir() -> Option<PathBuf> {
    let has_pkg = |p: &Path| p.join("armstrong").join("__init__.py").exists();
    if let Ok(d) = std::env::var("ARMSTRONG_APP_DIR") {
        let p = PathBuf::from(d);
        if has_pkg(&p) {
            return Some(p);
        }
    }
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            // normal place: <ARMSTRONG>\desktop\ARMSTRONG Desktop.exe
            if let Some(up) = dir.parent() {
                if has_pkg(up) {
                    return Some(up.to_path_buf());
                }
            }
            if has_pkg(dir) {
                return Some(dir.to_path_buf());
            }
        }
    }
    if let Ok(local) = std::env::var("LOCALAPPDATA") {
        let p = PathBuf::from(local).join("Programs").join("ARMSTRONG");
        if has_pkg(&p) {
            return Some(p);
        }
    }
    None
}

fn python_for(app: &Path) -> PathBuf {
    if let Ok(p) = std::env::var("ARMSTRONG_PYTHON") {
        return PathBuf::from(p);
    }
    let win = app.join("venv").join("Scripts").join("python.exe");
    if win.exists() {
        return win;
    }
    let nix = app.join("venv").join("bin").join("python");
    if nix.exists() {
        return nix;
    }
    PathBuf::from(if cfg!(windows) { "python" } else { "python3" })
}

fn data_dir() -> PathBuf {
    if let Ok(h) = std::env::var("ARMSTRONG_HOME") {
        return PathBuf::from(h);
    }
    if cfg!(windows) {
        if let Ok(a) = std::env::var("APPDATA") {
            return PathBuf::from(a).join("ARMSTRONG");
        }
    }
    let base = std::env::var("XDG_DATA_HOME")
        .map(PathBuf::from)
        .unwrap_or_else(|_| PathBuf::from(std::env::var("HOME").unwrap_or_else(|_| ".".into())).join(".local").join("share"));
    base.join("armstrong")
}

// ---------------------------------------------------------------- the engine process
fn start_engine(app: &AppHandle, shared: &Arc<Mutex<Engine>>) -> Result<(), String> {
    let dir = app_dir().ok_or_else(|| {
        "ARMSTRONG isn't installed where the desktop app expects it. Install ARMSTRONG first (the terminal version), then put \
         ARMSTRONG Desktop in its 'desktop' folder, or open the desktop app from ARMSTRONG (type 'desktop')."
            .to_string()
    })?;
    let py = python_for(&dir);
    let mut cmd = Command::new(&py);
    cmd.args(["-u", "-m", "armstrong.engine"])
        .current_dir(&dir)
        .env("PYTHONPATH", &dir)
        .env("PYTHONUTF8", "1")
        .env("PYTHONIOENCODING", "utf-8")
        .env("ARMSTRONG_DESKTOP", VERSION)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW: no console window flashes up
    }
    let mut child = cmd
        .spawn()
        .map_err(|e| format!("Couldn't start ARMSTRONG's engine with {}: {e}", py.display()))?;
    let stdout = child.stdout.take().ok_or("no engine output")?;
    let stderr = child.stderr.take().ok_or("no engine log")?;
    let stdin = child.stdin.take().ok_or("no engine input")?;
    let gen = {
        let mut e = shared.lock().unwrap();
        e.generation += 1;
        e.child = Some(child);
        e.stdin = Some(stdin);
        e.problem.clear();
        e.generation
    };

    // the engine's log (Python errors, if any) goes to a file in ARMSTRONG's private folder
    std::thread::spawn(move || {
        let dir = data_dir();
        let _ = std::fs::create_dir_all(&dir);
        let mut log = std::fs::File::create(dir.join("desktop-engine.log")).ok();
        for line in BufReader::new(stderr).lines().map_while(Result::ok) {
            if let Some(f) = log.as_mut() {
                let _ = writeln!(f, "{line}");
            }
        }
    });

    // everything the engine says: answers to calls, and events for the interface
    let app2 = app.clone();
    let shared2 = shared.clone();
    std::thread::spawn(move || {
        for line in BufReader::new(stdout).lines().map_while(Result::ok) {
            let Ok(msg) = serde_json::from_str::<Value>(&line) else { continue };
            if let Some(id) = msg.get("id").and_then(Value::as_u64) {
                let waiter = shared2.lock().unwrap().pending.remove(&id);
                if let Some(tx) = waiter {
                    let res = match msg.get("error") {
                        Some(err) => Err(err.as_str().unwrap_or("engine error").to_string()),
                        None => Ok(msg.get("result").cloned().unwrap_or(Value::Null)),
                    };
                    let _ = tx.send(res);
                }
            } else if msg.get("event").is_some() {
                let _ = app2.emit("engine", msg);
            }
        }
        // the pipe closed: the engine stopped (quit, crashed, or restarted for an update)
        let mut e = shared2.lock().unwrap();
        if e.generation != gen {
            return; // an intentional restart already replaced it
        }
        for (_, tx) in e.pending.drain() {
            let _ = tx.send(Err("ARMSTRONG's engine stopped".into()));
        }
        let code = e.child.as_mut().and_then(|c| c.wait().ok()).and_then(|s| s.code());
        e.child = None;
        e.stdin = None;
        drop(e);
        let _ = app2.emit("engine-exit", json!({ "code": code }));
    });
    Ok(())
}

fn stop_engine(shared: &Arc<Mutex<Engine>>) {
    let mut e = shared.lock().unwrap();
    e.generation += 1;
    if let Some(mut stdin) = e.stdin.take() {
        let _ = stdin.write_all(b"{\"id\":0,\"method\":\"engine.quit\",\"params\":{}}\n");
        let _ = stdin.flush();
    }
    if let Some(mut child) = e.child.take() {
        let deadline = Instant::now() + Duration::from_secs(3);
        while Instant::now() < deadline {
            if let Ok(Some(_)) = child.try_wait() {
                break;
            }
            std::thread::sleep(Duration::from_millis(50));
        }
        let _ = child.kill();
        let _ = child.wait();
    }
    for (_, tx) in e.pending.drain() {
        let _ = tx.send(Err("ARMSTRONG's engine restarted".into()));
    }
}

// ---------------------------------------------------------------- commands the interface calls
#[tauri::command]
async fn engine_call(state: State<'_, Shared>, method: String, params: Option<Value>, timeout_ms: Option<u64>) -> Result<Value, String> {
    let id = state.next_id.fetch_add(1, Ordering::SeqCst) + 1;
    let (tx, rx) = mpsc::channel();
    {
        let mut e = state.engine.lock().unwrap();
        let line = json!({ "id": id, "method": method, "params": params.unwrap_or_else(|| json!({})) }).to_string();
        let Some(stdin) = e.stdin.as_mut() else {
            let p = e.problem.clone();
            return Err(if p.is_empty() { "ARMSTRONG's engine isn't running".into() } else { p });
        };
        if stdin.write_all(line.as_bytes()).and_then(|_| stdin.write_all(b"\n")).and_then(|_| stdin.flush()).is_err() {
            return Err("ARMSTRONG's engine isn't running".into());
        }
        e.pending.insert(id, tx);
    }
    let wait = Duration::from_millis(timeout_ms.unwrap_or(120_000));
    let engine = state.engine.clone();
    tauri::async_runtime::spawn_blocking(move || match rx.recv_timeout(wait) {
        Ok(r) => r,
        Err(_) => {
            engine.lock().unwrap().pending.remove(&id);
            Err(format!("ARMSTRONG's engine didn't answer in time ({method})"))
        }
    })
    .await
    .map_err(|e| e.to_string())?
}

#[tauri::command]
async fn engine_restart(app: AppHandle, state: State<'_, Shared>) -> Result<(), String> {
    let shared = state.engine.clone();
    tauri::async_runtime::spawn_blocking(move || {
        stop_engine(&shared);
        start_engine(&app, &shared).map_err(|e| {
            shared.lock().unwrap().problem = e.clone();
            e
        })
    })
    .await
    .map_err(|e| e.to_string())?
}

/// Called when the engine stopped by itself: restart it, but give up after 3 crashes in a minute.
#[tauri::command]
async fn engine_recover(app: AppHandle, state: State<'_, Shared>) -> Result<bool, String> {
    let shared = state.engine.clone();
    {
        let mut e = shared.lock().unwrap();
        let now = Instant::now();
        e.restarts.retain(|t| now.duration_since(*t) < Duration::from_secs(60));
        if e.restarts.len() >= 3 {
            return Ok(false);
        }
        e.restarts.push(now);
    }
    tauri::async_runtime::spawn_blocking(move || start_engine(&app, &shared).map(|_| true))
        .await
        .map_err(|e| e.to_string())?
}

#[tauri::command]
fn app_info(state: State<'_, Shared>) -> Value {
    let dir = app_dir();
    json!({
        "version": VERSION,
        "app_dir": dir.as_ref().map(|d| d.display().to_string()),
        "python": dir.as_ref().map(|d| python_for(d).display().to_string()),
        "exe": std::env::current_exe().ok().map(|p| p.display().to_string()),
        "data_dir": data_dir().display().to_string(),
        "platform": std::env::consts::OS,
        "problem": state.engine.lock().unwrap().problem.clone(),
    })
}

#[tauri::command]
fn set_close_to_tray(state: State<'_, Shared>, on: bool) {
    state.close_to_tray.store(on, Ordering::SeqCst);
}

/// Start a fresh copy of the app (after it updated itself) and close this one.
#[tauri::command]
fn relaunch(app: AppHandle, state: State<'_, Shared>, exe: Option<String>) -> Result<(), String> {
    let path = match exe {
        Some(p) => PathBuf::from(p),
        None => std::env::current_exe().map_err(|e| e.to_string())?,
    };
    state.quitting.store(true, Ordering::SeqCst);
    stop_engine(&state.engine);
    Command::new(&path).spawn().map_err(|e| format!("Couldn't start {}: {e}", path.display()))?;
    app.exit(0);
    Ok(())
}

#[tauri::command]
fn quit_app(app: AppHandle, state: State<'_, Shared>) {
    state.quitting.store(true, Ordering::SeqCst);
    stop_engine(&state.engine);
    app.exit(0);
}

fn show_main(app: &AppHandle) {
    if let Some(w) = app.get_webview_window("main") {
        let _ = w.unminimize();
        let _ = w.show();
        let _ = w.set_focus();
    }
}

/// The open-anywhere hotkey starts the app again: bring this one to the front, or tuck it away if it already is.
fn toggle_main(app: &AppHandle) {
    if let Some(w) = app.get_webview_window("main") {
        let visible = w.is_visible().unwrap_or(false);
        let focused = w.is_focused().unwrap_or(false);
        let minimized = w.is_minimized().unwrap_or(false);
        if visible && focused && !minimized {
            let _ = w.hide();
        } else {
            show_main(app);
        }
    }
}

/// Files left over from the last self-update (the old exe, renamed while it was running).
fn clean_old_files() {
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            if let Ok(rd) = std::fs::read_dir(dir) {
                for f in rd.flatten() {
                    if f.file_name().to_string_lossy().ends_with(".old") {
                        let _ = std::fs::remove_file(f.path());
                    }
                }
            }
        }
    }
}

fn main() {
    clean_old_files();
    let shared = Shared {
        engine: Arc::new(Mutex::new(Engine::default())),
        next_id: AtomicU64::new(0),
        close_to_tray: AtomicBool::new(false),
        quitting: AtomicBool::new(false),
    };
    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| toggle_main(app)))
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_notification::init())
        .manage(shared)
        .invoke_handler(tauri::generate_handler![
            engine_call,
            engine_restart,
            engine_recover,
            app_info,
            set_close_to_tray,
            relaunch,
            quit_app
        ])
        .setup(|app| {
            let handle = app.handle().clone();
            let state = app.state::<Shared>();
            if let Err(e) = start_engine(&handle, &state.engine) {
                state.engine.lock().unwrap().problem = e;
            }
            // tray icon: click to show or hide; right-click for the menu
            let show = MenuItem::with_id(app, "show", "Show ARMSTRONG", true, None::<&str>)?;
            let hide = MenuItem::with_id(app, "hide", "Hide", true, None::<&str>)?;
            let restart = MenuItem::with_id(app, "restart", "Restart the engine", true, None::<&str>)?;
            let quit = MenuItem::with_id(app, "quit", "Quit ARMSTRONG", true, None::<&str>)?;
            let menu = Menu::with_items(app, &[&show, &hide, &restart, &quit])?;
            let mut tray = TrayIconBuilder::with_id("armstrong")
                .tooltip("ARMSTRONG")
                .menu(&menu)
                .show_menu_on_left_click(false)
                .on_menu_event(|app, ev| match ev.id().as_ref() {
                    "show" => show_main(app),
                    "hide" => {
                        if let Some(w) = app.get_webview_window("main") {
                            let _ = w.hide();
                        }
                    }
                    "restart" => {
                        let _ = app.emit("tray-restart", json!({}));
                    }
                    "quit" => {
                        let st = app.state::<Shared>();
                        st.quitting.store(true, Ordering::SeqCst);
                        stop_engine(&st.engine);
                        app.exit(0);
                    }
                    _ => {}
                })
                .on_tray_icon_event(|tray, ev| {
                    if let TrayIconEvent::Click { button: MouseButton::Left, button_state: MouseButtonState::Up, .. } = ev {
                        toggle_main(tray.app_handle());
                    }
                });
            if let Some(icon) = app.default_window_icon() {
                tray = tray.icon(icon.clone());
            }
            tray.build(app)?;
            Ok(())
        })
        .on_window_event(|window, event| match event {
            WindowEvent::CloseRequested { api, .. } => {
                let app = window.app_handle();
                let st = app.state::<Shared>();
                if st.close_to_tray.load(Ordering::SeqCst) && !st.quitting.load(Ordering::SeqCst) {
                    api.prevent_close();
                    let _ = window.hide();
                } else {
                    st.quitting.store(true, Ordering::SeqCst);
                    stop_engine(&st.engine);
                    app.exit(0);
                }
            }
            WindowEvent::Focused(f) => {
                let _ = window.app_handle().emit("window-focus", json!({ "focused": f }));
            }
            _ => {}
        })
        .run(tauri::generate_context!())
        .expect("error while running ARMSTRONG Desktop");
}
