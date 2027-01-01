"use strict";
/* ARMSTRONG desktop: the bridge to the engine, the theme, the character grid and the small UI helpers. */

const TAURI = window.__TAURI__ || null;
const A = {                       // app state
  settings: {}, theme: {}, version: "", desktopVersion: "", botName: "ARMSTRONG",
  cols: 120, rows: 40, cw: 9, lh: 19, compact: false, musicOn: false,
  handlers: {}, overlay: null, busy: false, arranging: false, static: null,
};

// ---------------------------------------------------------------- engine
async function call(method, params = {}, timeout = 120000) {
  if (!TAURI) throw new Error("not running inside ARMSTRONG Desktop");
  return TAURI.core.invoke("engine_call", { method, params, timeoutMs: timeout });
}
function invoke(cmd, args = {}) {
  if (!TAURI) return Promise.reject(new Error("not running inside ARMSTRONG Desktop"));
  return TAURI.core.invoke(cmd, args);
}
/* the interface's errors are written to ARMSTRONG's log (desktop-engine.log) */
function logError(where, e) { try { console.error(where, e); call("app.log", { text: `${where}: ${e && e.stack ? e.stack : e}` }).catch(() => {}); } catch (x) { /* nothing */ } }
window.addEventListener("error", (ev) => logError("error", ev.error || ev.message));
window.addEventListener("unhandledrejection", (ev) => logError("promise", ev.reason));
function on(event, fn) { (A.handlers[event] = A.handlers[event] || []).push(fn); }
function fire(event, data) { for (const fn of A.handlers[event] || []) { try { fn(data); } catch (e) { logError("event " + event, e); } } }
async function listenAll() {
  if (!TAURI) return;
  await TAURI.event.listen("engine", (e) => fire(e.payload.event, e.payload.data));
  await TAURI.event.listen("engine-exit", (e) => fire("engine-exit", e.payload));
  await TAURI.event.listen("window-focus", (e) => fire("window-focus", e.payload));
  await TAURI.event.listen("tray-restart", () => fire("tray-restart", {}));
}
/* engine "status" events fill a settings status line by its key; "progress" events move a bar */
on("status", (d) => { const el = document.getElementById(d.key); if (el) el.textContent = d.text; });
on("progress", (d) => {
  const el = document.getElementById(d.key); if (!el) return;
  el.classList.toggle("hidden", d.pct === null || d.pct === undefined);
  const inner = el.querySelector("div > div"); if (inner && d.pct !== null) inner.style.width = Math.max(0, Math.min(100, d.pct)) + "%";
});

// ---------------------------------------------------------------- theme
function applyTheme(t) {
  A.theme = t;
  const r = document.documentElement.style;
  const map = { bg: "background", fg: "primary", ac: "secondary", dim: "dim", al: "alert", acc: "accent", grad: "gradient", hb: "hl_bg",
    hf: "hl_fg", raised: "raised", arr: "arr", pick: "pick", sel: "sel", focus: "focus", muted: "muted", ai: "ai", code: "code_bg" };
  for (const [v, k] of Object.entries(map)) if (t[k]) r.setProperty("--" + v, t[k]);
}

// ---------------------------------------------------------------- the character grid (positions are in character cells)
function measure() {
  const m = document.getElementById("measure");
  const rect = m.getBoundingClientRect();
  A.cw = rect.width / m.textContent.length || 9;
  A.lh = parseFloat(getComputedStyle(document.body).lineHeight) || 19;
  A.cols = Math.max(20, Math.floor(window.innerWidth / A.cw));
  A.rows = Math.max(8, Math.floor(window.innerHeight / A.lh));
  A.compact = A.rows < 26 || A.cols < 64;            // same rule as the terminal app
  document.body.classList.toggle("compact", A.compact || window.innerWidth < A.cw * 100);
}
function cells(px) { return Math.ceil(px / A.cw - 0.01); }

// ---------------------------------------------------------------- small helpers
function el(tag, attrs = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k === "class") e.className = v;
    else if (k === "text") e.textContent = v;
    else if (k === "html") e.innerHTML = v;
    else if (k.startsWith("on") && typeof v === "function") e.addEventListener(k.slice(2), v);
    else if (k === "style" && typeof v === "object") Object.assign(e.style, v);
    else e.setAttribute(k, v === true ? "" : v);
  }
  for (const k of kids.flat()) if (k !== null && k !== undefined && k !== false) e.append(k instanceof Node ? k : document.createTextNode(String(k)));
  return e;
}
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
function esc(s) { return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }

/* [LABEL] buttons, exactly like the terminal's (the trailing space is the gap between buttons) */
function btn(label, fn, attrs = {}) {
  const b = el("span", Object.assign({ class: "btn" + (attrs.cls ? " " + attrs.cls : ""), tabindex: attrs.focusable === false ? null : "0" }, attrs.id ? { id: attrs.id } : {}));
  b.textContent = `[${label}] `;
  b.dataset.label = label;
  const go = (e) => { if (A.arranging && b.closest("#dash")) return; e.stopPropagation(); fn && fn(e); };
  b.addEventListener("click", go);
  b.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(e); } });
  return b;
}
function setLabel(b, label) { if (b && b.dataset.label !== label) { b.dataset.label = label; b.textContent = `[${label}] `; } }

/* [X] / [-] checkboxes and radio buttons */
function check(label, value, onchange, id) {
  const c = el("div", { class: "chk", tabindex: "0", id });
  const paint = () => { c.classList.toggle("on", !!c.value); c.innerHTML = `<span class="mk">[</span><span class="x">${c.value ? "X" : "-"}</span><span class="mk">]</span> ${esc(label)}`; };
  c.value = !!value;
  c.set = (v, quiet) => { c.value = !!v; paint(); if (!quiet && onchange) onchange(c.value); };
  c.addEventListener("click", () => c.set(!c.value));
  c.addEventListener("keydown", (e) => { if (e.key === " " || e.key === "Enter") { e.preventDefault(); c.set(!c.value); } });
  paint();
  return c;
}
function radios(id, options, current, onchange, grid = false) {
  const box = el("div", { class: "radios" + (grid ? " grid" : ""), id });
  box.value = current;
  const items = options.map(([key, label]) => {
    const r = el("div", { class: "rad", tabindex: "0", "data-key": key });
    r.paint = () => { const on_ = box.value === key; r.classList.toggle("on", on_); r.innerHTML = `<span class="mk">[</span><span class="x">${on_ ? "X" : "-"}</span><span class="mk">]</span> ${esc(label)}`; };
    const pick = () => { box.set(key); };
    r.addEventListener("click", pick);
    r.addEventListener("keydown", (e) => { if (e.key === " " || e.key === "Enter") { e.preventDefault(); pick(); } });
    return r;
  });
  box.set = (key, quiet) => { box.value = key; items.forEach((r) => r.paint()); if (!quiet && onchange) onchange(key); };
  items.forEach((r) => { r.paint(); box.append(r); });
  return box;
}
/* a selectable list; items: [{label, ...}] */
function list(id, onselect, onpick) {
  const l = el("div", { class: "list", tabindex: "0", id });
  l.items = []; l.index = null;
  l.fill = (items, emptyText) => {
    l.items = items || []; l.index = null; l.innerHTML = "";
    if (!l.items.length && emptyText) l.append(el("div", { class: "li dim", text: emptyText }));
    l.items.forEach((it, i) => {
      const row = el("div", { class: "li", text: it.label });
      row.addEventListener("click", () => { l.select(i); });
      row.addEventListener("dblclick", () => { l.select(i); onpick && onpick(it, i); });
      l.append(row);
    });
  };
  l.select = (i) => {
    if (!l.items.length) return;
    l.index = Math.max(0, Math.min(l.items.length - 1, i));
    [...l.children].forEach((c, j) => c.classList.toggle("on", j === l.index));
    const row = l.children[l.index]; row && row.scrollIntoView({ block: "nearest" });
    onselect && onselect(l.items[l.index], l.index);
  };
  l.selected = () => (l.index === null ? null : l.items[l.index]);
  l.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown") { e.preventDefault(); l.select(l.index === null ? 0 : l.index + 1); }
    else if (e.key === "ArrowUp") { e.preventDefault(); l.select(l.index === null ? 0 : l.index - 1); }
    else if (e.key === "Enter" && l.index !== null) { e.preventDefault(); onpick && onpick(l.items[l.index], l.index); }
  });
  return l;
}
function progressBar(id) { return el("div", { class: "bar hidden", id }, el("div", {}, el("div"))); }

/* pop-up messages, bottom right, like the terminal's */
function notify(text, opts = {}) {
  const t = el("div", { class: "toast" + (opts.severity === "warning" ? " warning" : "") });
  if (opts.title) t.append(el("div", { class: "tt", text: opts.title }));
  t.append(el("div", { text }));
  $("#toasts").append(t);
  setTimeout(() => t.remove(), (opts.timeout || 5) * 1000);
}
async function copyText(text) {
  try { await navigator.clipboard.writeText(text); return true; }
  catch (e) {
    const ta = el("textarea", { style: { position: "fixed", left: "-9999px" } }); ta.value = text; document.body.append(ta); ta.select();
    const ok = document.execCommand("copy"); ta.remove(); return ok;
  }
}
async function systemNotify(title, body) {
  try { await invoke("plugin:notification|notify", { options: { title, body } }); } catch (e) { /* the pop-up in the window still shows */ }
}
function beep() {
  try {
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    const o = ctx.createOscillator(), g = ctx.createGain();
    o.frequency.value = 880; g.gain.value = 0.08; o.connect(g); g.connect(ctx.destination); o.start();
    setTimeout(() => { o.stop(); ctx.close(); }, 250);
  } catch (e) { /* no sound */ }
}
/* native file / folder pickers (Tauri dialog plugin) */
async function pickFile(title, extensions) {
  try {
    const r = await invoke("plugin:dialog|open", { options: { title, multiple: false, directory: false,
      filters: extensions ? [{ name: "Files", extensions }] : undefined } });
    return typeof r === "string" ? r : (r && r.path) || null;
  } catch (e) { return null; }
}
async function pickFolder(title) {
  try {
    const r = await invoke("plugin:dialog|open", { options: { title, multiple: false, directory: true } });
    return typeof r === "string" ? r : (r && r.path) || null;
  } catch (e) { return null; }
}
function pad(n, w) { return String(n).padStart(w, " "); }
function fmtClock(d) {
  const days = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"], mons = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  return `${days[d.getDay()]} ${String(d.getDate()).padStart(2, "0")} ${mons[d.getMonth()]}  ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}
/* display width in character cells (emoji and wide characters take two, like the terminal) */
function cellLen(s) {
  let n = 0;
  for (const ch of s) {
    const c = ch.codePointAt(0);
    n += (c >= 0x1100 && (c <= 0x115f || (c >= 0x2e80 && c <= 0xa4cf) || (c >= 0xac00 && c <= 0xd7a3) || (c >= 0xf900 && c <= 0xfaff) ||
      (c >= 0xfe30 && c <= 0xfe4f) || (c >= 0xff00 && c <= 0xff60) || (c >= 0xffe0 && c <= 0xffe6) || (c >= 0x1f300 && c <= 0x1faff) ||
      (c >= 0x20000 && c <= 0x3fffd))) ? 2 : (c >= 0x300 && c <= 0x36f) || c === 0x200d || (c >= 0xfe00 && c <= 0xfe0f) ? 0 : 1;
  }
  return n;
}
function cellCut(s, room) {
  if (cellLen(s) <= room) return s;
  let out = "", n = 0;
  for (const ch of s) { const w = cellLen(ch); if (n + w > room - 1) break; out += ch; n += w; }
  return out + "…";
}
