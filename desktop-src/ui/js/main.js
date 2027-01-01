"use strict";
/* ARMSTRONG desktop: the main screen (dashboard widgets, chat, input), arrange mode, splash, updates. */

const MAX_ROWS = 16;
const M = {                               // main screen state
  tiles: {}, positions: {}, hidden: new Set(), saved: new Set(), bannerRows: 4, npLive: false, npFull: null, npShown: null,
  vol: null, weather: "", stats: null, ai: null, history: [], hpos: -1, picked: null, drag: null, warned: new Set(),
  updateWaiting: null, widgets: {}, homeButtons: [], logCount: 0, started: false,
};

// ====================================================================== start-up
async function boot() {
  measure();
  await listenAll();
  let info = {};
  try { info = await invoke("app_info"); } catch (e) { return showCover("ARMSTRONG Desktop must be opened as an app, not in a browser."); }
  A.desktopVersion = info.version || "";
  A.info = info;
  let st;
  try {
    st = await call("app.start", { cols: A.cols, rows: A.rows, desktop_version: A.desktopVersion }, 60000);
  } catch (e) {
    return showCover((info.problem || String(e)) + "\n\nARMSTRONG Desktop runs on top of ARMSTRONG (the terminal version). If it isn't installed yet, install it first, "
      + "then open the desktop app from it by typing 'desktop'.", true);
  }
  A.version = st.version; A.settings = st.settings; A.botName = st.bot_name; A.musicOn = st.music_on;
  applyTheme(st.theme);
  applyDesktopPrefs();
  M.hidden = new Set(st.hidden || []);
  M.homeButtons = st.home_buttons || [];
  buildDash();
  for (const [text, kind] of st.messages) say(text, kind);
  await refreshLook(true);
  setInterval(clockTick, 1000); clockTick();
  placeWindow();
  $("#prompt").focus();
  if (st.splash && st.splash.enabled && !st.safe) showSplash(st.splash);
  call("settings.static").then((s) => { A.static = s; }).catch(() => {});
  M.started = true;
}

function showCover(text, retry) {
  const c = el("div", { class: "cover" }, el("div", {}, el("div", { class: "title", text: "ARMSTRONG DESKTOP" }), el("div", { text: "\n" + text + "\n\n" }),
    retry ? btn("TRY AGAIN", async () => { try { await invoke("engine_restart"); } catch (e) { /* shown again below */ } location.reload(); }) : "",
    btn("QUIT", () => invoke("quit_app"))));
  document.body.append(c);
}

function applyDesktopPrefs() {
  const d = A.settings.desktop || {};
  document.documentElement.style.setProperty("--fs", (d.font_size || 15) + "px");
  invoke("set_close_to_tray", { on: !!d.close_to_tray }).catch(() => {});
  try { TAURI.window.getCurrentWindow().setAlwaysOnTop(!!d.on_top); } catch (e) { /* older API */ }
  setTimeout(() => { measure(); onResize(); }, 30);
}

/* the window: a corner and size from Settings > Start & window, or where you left it */
async function placeWindow() {
  try {
    const W = TAURI.window.getCurrentWindow();
    const dpi = TAURI.dpi || TAURI.window;
    const win = A.settings.window || {};
    const mon = await (TAURI.window.currentMonitor ? TAURI.window.currentMonitor() : W.currentMonitor());
    if (!mon) return;
    const sf = mon.scaleFactor || 1;
    const area = mon.workArea || { position: mon.position, size: mon.size };
    const l = area.position.x, t = area.position.y, r = l + area.size.width, b = t + area.size.height;
    if (win.pos && win.pos !== "normal") {
      const sizes = { small: [0.34, 0.32], medium: [0.40, 0.38], large: [0.50, 0.48] };
      const [fw, fh] = sizes[win.size] || sizes.medium;
      const ww = r - l, wh = b - t;
      let h = Math.max(Math.floor(wh * fh), Math.floor(360 * sf));
      let w = Math.max(Math.floor(ww * fw), Math.floor(680 * sf), Math.floor(h * 1.9));
      w = Math.min(w, Math.floor(h * 2.3));
      const m = Math.floor(10 * sf);
      w = Math.min(w, ww - 2 * m); h = Math.min(h, wh - 2 * m);
      const x = win.pos.endsWith("left") ? l + m : r - w - m;
      const y = win.pos.startsWith("top") ? t + m : b - h - m;
      await W.setSize(new dpi.PhysicalSize(w, h));
      await W.setPosition(new dpi.PhysicalPosition(x, y));
    } else {
      const bnd = (A.settings.desktop || {}).bounds;
      if (bnd && bnd.w > 300 && bnd.h > 200 && bnd.x < r - 100 && bnd.y < b - 100 && bnd.x + bnd.w > l + 100 && bnd.y > t - 50) {
        await W.setSize(new dpi.PhysicalSize(bnd.w, bnd.h));
        await W.setPosition(new dpi.PhysicalPosition(bnd.x, bnd.y));
      }
      let timer = null;
      const remember = () => {
        clearTimeout(timer);
        timer = setTimeout(async () => {
          try {
            if (await W.isMaximized()) return;
            const p = await W.outerPosition(), s = await W.outerSize();
            call("settings.set", { path: "desktop.bounds", value: { x: p.x, y: p.y, w: s.width, h: s.height } });
          } catch (e) { /* ignore */ }
        }, 800);
      };
      W.onMoved(remember); W.onResized(remember);
    }
  } catch (e) { logError("window placement", e); }
}

// ====================================================================== the dashboard (movable widgets at the top)
function tile(tid, ...kids) {
  const t = el("div", { class: "tile", id: "tile-" + tid, "data-tid": tid }, ...kids);
  t.addEventListener("mousedown", (e) => arrangeMouseDown(e, t));
  M.tiles[tid] = t;
  $("#dash").append(t);
  return t;
}

function buildDash() {
  const d = $("#dash"); d.innerHTML = ""; M.tiles = {};
  tile("controls",
    btn("PLAYLISTS ^G", () => runPlaylists(), { id: "pl-btn", cls: "music-only" }),
    btn("SETTINGS ▼", () => openSettingsMenu(), { id: "set-btn" }),
    btn("PATCH NOTES", () => openPatchNotes(), { id: "pn-btn" }),
    btn("UPDATE", () => installUpdate(), { id: "up-btn", cls: "alert hidden" }),
    el("span", { id: "stats", class: "dim" }));
  tile("transport", btn("<<", () => call("music.transport", { action: "previous" })), btn(">||", () => call("music.transport", { action: "toggle" })),
    btn(">>", () => call("music.transport", { action: "next" })), btn("SHUF", () => call("music.transport", { action: "shuffle" })));
  tile("nowplaying", el("span", { id: "np", class: "accent" }));
  tile("volume", el("span", { id: "vol" }));
  tile("visualizer", el("pre", { id: "viz" }));
  tile("greeting", el("pre", { id: "banner" }));
  tile("clock", el("span", { id: "clock" }));
  tile("home", el("span", { id: "homerow" }));
  buildHomeRow();
  syncCustomTiles(true);
}

function buildHomeRow() {
  const row = $("#homerow"); row.innerHTML = "";
  if (!M.homeButtons.length) return;
  row.append(btn("HOME", () => openHome()));
  for (const b of M.homeButtons) row.append(btn(b.label, () => call("home.control", { target: "id:" + b.id, state: "toggle" }).then((m) => m && notify(m)).catch((e) => notify(String(e), { severity: "warning" }))));
  row.append(btn("ALL OFF", () => call("home.control", { target: "all", state: "off" }).then((m) => m && notify(m))));
}

async function syncCustomTiles(first) {
  let ws = [];
  try { ws = await call("widgets.list"); } catch (e) { return; }
  const want = new Set(ws.map((w) => w.id));
  for (const tid of Object.keys(M.tiles)) if (tid.startsWith("w") && !want.has(tid)) { M.tiles[tid].remove(); delete M.tiles[tid]; }
  for (const w of ws) if (!M.tiles[w.id]) { tile(w.id, el("pre", { class: "ctext", html: M.widgets[w.id] || "" })); }
  M.customList = ws;
  if (!first) { refreshTiles(); await fetchLayout(); }
}

on("widget", (d) => {
  M.widgets[d.id] = d.html;
  const t = M.tiles[d.id];
  if (t) { t.firstChild.innerHTML = d.html; requestAnimationFrame(relayout); }
  else syncCustomTiles(false);
});

function refreshTiles() {
  const h = M.hidden, music = A.musicOn;
  $$(".music-only").forEach((b) => b.classList.toggle("hidden", !music));
  const vizOn = !!(A.settings.visualizer || {}).enabled;
  const show = {
    controls: true, transport: music && !h.has("transport"), nowplaying: music && M.npLive && !h.has("nowplaying"),
    volume: music && M.npLive && !h.has("volume"), visualizer: vizOn && !h.has("visualizer"), greeting: !h.has("greeting"),
    clock: !h.has("clock"), home: M.homeButtons.length > 0 && !h.has("home"),
  };
  for (const [tid, onn] of Object.entries(show)) {
    const t = M.tiles[tid]; if (!t) continue;
    const vis = onn || (A.arranging && tid !== "home" && (!["nowplaying", "volume"].includes(tid) || music));
    t.classList.toggle("hidden", !vis);
  }
  for (const [tid, t] of Object.entries(M.tiles)) if (tid.startsWith("w")) t.classList.toggle("hidden", h.has(tid));
  controlLabels();
  requestAnimationFrame(relayout);
}

function controlLabels() {
  if (!$("#pl-btn")) return;
  const small = A.compact;
  setLabel($("#pl-btn"), small ? "PLAYLISTS" : "PLAYLISTS ^G");
  setLabel($("#set-btn"), small ? "SETTINGS▼" : "SETTINGS ▼");
  setLabel($("#pn-btn"), small ? "NOTES" : "PATCH NOTES");
  showStats();
}

async function refreshBanner() {
  const music = A.musicOn && !M.hidden.has("transport");
  const room = A.compact ? Math.max(24, A.cols - 4 - (music ? Math.min(34, Math.floor(A.cols / 2)) : 2)) : Math.max(30, A.cols - 28);
  try {
    const b = await call("look.banner", { room, compact: A.compact });
    $("#banner").innerHTML = b.html;
    M.bannerRows = b.rows;
  } catch (e) { /* keep the old one */ }
}

async function fetchLayout() {
  try {
    const l = await call("layout.get", { compact: A.compact, banner_rows: M.bannerRows });
    M.positions = l.positions; M.hidden = new Set(l.hidden); M.saved = new Set(l.saved);
  } catch (e) { return; }
  refreshTiles();
}

function tileSize(t) { return [cells(t.offsetWidth), Math.max(1, Math.round(t.offsetHeight / A.lh))]; }

function place(t) {
  const tid = t.dataset.tid, pos = M.positions[tid] || { anchor: "left", x: 2, y: 6 };
  const W = cells($("#dash").clientWidth) || A.cols;
  const [w] = tileSize(t);
  const a = pos.anchor || "left", x = parseInt(pos.x || 0, 10);
  let ox = a === "left" ? x : a === "right" ? W - w - x : Math.floor(W / 2) - Math.floor(w / 2) + x;
  ox = Math.max(0, Math.min(Math.max(0, W - w), ox));
  const oy = Math.max(0, parseInt(pos.y || 0, 10));
  t.ox = ox; t.oy = oy;
  t.style.left = ox * A.cw + "px"; t.style.top = oy * A.lh + "px";
}

/* same rules as the terminal app: widgets get at most ~45% of the window, new ones find a free spot, too-tall ones hide */
function relayout() {
  const dash = $("#dash");
  const cap = A.arranging ? MAX_ROWS : Math.min(MAX_ROWS, Math.max(5, Math.floor(A.rows * 0.45)));
  const tiles = Object.values(M.tiles).filter((t) => !t.classList.contains("hidden"));
  for (const t of tiles) if (!A.arranging || !M.drag || M.drag.t !== t) place(t);
  fitHome();
  for (const t of tiles) {
    const tid = t.dataset.tid;
    // only once the banner and the other widgets have drawn, so the free space is real
    if (M.layoutReady && tid.startsWith("w") && !M.saved.has(tid) && t.offsetWidth && t.textContent.trim()) findSpot(t, tiles);
  }
  if (!A.arranging) unclash(tiles, cap);
  let bottom = 1;
  for (const t of tiles) {
    const [, h] = tileSize(t);
    if (t.dataset.tid.startsWith("w")) {
      const fits = A.arranging || (t.oy + h <= cap && !t.clash);
      t.style.visibility = fits ? "visible" : "hidden";
      if (!fits) {
        if (M.layoutReady && !M.warned.has(t.dataset.tid)) {     // once the layout has settled, once each time it stops fitting
          M.warned.add(t.dataset.tid);
          const w = (M.customList || []).find((x) => x.id === t.dataset.tid) || {};
          notify(`Your '${w.title || w.label || w.kind || "widget"}' widget doesn't fit in this window, so it's hidden for now. Make the window bigger, hide the greeting banner, or move things with 'arrange'.`, { timeout: 12 });
        }
        continue;
      }
      M.warned.delete(t.dataset.tid);
    }
    bottom = Math.max(bottom, t.oy + h);
  }
  dash.style.height = (A.arranging ? MAX_ROWS : Math.min(cap, bottom)) * A.lh + "px";
  fitNp();
}

/* a widget that lands on something (the home buttons grew, the window got smaller) moves to the nearest free spot for
   now; its saved place is kept, so it goes back there when there's room. With nowhere free, it hides for now. */
function unclash(tiles, cap) {
  const W = cells($("#dash").clientWidth) || A.cols;
  const box = (o) => { const [w, h] = tileSize(o); return [o.ox, o.oy, w, h]; };
  const hit = (a, b) => !(a[0] + a[2] + 1 <= b[0] || b[0] + b[2] + 1 <= a[0] || a[1] + a[3] <= b[1] || b[1] + b[3] <= a[1]);
  const taken = tiles.filter((o) => !o.dataset.tid.startsWith("w") && o.offsetWidth && o.textContent.trim()).map(box);
  for (const t of tiles) {
    if (!t.dataset.tid.startsWith("w")) continue;
    t.clash = false;
    if (!t.offsetWidth || !t.textContent.trim()) continue;
    const me = box(t), [, , w, h] = me;
    if (taken.some((r) => hit(me, r))) {
      let best = null, bestD = Infinity;
      for (let y = 0; y + h <= cap; y++) {
        for (let x = 0; x + w <= W; x++) {
          const c = [x, y, w, h];
          if (taken.some((r) => hit(c, r))) continue;
          const d = Math.abs(x - me[0]) * A.cw + Math.abs(y - me[1]) * A.lh;
          if (d < bestD) { bestD = d; best = c; }
        }
      }
      if (!best) { t.clash = true; continue; }
      [t.ox, t.oy] = best; me[0] = best[0]; me[1] = best[1];
      t.style.left = t.ox * A.cw + "px"; t.style.top = t.oy * A.lh + "px";
    }
    taken.push(me);
  }
}

function findSpot(t, tiles) {
  const W = cells($("#dash").clientWidth) || A.cols;
  const [w, h] = tileSize(t);
  const rects = tiles.filter((o) => o !== t && o.offsetWidth && (!o.dataset.tid.startsWith("w") || M.saved.has(o.dataset.tid)))
    .map((o) => { const [ow, oh] = tileSize(o); return [o.ox, o.oy, ow, oh]; });
  const rightEdge = W - Math.min(46, Math.floor(W / 2));
  let spot = null;
  for (let y = 0; y <= Math.max(0, MAX_ROWS - h) && !spot; y++) {
    for (let x = 2; x < Math.max(3, rightEdge - w); x += 2) {
      if (rects.every(([rx, ry, rw, rh]) => x + w + 1 <= rx || rx + rw + 1 <= x || y + h <= ry || ry + rh <= y)) { spot = { anchor: "left", x, y }; break; }
    }
  }
  if (!spot) spot = { anchor: "left", x: 2, y: Math.max(0, ...rects.map(([, ry, , rh]) => ry + rh)) };
  M.positions[t.dataset.tid] = spot; M.saved.add(t.dataset.tid);
  call("layout.save", { tid: t.dataset.tid, pos: spot });
  place(t);
}

/* the home buttons fit the free space on their row (small windows): [HOME] always shows (it opens the full home panel),
   then ALL OFF, then as many devices as fit */
function fitHome() {
  const t = M.tiles.home;
  if (!t) return;
  const kids = [...$("#homerow").children];
  kids.forEach((k) => { k.style.display = ""; });
  if (t.classList.contains("hidden") || A.arranging || kids.length < 2) return;
  place(t);
  let edge = cells($("#dash").clientWidth) || A.cols;
  for (const o of Object.values(M.tiles)) {
    if (o === t || o.classList.contains("hidden") || o.dataset.tid.startsWith("w") || !o.offsetWidth || !o.textContent.trim()) continue;
    const [, oh] = tileSize(o);
    if (o.ox > t.ox && o.oy <= t.oy && t.oy < o.oy + oh) edge = Math.min(edge, o.ox);
  }
  const room = edge - 1 - t.ox;
  const devices = kids.slice(1, -1), allOff = kids[kids.length - 1];
  while (tileSize(t)[0] > room && devices.length) devices.pop().style.display = "none";
  if (tileSize(t)[0] > room) allOff.style.display = "none";
  place(t);
}

/* the now-playing line shortens to the free space on its row; the time left always shows */
function fitNp() {
  if (!M.npFull) return;
  const [song, left] = M.npFull;
  const t = M.tiles.nowplaying; if (!t) return;
  const W = cells($("#dash").clientWidth) || A.cols;
  let edge = 0;
  for (const o of Object.values(M.tiles)) {
    if (o === t || o.classList.contains("hidden")) continue;
    const pos = M.positions[o.dataset.tid] || {};
    if ((pos.anchor || "left") !== "left") continue;
    const [ow, oh] = tileSize(o);
    if (o.oy <= t.oy && t.oy < o.oy + oh) edge = Math.max(edge, o.ox + ow);
  }
  const room = Math.max(14, Math.min(70, W - 1 - edge - 3)) - cellLen(left);
  const shown = cellCut(song, room) + left;
  if (shown !== M.npShown) { M.npShown = shown; $("#np").textContent = shown; place(t); }
}

// ---------------------------------------------------------------- live bits
function clockTick() {
  if (!$("#clock")) return;                       // the dashboard isn't built yet
  $("#clock").textContent = fmtClock(new Date()) + (M.weather ? `  |  ${M.weather}` : "");
}
on("weather", (w) => { M.weather = w || ""; clockTick(); requestAnimationFrame(relayout); });
on("stats", (s) => { M.stats = s; showStats(); });
function showStats() {
  const s = M.stats; if (!s || !$("#stats")) return;
  const sep = A.compact ? " " : "  |  ";
  $("#stats").textContent = "RAM " + (s.ram !== null && s.ram !== undefined ? s.ram + "%" : "--") + (s.gpu !== null && s.gpu !== undefined ? `${sep}GPU ${s.gpu}%` : "");
  if (M.tiles.controls) place(M.tiles.controls);
}
on("np", (np) => {
  const live = !!np;
  if (live !== M.npLive) { M.npLive = live; refreshTiles(); }
  if (!np) { M.npFull = M.npShown = null; return; }
  const r = np.remaining || 0;
  M.npFull = [`♪ ${np.title} - ${np.artist}`, `  [-${String(Math.floor(r / 60)).padStart(2, "0")}:${String(r % 60).padStart(2, "0")}]`];
  if (np.volume !== null && np.volume !== undefined) drawVolume(np.volume);
  requestAnimationFrame(relayout);
});
function drawVolume(v) {
  M.vol = v;
  if (!$("#vol")) return;
  const f = Math.max(0, Math.min(10, Math.round(v / 10)));
  const vol = $("#vol"); vol.innerHTML = "";
  const s = (txt, cls) => el("span", { class: cls || "", text: txt });
  const minus = s("[-]", "lnk accent"), plus = s("[+]", "lnk accent");
  minus.onclick = () => !A.arranging && call("music.volume", { delta: -10 });
  plus.onclick = () => !A.arranging && call("music.volume", { delta: 10 });
  const bar = el("span", {});
  for (let i = 0; i < 10; i++) {
    const c = s(i < f ? "█" : "░", i < f ? "" : "dim"); c.classList.add("lnk");
    c.onclick = () => !A.arranging && call("music.volume", { value: i * 11 });
    bar.append(c);
  }
  vol.append(s("VOL ", "accent"), minus, s(" [", "accent"), bar, s("] ", "accent"), plus, s(` ${pad(v, 3)}%`, "accent"));
}
on("viz", (d) => {
  const v = $("#viz"); if (!v) return;
  v.innerHTML = d.rows.map((row, i) => `<span style="color:${d.colors[i]}">${esc(row)}</span>`).join("\n");
  const sv = document.getElementById("vz-preview"); if (sv) sv.innerHTML = v.innerHTML;
});
on("banner_changed", () => refreshBanner().then(fetchLayout));

// ====================================================================== the chat
function align(who) { return (A.settings[who === "ai" ? "align_ai" : "align_user"] || "left") === "right"; }
function append(node) {
  const log = $("#log");
  log.append(node);
  M.logCount++;
  while (log.children.length > 150) log.firstChild.remove();       // keep memory flat in long sessions
  log.scrollTop = log.scrollHeight;
}
function say(text, kind = "system", key = null) {
  if (key) {
    const old = $(`#log [data-key="${key}"]`);
    if (old) { const b = old.querySelector(".bubble"); b.textContent = text; b.className = "bubble kind-" + kind; $("#log").scrollTop = $("#log").scrollHeight; return old; }
  }
  const right = kind === "user" && align("user");
  const row = el("div", { class: "msg" + (right ? " right" : ""), "data-key": key },
    el("div", { class: "bubble kind-" + kind, text: (kind === "user" ? "> " : "") + text }));
  append(row);
  return row;
}
on("say", (d) => say(d.text, d.kind, d.key));

async function showReply(r) {
  const right = align("ai");
  if (r.help) {
    let html = "";
    try { html = await call("help.html", { cols: Math.max(40, cells($("#log").clientWidth) - 4) }); } catch (e) { html = esc(String(e)); }
    append(el("div", { class: "msg help" }, el("div", { class: "bubble helpbox" }, el("div", { class: "reply-title", text: "COMMANDS" }), el("pre", { html }))));
    return;
  }
  const bub = el("div", { class: "bubble" });
  if (r.title) bub.append(el("div", { class: "reply-title", text: r.title }));
  const items = r.items || [];
  if (items.length) {
    const w = String(items.length).length;
    const width = Math.max(30, Math.floor(cells($("#log").clientWidth) * 0.9) - 2);       // the bubble is at most 90% wide
    const cols = !r.grid || items.length < 5 ? 1 : Math.max(1, Math.min(4, Math.floor(width / 20)));
    const g = el("div", { class: "reply-items" });
    g.style.gridTemplateColumns = cols > 1 ? `repeat(${cols}, ${Math.floor(width / cols)}ch)` : "auto";
    items.forEach((it, i) => {
      const cell = el("div", { class: "it", title: it }, el("span", { class: "n", text: ` ${pad(i + 1, w)}. ` }), el("span", { text: it }));
      cell.style.cursor = "pointer";
      cell.addEventListener("click", () => { $("#prompt").value = String(i + 1); submit(); });
      g.append(cell);
    });
    bub.append(g);
  }
  if (r.text) bub.append(el("div", { class: "reply-text", text: r.text }));
  append(el("div", { class: "msg" + (right ? " right" : "") }, bub));
}
on("reply", showReply);

/* the AI's replies: no name label, a < marker pointing at them, in a slightly darker colour than yours */
on("ai.start", (d) => {
  A.busy = true;
  const right = align("ai");
  const text = el("div", { class: "aitext", text: "..." });
  const mark = el("span", { class: "aimark", text: right ? " <" : "< " });
  const row = el("div", { class: "msg" + (right ? " right" : "") }, ...(right ? [text, mark] : [mark, text]));
  M.ai = { id: d.id, el: text, text: "", status: "..." };
  append(row);
});
function aiPaint() { if (M.ai) { M.ai.el.textContent = M.ai.text || M.ai.status; const log = $("#log"); log.scrollTop = log.scrollHeight; } }
on("ai.delta", (d) => { if (M.ai && M.ai.id === d.id) { M.ai.text += d.text; aiPaint(); } });
on("ai.status", (d) => { if (M.ai && M.ai.id === d.id) { M.ai.status = d.text; if (!M.ai.text) aiPaint(); } });
on("ai.replace", (d) => { if (M.ai && M.ai.id === d.id) { M.ai.text = d.text; aiPaint(); } });
on("ai.done", (d) => {
  A.busy = false;
  if (!M.ai || M.ai.id !== d.id) return;
  const text = d.text || M.ai.text;
  if (!text.trim()) M.ai.el.textContent = "(no reply)";
  else if (text.includes("```")) { M.ai.el.classList.add("md"); M.ai.el.innerHTML = renderMarkdown(text); }
  else M.ai.el.textContent = text;
  M.ai = null;
});

async function submit() {
  const p = $("#prompt");
  const text = p.value.trim();
  p.value = "";
  if (!text) return;
  M.history.push(text); if (M.history.length > 100) M.history.shift(); M.hpos = -1;
  say(text, "user");
  try { await call("chat.send", { text }); } catch (e) { say(String(e), "alert"); }
}
function runPlaylists() { say("playlist", "user"); call("chat.send", { text: "playlist" }); }

// clicks: links in replies, code blocks (copy), [n] picks
document.addEventListener("click", (e) => {
  const c = e.target.closest("[data-click]");
  if (c) {
    const m = c.dataset.click.match(/^open_url\('(.*)'\)$/);
    if (m) { e.preventDefault(); openWeb({ url: m[1].replace(/%27/g, "'") }); }
    return;
  }
  const code = e.target.closest(".md pre.code");
  if (code) copyText(code.textContent).then(() => notify("Copied to the clipboard."));
});

// ====================================================================== actions the engine asks for
on("action", (d) => {
  switch (d.name) {
    case "open_url": return openWeb({ url: d.arg });
    case "web_search": return openWeb({ query: d.arg });
    case "mailbox": return openMailbox();
    case "home": return openHome();
    case "settings": return openSettings(d.arg);
    case "patch_notes": return openPatchNotes();
    case "quit": return invoke("quit_app");
    case "arrange": return toggleArrange();
    case "clear": $("#log").innerHTML = ""; return;
    case "restart": return restartEngine();
  }
});
on("settings_changed", () => refreshLook(false));
on("timer", (d) => { beep(); notify(`${d.label}: time's up!`, { title: "TIMER", timeout: 30 }); systemNotify("ARMSTRONG timer", `${d.label}: time's up!`); });
on("update_available", (m) => {
  if (M.updateWaiting === m.version) return;
  M.updateWaiting = m.version;
  say(`ARMSTRONG ${m.version} is out.${m.notes ? " " + m.notes : ""} Press UPDATE at the top (or type 'update') to install it; it restarts by itself.`, "alert");
  notify(`ARMSTRONG ${m.version} is available. Press UPDATE to install it.`, { title: "Update available", severity: "warning", timeout: 12 });
  $("#up-btn").classList.remove("hidden"); requestAnimationFrame(relayout);
});
function installUpdate() { call("updates.run_install").catch((e) => say(String(e), "alert")); }
async function restartEngine() {
  try { await invoke("engine_restart"); } catch (e) { say("Couldn't restart ARMSTRONG's engine: " + e, "alert"); return; }
  location.reload();
}
on("tray-restart", restartEngine);
on("engine-exit", async () => {
  say("ARMSTRONG's engine stopped. Starting it again...", "alert");
  let ok = false;
  try { ok = await invoke("engine_recover"); } catch (e) { ok = false; }
  if (ok) setTimeout(() => location.reload(), 600);
  else say(`It keeps stopping. What went wrong is in ${(A.info || {}).data_dir || "ARMSTRONG's folder"}/desktop-engine.log. Try the tray icon > Restart the engine, or reinstall ARMSTRONG.`, "alert");
});
on("window-focus", (d) => call("app.focus", { focused: !!d.focused }).catch(() => {}));

/* after Settings (or a theme / widget command): colours, widgets, banner, layout */
async function refreshLook(first) {
  try {
    const [theme, settings, homeState] = await Promise.all([call("look.theme"), call("settings.get"), call("home.state")]);
    applyTheme(theme); A.settings = settings; M.homeButtons = homeState.buttons || [];
    A.musicOn = (settings.music_provider || "none") !== "none";
  } catch (e) { /* engine busy: keep going with what we have */ }
  if (!first) { applyDesktopPrefs(); buildHomeRow(); await syncCustomTiles(false); call("app.weather").catch(() => {}); }
  measure();
  await call("app.size", { cols: A.cols, rows: A.rows }).catch(() => {});
  await refreshBanner();
  await fetchLayout();
  setTimeout(() => { M.layoutReady = true; relayout(); }, first ? 400 : 50);
}

let resizeTimer = null;
function onResize() {
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(async () => {
    const was = A.compact;
    measure();
    if (!M.started) return;
    call("app.size", { cols: A.cols, rows: A.rows }).catch(() => {});
    controlLabels();
    await refreshBanner();
    if (was !== A.compact || true) await fetchLayout();
    relayout();
  }, 120);
}
window.addEventListener("resize", onResize);

// ====================================================================== arrange mode
function toggleArrange() {
  A.arranging = !A.arranging;
  document.body.classList.toggle("arranging", A.arranging);
  for (const t of Object.values(M.tiles)) { t.classList.toggle("arrange", A.arranging); t.classList.remove("picked"); }
  M.picked = null;
  const bar = $("#arrange-bar");
  bar.textContent = "ARRANGE MODE  drag any widget with the mouse, or click one and use the arrow keys.  ENTER or ESC = done.  R = reset to the default layout.";
  bar.style.display = A.arranging ? "block" : "none";
  refreshTiles();
  if (!A.arranging) { $("#prompt").focus(); notify("Layout saved."); } else $("#prompt").blur();
}
function saveTile(t) {
  const W = cells($("#dash").clientWidth) || A.cols;
  const [w] = tileSize(t);
  const cx = t.ox + w / 2;
  let pos;
  if (cx < W / 3) pos = { anchor: "left", x: t.ox, y: t.oy };
  else if (cx > 2 * W / 3) pos = { anchor: "right", x: Math.max(0, W - w - t.ox), y: t.oy };
  else pos = { anchor: "center", x: t.ox + Math.floor(w / 2) - Math.floor(W / 2), y: t.oy };
  M.positions[t.dataset.tid] = pos; M.saved.add(t.dataset.tid);
  call("layout.save", { tid: t.dataset.tid, pos });
}
function moveTile(t, x, y) {
  const W = cells($("#dash").clientWidth) || A.cols;
  const [w, h] = tileSize(t);
  t.ox = Math.max(0, Math.min(W - w, Math.round(x)));
  t.oy = Math.max(0, Math.min(MAX_ROWS - h, Math.round(y)));
  t.style.left = t.ox * A.cw + "px"; t.style.top = t.oy * A.lh + "px";
}
function arrangeMouseDown(e, t) {
  if (!A.arranging) return;
  e.preventDefault(); e.stopPropagation();
  if (M.picked) M.picked.classList.remove("picked");
  M.picked = t; t.classList.add("picked");
  M.drag = { t, sx: e.clientX, sy: e.clientY, ox: t.ox, oy: t.oy };
}
window.addEventListener("mousemove", (e) => {
  if (!M.drag) return;
  moveTile(M.drag.t, M.drag.ox + (e.clientX - M.drag.sx) / A.cw, M.drag.oy + (e.clientY - M.drag.sy) / A.lh);
});
window.addEventListener("mouseup", () => { if (M.drag) { saveTile(M.drag.t); M.drag = null; } });

// ====================================================================== keys
document.addEventListener("keydown", (e) => {
  if (A.overlay) {                                   // a pop-up or full screen is open: it gets the keys
    if (A.overlay.key) A.overlay.key(e);
    if ((e.ctrlKey || e.metaKey) && (e.key === "q" || e.key === "Q")) { e.preventDefault(); invoke("quit_app"); }
    return;
  }
  if (A.arranging) {
    e.preventDefault();
    if (e.key === "Enter" || e.key === "Escape") toggleArrange();
    else if (e.key === "r" || e.key === "R") call("layout.reset").then(() => { M.saved.clear(); fetchLayout(); });
    else if (M.picked && e.key.startsWith("Arrow")) {
      const [dx, dy] = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
      moveTile(M.picked, M.picked.ox + dx, M.picked.oy + dy); saveTile(M.picked);
    }
    return;
  }
  const ctrl = e.ctrlKey || e.metaKey;
  if (ctrl && (e.key === "s" || e.key === "S")) { e.preventDefault(); return openSettings(null); }
  if (ctrl && (e.key === "g" || e.key === "G")) { e.preventDefault(); return runPlaylists(); }
  if (ctrl && (e.key === "q" || e.key === "Q")) { e.preventDefault(); return invoke("quit_app"); }
  if (ctrl && (e.key === "=" || e.key === "+" || e.key === "-" || e.key === "0")) { e.preventDefault(); return zoom(e.key); }
  if (e.key === "F1") { e.preventDefault(); return call("chat.send", { text: "help" }); }
  if (e.key === "Escape") { if (A.busy) call("chat.stop"); return; }
  if (e.key === "PageUp" || e.key === "PageDown") {
    e.preventDefault(); const log = $("#log"); log.scrollTop += (e.key === "PageUp" ? -1 : 1) * Math.max(3 * A.lh, log.clientHeight - 2 * A.lh); return;
  }
  const p = $("#prompt");
  if (document.activeElement === p) {
    if (e.key === "Enter") { e.preventDefault(); return submit(); }
    if (e.key === "ArrowUp" && M.history.length) { e.preventDefault(); M.hpos = M.hpos < 0 ? M.history.length - 1 : Math.max(0, M.hpos - 1); p.value = M.history[M.hpos]; return; }
    if (e.key === "ArrowDown" && M.hpos >= 0) { e.preventDefault(); M.hpos++; if (M.hpos >= M.history.length) { M.hpos = -1; p.value = ""; } else p.value = M.history[M.hpos]; return; }
  } else if (!ctrl && !e.altKey && e.key.length === 1 && !["INPUT", "TEXTAREA"].includes((document.activeElement || {}).tagName)) {
    p.focus();                                                        // start typing anywhere: it goes in the box
  }
});
function zoom(key) {
  const d = A.settings.desktop || {};
  let fs = d.font_size || 15;
  fs = key === "0" ? 15 : Math.max(10, Math.min(28, fs + (key === "-" ? -1 : 1)));
  A.settings.desktop = Object.assign({}, d, { font_size: fs });
  document.documentElement.style.setProperty("--fs", fs + "px");
  call("settings.set", { path: "desktop.font_size", value: fs });
  setTimeout(onResize, 20);
}

// ====================================================================== splash, patch notes, settings drop-down
function showSplash(sp) {
  const s = $("#splash"); s.innerHTML = ""; s.classList.add("on");
  const artEl = el("pre", { style: { color: sp.color } }), load = el("div", { class: "load" });
  s.append(artEl, load);
  const lines = sp.lines || [];
  let n = 0, step = 0;
  const close = () => { clearInterval(timer); s.classList.remove("on"); $("#prompt").focus(); };
  const timer = setInterval(() => {
    if (n < lines.length) { n = Math.min(lines.length, n + Math.max(1, Math.floor(lines.length / 25))); artEl.textContent = lines.slice(0, n).join("\n"); return; }
    if (!sp.show_loader || step > 14) { clearInterval(timer); setTimeout(close, 250); return; }
    step++;
    const pct = Math.round(step / 14 * 100), filled = Math.max(0, Math.min(16, Math.round(step / 14 * 16)));
    load.innerHTML = `<span class="accent">[ ${"|/-\\"[step % 4]} ] INITIALIZING</span>\n<span class="dim">[</span>${"█".repeat(filled)}<span class="dim">${"░".repeat(16 - filled)}] </span><span class="accent">${pad(Math.min(pct, 100), 3)}%</span>`;
  }, 16);
  const skip = () => { close(); window.removeEventListener("keydown", skip, true); };
  window.addEventListener("keydown", skip, true);
  s.onclick = skip;
}

let modalOv = null;
function closeOverlay() {
  const m = $("#modal"); m.classList.remove("on", "top-right"); m.innerHTML = "";
  if (modalOv) { popOverlay(modalOv); modalOv = null; }
  if (!A.overlay) $("#prompt").focus();
}
function openModal(node, opts = {}) {
  if (modalOv) { popOverlay(modalOv); modalOv = null; }
  const m = $("#modal"); m.innerHTML = ""; m.append(node); m.classList.add("on");
  m.classList.toggle("top-right", !!opts.topRight);
  m.onclick = (e) => { if (e.target === m) (opts.onClose || closeOverlay)(); };
  modalOv = { key: opts.key || ((e) => { if (e.key === "Escape") { e.preventDefault(); (opts.onClose || closeOverlay)(); } else return false; }) };
  pushOverlay(modalOv);
}
function openSettingsMenu() {
  const items = [["custom", "Customisation"], ["maker", "Make a widget"], ["startup", "Start & window"], ["music", "Music"], ["home", "Home devices"],
    ["web", "Web & search"], ["model", "AI model"], ["memory", "Memory"], ["mail", "Mail & games"], ["updates", "Updates"], ["help", "Help & commands"]];
  const box = el("div", { id: "menu", class: "panel" }, ...items.map(([k, l]) => btn(l.toUpperCase(), () => { closeOverlay(); openSettings(k); })));
  openModal(box, { topRight: true });
  box.querySelector(".btn").focus();
}
async function openPatchNotes() {
  const scroll = el("div", { id: "pn-scroll", tabindex: "0" }, el("pre", { class: "dim", text: "loading..." }));
  const box = el("div", { id: "pn-box", class: "panel" }, el("div", { class: "title", text: "PATCH NOTES" }), scroll,
    el("div", {}, btn("CLOSE  esc", closeOverlay), el("span", { class: "dim", text: "  up/down, PgUp/PgDn or the mouse to scroll" })));
  openModal(box);
  scroll.focus();
  try { scroll.firstChild.innerHTML = await call("changelog.html", { cols: Math.max(40, Math.min(100, cells(box.clientWidth) - 4)) }); scroll.firstChild.className = ""; }
  catch (e) { scroll.firstChild.textContent = String(e); }
}

boot();
