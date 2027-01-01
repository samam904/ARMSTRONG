"use strict";
/* ARMSTRONG desktop: Settings. The same tabs, boxes, help text and behaviour as the terminal app's Settings, plus a few
   desktop-only options (tray, always on top, text size, the desktop app's own updates). */

const SECTIONS = [["custom", "CUSTOMISATION"], ["startup", "START & WINDOW"], ["music", "MUSIC"], ["home", "HOME DEVICES"], ["web", "WEB & SEARCH"],
  ["model", "AI MODEL"], ["memory", "MEMORY"], ["mail", "MAIL & GAMES"], ["updates", "UPDATES"], ["help", "HELP & COMMANDS"]];
const ALIASES = { main: "look", widgets: "widgets", visualizer: "viz", splash: "splash", maker: "maker" };
const JUMPS = [["look", "THEME"], ["widgets", "WIDGETS"], ["maker", "MAKE A WIDGET"], ["mine", "YOUR WIDGETS"], ["splash", "START-UP SCREEN"],
  ["viz", "VISUALIZER"], ["names", "NAMES & WEATHER"]];

let SS = null;      // the open settings screen's state

// ---------------------------------------------------------------- building blocks
const H3 = (t) => el("h3", { text: t });
const note = (t) => el("div", { class: "note", text: t });
const status = (id) => el("div", { class: "status", id });
const row = (...kids) => el("div", { class: "row" }, ...kids);
function field(label, input, id) { return el("div", { class: "field", id }, el("label", { text: label }), input); }
function inp(id, value, opts = {}) {
  const i = el("input", { id, value: value ?? "", placeholder: opts.placeholder, type: opts.password ? "password" : "text", maxlength: opts.max });
  if (opts.save) {
    let t = null;
    i.addEventListener("input", () => { clearTimeout(t); t = setTimeout(() => opts.save(i.value), 350); });
  }
  if (opts.enter) i.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); opts.enter(i.value); } });
  return i;
}
function saver(path, fn = (v) => v.trim()) { return (v) => call("settings.set", { path, value: fn(v) }).then(marks); }
function setStatus(id, text) { const e = document.getElementById(id); if (e) e.textContent = text ?? ""; marks(); }
function swatch(label, color, onchange, id) {
  const s = el("div", { class: "swatch", tabindex: "0", id });
  s.color = color;
  s.paint = () => { s.innerHTML = `<span class="dim">[</span><span class="blk" style="background:${s.color}"></span><span class="dim">]</span> ${esc(label)}  ${s.color}`; };
  s.setColor = (c) => { s.color = c; s.paint(); };
  const open = () => colorPicker(s.color, `Choose: ${label}`, (c) => { if (c) { s.setColor(c); onchange && onchange(c); } });
  s.addEventListener("click", open);
  s.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); } });
  s.paint();
  return s;
}
function part(key, ...kids) { return el("div", { class: "part", id: "part-" + key }, ...kids); }
async function run(fn, statusId) {
  try { const r = await fn(); if (statusId && r !== undefined && r !== null) setStatus(statusId, typeof r === "string" ? r : r.message || ""); return r; }
  catch (e) { if (statusId) setStatus(statusId, "Error: " + (e.message || e)); return null; }
}

// ====================================================================== the screen
async function openSettings(section) {
  if (SS) return SS.show(section);
  let jumpTo = ALIASES[section] || null;
  if (jumpTo) section = "custom";
  if (!SECTIONS.some(([k]) => k === section)) section = "custom";
  if (!A.static) { try { A.static = await call("settings.static"); } catch (e) { return notify("Settings couldn't open: " + e, { severity: "warning" }); } }
  let S;
  try { S = await call("settings.get"); } catch (e) { return notify("Settings couldn't open: " + e, { severity: "warning" }); }
  A.settings = S;
  const nav = el("div", { class: "navlist", tabindex: "0", id: "nav" });
  const body = el("div", { id: "set-body", tabindex: "-1" });
  const box = el("div", { id: "set-box", class: "panel" },
    el("div", { id: "set-nav" }, el("div", { class: "title", text: "SETTINGS" }), nav,
      el("div", { class: "note", id: "nav-legend", text: "[X] = on / set up\n[-] = off / not set up\n\nup/down: sections\nleft/right: into the page\nshift+tab: back here\nPgUp/PgDn: scroll\n\nCtrl + / Ctrl -: text size" }),
      btn("CLOSE  esc", () => closeSettings())),
    body);
  SS = { S, nav, body, box, built: {}, current: null, timers: [] };
  const m = $("#modal"); m.innerHTML = ""; m.append(box); m.classList.add("on"); m.classList.remove("top-right");
  m.onclick = (e) => { if (e.target === m) closeSettings(); };
  SS.ov = { key: settingsKey };
  pushOverlay(SS.ov);
  SECTIONS.forEach(([k, label]) => {
    const n = el("div", { class: "nav", "data-key": k, id: "navl-" + k, text: "    " + label });
    n.addEventListener("click", () => SS.show(k, true));
    nav.append(n);
  });
  SS.show = (key, scrollTop = true) => {
    if (ALIASES[key]) { jumpTo = ALIASES[key]; key = "custom"; }
    if (!SECTIONS.some(([k]) => k === key)) key = "custom";
    SS.current = key;
    for (const n of $$(".nav", nav)) n.classList.toggle("on", n.dataset.key === key);
    for (const [k] of SECTIONS) { if (SS.built[k]) SS.built[k].classList.toggle("hidden", k !== key); }
    if (!SS.built[key]) { const sec = el("div", { class: "sec", id: "sec-" + key }); SS.built[key] = sec; body.append(sec); BUILD[key](sec, S); }
    if (scrollTop) body.scrollTop = 0;
    if (jumpTo) { const j = jumpTo; jumpTo = null; setTimeout(() => jump(j), 30); }
  };
  SS.show(section);
  call("viz.start", { force: true }).catch(() => {});        // the preview in CUSTOMISATION > VISUALIZER moves
  marks();
  nav.focus();
}
function jump(key) {
  if (SS.current !== "custom") SS.show("custom", false);
  const p = document.getElementById("part-" + key);
  if (p) SS.body.scrollTop = p.offsetTop - SS.body.offsetTop;
}
async function marks() {
  if (!SS) return;
  let st;
  try { st = await call("settings.status"); } catch (e) { return; }
  for (const [k, label] of SECTIONS) {
    const n = document.getElementById("navl-" + k); if (!n) continue;
    const mk = st[k] === null || st[k] === undefined ? "   " : st[k] ? "[X]" : "[-]";
    n.textContent = `${mk} ${label}`;
  }
}
function closeSettings(then) {
  if (!SS) return;
  for (const t of SS.timers) clearInterval(t);
  popOverlay(SS.ov);
  SS = null;
  const m = $("#modal"); m.classList.remove("on"); m.innerHTML = "";
  const vz = (A.settings.visualizer || {});
  (vz.enabled === false ? call("viz.stop") : call("viz.start", { force: false })).catch(() => {});
  refreshLook(false).then(() => { if (then) then(); });
  $("#prompt").focus();
}
function settingsKey(e) {
  if (document.querySelector("#cp-box")) return false;
  if (e.key === "Escape") { e.preventDefault(); return closeSettings(); }
  const bodyEl = SS.body;
  if (e.key === "PageUp" || e.key === "PageDown") { e.preventDefault(); bodyEl.scrollTop += (e.key === "PageUp" ? -1 : 1) * Math.max(3 * A.lh, bodyEl.clientHeight - 2 * A.lh); return; }
  if ((e.ctrlKey || e.metaKey) && (e.key === "Home" || e.key === "End")) { e.preventDefault(); bodyEl.scrollTop = e.key === "Home" ? 0 : bodyEl.scrollHeight; return; }
  if ((e.ctrlKey || e.metaKey) && ["=", "+", "-", "0"].includes(e.key)) { e.preventDefault(); zoom(e.key); return; }
  if (document.activeElement === SS.nav) {
    const i = SECTIONS.findIndex(([k]) => k === SS.current);
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); SS.show(SECTIONS[Math.max(0, Math.min(SECTIONS.length - 1, i + (e.key === "ArrowDown" ? 1 : -1)))][0]); return; }
    if (e.key === "ArrowRight" || e.key === "ArrowLeft" || e.key === "Enter") {
      e.preventDefault();
      const first = SS.built[SS.current].querySelector("input, textarea, [tabindex='0']");
      (first || bodyEl).focus(); return;
    }
  }
  if (e.key === "Tab" && e.shiftKey) {
    const first = SS.built[SS.current] && SS.built[SS.current].querySelector("input, textarea, [tabindex='0']");
    if (document.activeElement === first) { e.preventDefault(); SS.nav.focus(); return; }
  }
  return false;   // let the focused box have the key
}

// ====================================================================== the pages
const BUILD = {};

// ---------------------------------------------------------------- CUSTOMISATION
BUILD.custom = (sec, S) => {
  const ST = A.static;
  sec.append(H3("CUSTOMISATION"), note("Everything about how ARMSTRONG looks, in one place. Jump to:"),
    el("div", { class: "jump" }, ...JUMPS.map(([k, l]) => btn(l, () => jump(k)))));
  // THEME
  const themeList = list("theme-list", (it) => pickTheme(it.name));
  const sw = {};
  const slider = el("div", { class: "pre", id: "text-slider" });
  const themeName = inp("theme-name", S.theme);
  const paintSlider = (sl) => {
    const pos = Math.round(sl.level * 39);
    slider.innerHTML = "";
    const line = el("div", {}, el("span", { text: "darker " }));
    sl.ramp.forEach((c, i) => {
      const b = el("span", { text: i === pos ? "|" : "█", style: { color: i === pos ? "var(--bg)" : c, background: i === pos ? c : "transparent", cursor: "pointer", fontWeight: i === pos ? "bold" : "normal" } });
      b.addEventListener("click", () => run(async () => applyThemeResult(await call("themes.text_level", { level: i / 39 }))));
      line.append(b);
    });
    line.append(el("span", { text: " lighter" }));
    const okk = sl.contrast >= 4.5;
    const verdict = el("div", { style: { color: okk ? "var(--fg)" : "#ff5050", fontWeight: okk ? "normal" : "bold" },
      text: `[${okk ? "X" : "-"}] contrast ${sl.contrast.toFixed(1)}:1  ` + (sl.contrast >= 7 ? "easy to read" : okk ? "readable" : "HARD TO READ: slide it, or press FIX") });
    slider.append(line, verdict);
  };
  const applyThemeResult = (r) => {
    if (!r) return;
    applyTheme(r.theme);
    for (const k of ST.theme_keys) sw[k] && sw[k].setColor(r.colors[k]);
    themeName.value = r.name;
    if (r.slider) paintSlider(r.slider);
    if (r.message) notify(r.message);
    fillThemes(r.name);
  };
  const fillThemes = async (cur) => {
    const t = await call("themes.list");
    themeList.fill(t.names.map((n) => ({ name: n, label: n + (t.presets.includes(n) ? "" : "  (custom)") })));
    const i = t.names.indexOf(cur || t.current);
    if (i >= 0) { themeList.index = i; [...themeList.children].forEach((c, j) => c.classList.toggle("on", j === i)); }
  };
  const pickTheme = (name) => run(async () => { applyThemeResult(await call("themes.pick", { name })); refreshLook(false); });
  const look = part("look", el("div", { style: { height: "1em" } }), H3("THEME"), note("Pick a theme, then click any colour below to change it with the colour wheel."), themeList);
  for (const k of ST.theme_keys) {
    sw[k] = swatch(ST.theme_labels[k], A.theme[k] || "#000000", (c) => run(async () => { applyThemeResult(await call("themes.set_color", { key: k, color: c })); refreshLook(false); }), "col-" + k);
    look.append(sw[k]);
  }
  look.append(note("Accent colours the dividing line and outlines without changing your text colours. Gradient makes the greeting banner and the dividing line fade into it; set it to the same colour as Primary for none."),
    el("div", { style: { height: "1em" } }), note("Text brightness: if you made the background very light or dark, slide this until the check says it's readable."), slider,
    row(btn("FIX READABILITY", () => run(async () => applyThemeResult(await call("themes.text_level", { fix: true }))))),
    row(themeName, btn("SAVE AS MY THEME", () => run(async () => { const r = await call("themes.save", { name: themeName.value || "My theme" }); applyTheme(r.theme); fillThemes(r.name); notify(`Saved theme '${r.name}'.`); })),
      btn("DELETE", () => run(async () => { const r = await call("themes.delete"); if (!r.ok) return notify(r.message, { severity: "warning" }); applyTheme(r.theme); fillThemes("Phosphor"); refreshLook(false); }))),
    el("div", { style: { height: "1em" } }), H3("TEXT ALIGNMENT"),
    note("Assistant messages:"), radios("al-ai", [["left", "Left"], ["right", "Right"]], S.align_ai, (v) => { A.settings.align_ai = v; call("settings.set", { path: "align_ai", value: v }); }),
    note("Your messages:"), radios("al-user", [["left", "Left"], ["right", "Right"]], S.align_user, (v) => { A.settings.align_user = v; call("settings.set", { path: "align_user", value: v }); }));
  fillThemes(S.theme);
  call("themes.slider").then(paintSlider);
  // WIDGETS
  const hide = new Set(S.hidden_tiles || []);
  const built = [["greeting", "Greeting banner"], ["clock", "Date, time & weather"], ["transport", "Music buttons (when music is on)"],
    ["nowplaying", "Now playing (when music is on)"], ["volume", "Volume (when music is on)"]];
  const wparts = part("widgets", el("div", { style: { height: "1em" } }), H3("WIDGETS ON THE MAIN SCREEN"),
    note("[X] shown  [-] hidden. Music, visualizer and home widgets only appear once they're set up."));
  const wchecks = el("div", {});
  wparts.append(wchecks);
  const fillChecks = async () => {
    const ws = await call("widgets.list");
    const h = new Set((await call("settings.get")).hidden_tiles || []);
    wchecks.innerHTML = "";
    for (const [tid, lbl] of built) wchecks.append(check(lbl, !h.has(tid), (v) => call("layout.set_hidden", { tid, hide: !v }), "tw-" + tid));
    for (const w of ws) wchecks.append(check((w.title || w.label) + "  (yours)", !h.has(w.id), (v) => call("layout.set_hidden", { tid: w.id, hide: !v }), "tw-" + w.id));
  };
  fillChecks();
  wparts.append(el("div", { style: { height: "1em" } }),
    row(btn("ARRANGE ON SCREEN", () => closeSettings(() => toggleArrange())), btn("RESET LAYOUT", () => call("layout.reset").then(() => notify("Layout reset to the default.")))),
    note("ARRANGE: drag widgets with the mouse (or click one and use the arrow keys); ENTER when done. New widgets find a free space by themselves. Widgets get up to about half the window, so the chat always has room: one that's too tall for a small window hides until the window is bigger."));
  sec.append(look, wparts, buildMaker(S, fillChecks), buildMine(), buildSplash(S), buildViz(S), buildNames(S));
};

// ---------------------------------------------------------------- the widget maker
function buildMaker(S, onChanged) {
  const ST = A.static;
  const kinds = Object.fromEntries(ST.widget_kinds.map(([k, label, help, refresh]) => [k, { label, help, refresh }]));
  const MK = { kind: "text", editing: null, pic: "", tick: 0, loadingPic: false };
  const ask = inp("nw-ask", "", { placeholder: "e.g. 'a little rocket animation' or 'days until summer'", enter: () => askAi() });
  const kindR = radios("nw-kind", ST.widget_kinds.map(([k, l]) => [k, l]), "text", (k) => kindChanged(k), true);
  const help = el("div", { class: "accent wrap", id: "nw-help", text: kinds.text.help });
  const title = inp("nw-title", "", { save: () => preview() });
  const content = el("textarea", { id: "nw-content", rows: 6 });
  content.addEventListener("input", () => previewSoon());
  const file = inp("nw-file", "", { placeholder: "picture file, e.g. C:\\Users\\you\\Pictures\\moon.png" });
  let picTimer = null;
  file.addEventListener("input", () => { if (MK.loadingPic) { MK.loadingPic = false; return; } clearTimeout(picTimer); picTimer = setTimeout(makePicture, 500); });
  const picMode = radios("nw-picmode", [["ascii", "Text characters (retro)"], ["color", "Real colours"]], "ascii", () => makePictureSoon());
  const rows = inp("nw-rows", "10", { save: () => makePictureSoon() });
  const picOpts = el("div", { id: "nw-picopts" }, row(file, btn("BROWSE", async () => {
    const p = await pickFile("Choose a picture for your widget", ["png", "jpg", "jpeg", "gif", "bmp", "webp"]);
    if (p) { file.value = p; makePicture(); } else setStatus("nw-status", "No picture chosen. You can also type or paste its path into the box.");
  })), picMode, field("Height (rows, 3-14)", rows));
  const font = radios("nw-font", ST.big_fonts, "small", () => preview());
  const fontOpts = el("div", { id: "nw-fontopts" }, note("Letter style:"), font);
  const every = inp("nw-every", "60", { save: () => preview() });
  const size = inp("nw-size", "30", { save: () => { preview(); if (MK.kind === "picture") makePictureSoon(); } });
  const everyRow = field("Refresh every (seconds)", every, "nw-everyrow"), sizeRow = field("Width (characters)", size, "nw-sizerow");
  const frame = radios("nw-frame", ST.widget_frames.map((f) => [f, f[0].toUpperCase() + f.slice(1)]), "rounded", () => preview(), true);
  const themeCol = check("Use the theme's colour", true, () => preview(), "nw-themecol");
  const color = swatch("Widget colour", A.theme.secondary, () => { themeCol.set(false, true); preview(); }, "nw-color");
  const prev = el("pre", { id: "nw-preview" });
  const addB = btn("ADD WIDGET", () => add(), { id: "nw-add" }), cancelB = btn("CANCEL EDIT", () => { clear(); setStatus("nw-status", "Edit cancelled."); }, { id: "nw-cancel", cls: "hidden" });
  const num = (e, d, lo, hi, f = parseInt) => { const v = f(e.value.trim()); return isNaN(v) ? d : Math.max(lo, Math.min(hi, v)); };
  function build() {
    const kind = MK.kind;
    const w = { kind, title: title.value.trim().slice(0, 40), content: content.value.slice(0, 6000), frame: frame.value, color: themeCol.value ? "" : color.color };
    const r = kinds[kind].refresh;
    if (r === "every" || r === "slow") w.every = num(every, 60, 0.2, 86400, parseFloat);
    if (["picture", "quotes", "bigtext", "command", "web", "ai"].includes(kind)) w.size = num(size, 36, 10, 120);
    if (kind === "bigtext") w.font = font.value;
    if (kind === "picture") Object.assign(w, { content: "", picture: MK.pic || "", picture_color: picMode.value === "color", source: file.value.trim().replace(/^"|"$/g, ""), rows: num(rows, 10, 3, 14) });
    return w;
  }
  let pt = null;
  function previewSoon() { clearTimeout(pt); pt = setTimeout(preview, 250); }
  async function preview() {
    MK.tick++;
    try { prev.innerHTML = await call("widgets.preview", { spec: build(), tick: MK.tick, max_width: Math.max(30, cells(SS ? SS.body.clientWidth : 600) - 4) }); }
    catch (e) { prev.textContent = `(can't show this yet: ${e})`; }
  }
  function kindChanged(kind, keep) {
    MK.kind = kind;
    help.textContent = kinds[kind].help;
    picOpts.classList.toggle("hidden", kind !== "picture");
    fontOpts.classList.toggle("hidden", kind !== "bigtext");
    content.classList.toggle("hidden", ["picture", "system"].includes(kind));
    everyRow.classList.toggle("hidden", !["every", "slow"].includes(kinds[kind].refresh));
    sizeRow.classList.toggle("hidden", !["picture", "quotes", "bigtext", "command", "web", "ai"].includes(kind));
    if (!keep) {
      every.value = { animation: "1", quotes: "30", command: "60", web: "600", ai: "3600" }[kind] || "60";
      size.value = { picture: "30", bigtext: "60" }[kind] || "36";
    }
    previewSoon();
  }
  function makePictureSoon() { clearTimeout(picTimer); picTimer = setTimeout(makePicture, 500); }
  async function makePicture() {
    const path = file.value.trim().replace(/^["']|["']$/g, "");
    if (!path) return;
    const r = await run(() => call("widgets.picture", { path, cols: num(size, 30, 10, 120), rows: num(rows, 10, 3, 14), mode: picMode.value }));
    if (!r) return;
    MK.pic = r.markup; setStatus("nw-status", r.message); preview();
  }
  function load(w, editing) {
    const kind = kinds[w.kind] ? w.kind : "text";
    kindR.set(kind, true);
    title.value = w.title || "";
    content.value = kind !== "picture" ? (w.content || "") : "";
    every.value = String(w.every ?? 60).replace(/\.0$/, "");
    size.value = String(w.size ?? (kind === "picture" ? 30 : 36));
    frame.set(ST.widget_frames.includes(w.frame) ? w.frame : "none", true);
    if (w.font) font.set(w.font, true);
    themeCol.set(!w.color, true);
    if (w.color) color.setColor(w.color);
    if (kind === "picture") { MK.pic = w.picture || ""; picMode.set(w.picture_color ? "color" : "ascii", true); rows.value = String(w.rows || 10); MK.loadingPic = true; file.value = w.source || ""; }
    MK.editing = editing || null;
    setLabel(addB, editing ? "SAVE CHANGES" : "ADD WIDGET");
    cancelB.classList.toggle("hidden", !editing);
    kindChanged(kind, true);
  }
  function clear() {
    MK.editing = null; MK.pic = ""; content.value = ""; title.value = ""; file.value = "";
    setLabel(addB, "ADD WIDGET"); cancelB.classList.add("hidden"); previewSoon();
  }
  async function add() {
    const r = await run(() => call("widgets.save", { spec: build(), editing: MK.editing }));
    if (!r) return;
    setStatus("nw-status", r.message);
    if (r.ok) { clear(); fillMine(); onChanged && onChanged(); }
  }
  async function askAi() {
    const desc = ask.value.trim();
    if (!desc) return setStatus("nw-status", "Type what you'd like first, e.g. 'a tiny cat' or 'a countdown to Christmas'.");
    setStatus("nw-status", "ARMSTRONG is making it... (a few seconds)");
    try { const w = await call("widgets.ai_design", { description: desc }, 180000); load(w); setStatus("nw-status", "Here's what ARMSTRONG made. Change anything you like, then press ADD WIDGET."); }
    catch (e) { setStatus("nw-status", `Couldn't make it: ${e}`); }
  }
  MAKER = { load, jumpTo: () => jump("maker") };
  const p = part("maker", el("div", { style: { height: "1em" } }), H3("MAKE YOUR OWN WIDGET"),
    note("Pick a kind, fill it in and watch the preview, then ADD WIDGET. Or just describe what you want and let ARMSTRONG make it (you can still change it before adding)."),
    row(ask, btn("ASK ARMSTRONG", () => askAi())), el("div", { style: { height: "1em" } }), note("Kind:"), kindR, help,
    field("Title (optional)", title), content, picOpts, fontOpts, everyRow, sizeRow, note("Frame:"), frame, themeCol, color,
    el("div", { style: { height: "1em" } }), H3("PREVIEW"), prev, row(addB, cancelB), status("nw-status"));
  kindChanged("text");
  SS.timers.push(setInterval(() => { if (SS && SS.current === "custom" && kinds[MK.kind].refresh !== null) preview(); }, 1000));
  return p;
}
let MAKER = null;
let fillMine = () => {};
function buildMine() {
  const l = list("cw-list");
  const code = inp("cw-code", "", { placeholder: "paste a widget code (ARMW1:...) here" });
  fillMine = async () => {
    const ws = await call("widgets.list");
    l.fill(ws.map((w) => ({ w, label: `${w.title || "(untitled)"}   ${w.label}` })), "None yet.");
  };
  const pick = () => { const it = l.selected(); if (!it) setStatus("cw-status", "Pick one of your widgets in the list first."); return it && it.w; };
  const p = part("mine", el("div", { style: { height: "1em" } }), H3("YOUR WIDGETS"),
    note("Pick one, then EDIT it, DELETE it, or COPY CODE to share it: a friend pastes the code below and presses IMPORT. Codes never include your file paths."),
    l, el("div", { class: "jump" },
      btn("EDIT", () => { const w = pick(); if (!w) return; MAKER.load(w, w.id); setStatus("nw-status", `Editing '${w.title || w.label}'. Press SAVE CHANGES when you're done.`); MAKER.jumpTo(); }),
      btn("DELETE", async () => { const w = pick(); if (!w) return; await call("widgets.delete", { wid: w.id }); fillMine(); setStatus("cw-status", `Deleted '${w.title || w.label}'.`); }),
      btn("COPY CODE", async () => { const w = pick(); if (!w) return; const c = await call("widgets.share", { wid: w.id }); code.value = c; const ok = await copyText(c);
        setStatus("cw-status", ok ? "Code copied. Send it to a friend; they paste it here and press IMPORT." : "Here's the code: select it in the box and copy it."); })),
    row(code, btn("IMPORT", async () => {
      try {
        const r = await call("widgets.import", { code: code.value });
        MAKER.load(r.widget); code.value = "";
        setStatus("nw-status", "Imported into the maker below: check the preview, then press ADD WIDGET." + (r.risky ? `\nCareful: this widget runs a command on your PC:\n  ${(r.widget.content || "").slice(0, 200)}\nOnly add it if you trust whoever sent it.` : ""));
        setStatus("cw-status", "Imported. It's in MAKE A WIDGET, ready to add."); MAKER.jumpTo();
      } catch (e) { setStatus("cw-status", String(e.message || e)); }
    })), status("cw-status"));
  fillMine();
  return p;
}

// ---------------------------------------------------------------- start-up screen art
function buildSplash(S) {
  const sp = S.splash;
  const prev = el("pre", { id: "art-preview" });
  const showPrev = (r) => { prev.style.color = r.color; prev.textContent = r.lines.join("\n"); };
  const refresh = () => call("art.preview").then(showPrev);
  const path = inp("art-path", "", { placeholder: "C:\\Users\\you\\art.txt", enter: () => loadArt() });
  const paste = el("textarea", { id: "art-paste", rows: 8 });
  const loadArt = () => run(async () => { showPrev(await call("art.load", { path: path.value.trim().replace(/^["']|["']$/g, "") })); notify("Art loaded and saved."); });
  const colorMode = radios("sp-colormode", [["theme", "Match the theme"], ["custom", "My own colour"]], sp.use_theme !== false ? "theme" : "custom",
    (v) => call("settings.set", { path: "splash.use_theme", value: v === "theme" }).then(refresh));
  const p = part("splash", el("div", { style: { height: "1em" } }), H3("START-UP SCREEN"),
    check("Show the start-up screen", sp.enabled, (v) => saver("splash.enabled", (x) => x)(v), "sp-enabled"),
    check("Show the INITIALIZING loader", sp.show_loader !== false, (v) => saver("splash.show_loader", (x) => x)(v), "sp-loader"),
    el("div", { style: { height: "1em" } }), H3("ASCII ART"),
    note("Type or paste the path of a .txt file, or press BROWSE:"),
    row(path, btn("BROWSE", async () => { const f = await pickFile("Choose a text file with ASCII art", ["txt", "asc", "nfo"]); if (f) { path.value = f; loadArt(); } }), btn("LOAD", () => loadArt())),
    note("...or paste art here:"), paste,
    row(btn("USE PASTED ART", () => run(async () => { showPrev(await call("art.paste", { text: paste.value })); notify("Pasted art saved."); })),
      btn("DEFAULT ART", () => call("art.default").then(showPrev))),
    el("div", { style: { height: "1em" } }), H3("FRAME"),
    note("A border drawn around your art. Open the drop-down to see them all, or pick one and watch the PREVIEW below."),
    el("details", {}, el("summary", { text: "SHOW WHAT EACH FRAME LOOKS LIKE" }), el("div", {}, el("pre", { text: A.static.frame_gallery }))),
    radios("sp-frame", A.static.frames, sp.frame || "none", (v) => call("settings.set", { path: "splash.frame", value: v }).then(refresh)),
    check("Double width (makes small art bigger)", sp.double_width, (v) => call("settings.set", { path: "splash.double_width", value: v }).then(refresh), "sp-double"),
    el("div", { style: { height: "1em" } }), H3("ART COLOUR"), colorMode,
    swatch("Art colour", sp.color || A.theme.primary, (c) => { colorMode.set("custom", true); call("settings.set", { path: "splash", value: { color: c, use_theme: false } }).then(refresh); }, "sp-color"),
    el("div", { style: { height: "1em" } }), H3("PREVIEW"), prev,
    row(btn("PLAY START-UP", async () => showSplash(await call("look.splash")))));
  refresh();
  return p;
}

// ---------------------------------------------------------------- visualizer
function buildViz(S) {
  const v = S.visualizer;
  const num = (id, path, lo, hi, val) => inp(id, String(val), { save: (x) => { const n = parseInt(x, 10); if (!isNaN(n)) call("settings.set", { path, value: Math.max(lo, Math.min(hi, n)) }); } });
  const bars = swatch("Bars", v.color || A.theme.primary, (c) => call("settings.set", { path: "visualizer.color", value: c }), "vz-color");
  const peaks = swatch("Peaks", v.peak_color || A.theme.secondary, (c) => call("settings.set", { path: "visualizer.peak_color", value: c }), "vz-peak");
  return part("viz", el("div", { style: { height: "1em" } }), H3("AUDIO VISUALIZER"),
    check("Show the visualizer", v.enabled, (x) => { A.settings.visualizer = Object.assign({}, A.settings.visualizer, { enabled: x }); call("settings.set", { path: "visualizer.enabled", value: x }); }, "vz-on"),
    el("div", { style: { height: "1em" } }), H3("STYLE"), radios("vz-style", A.static.viz_styles, v.style, (x) => call("settings.set", { path: "visualizer.style", value: x })),
    field("Width (characters)", num("vz-width", "visualizer.width", 6, 64, v.width)),
    field("Height (rows, 1-6)", num("vz-rows", "visualizer.rows", 1, 6, v.rows || 2)),
    field("Smoothness (frames/s)", num("vz-fps", "visualizer.fps", 10, 60, v.fps)),
    el("div", { style: { height: "1em" } }), H3("COLOURS"), note("Leave on 'theme' to follow your theme's colours."), bars, peaks,
    btn("USE THEME COLOURS", () => call("settings.set", { path: "visualizer", value: { color: "", peak_color: "" } }).then(() => { bars.setColor(A.theme.primary); peaks.setColor(A.theme.secondary); })),
    el("div", { style: { height: "1em" } }), H3("LISTEN TO"),
    note(A.static.windows ? "Windows can only listen to everything you hear." : "Pick one app (e.g. Cider) so voices in Discord don't move the bars:"),
    radios("vz-src", A.static.viz_sources, v.source || "all", (x) => call("settings.set", { path: "visualizer.source", value: x })),
    el("div", { style: { height: "1em" } }), H3("PREVIEW"), el("pre", { id: "vz-preview", class: "dim", text: "(play some music to see it move)" }));
}

// ---------------------------------------------------------------- names, special days, weather
function buildNames(S) {
  const ev = S.events || {};
  const bday = inp("ev-bday", ev.birthday || "", { placeholder: "e.g. 21 Mar", save: (x) => call("events.check", { birthday: x }).then((m) => setStatus("ev-status", m)) });
  const custom = el("textarea", { id: "ev-custom", rows: 4 }); custom.value = ev.custom || "";
  let t = null;
  custom.addEventListener("input", () => { clearTimeout(t); t = setTimeout(() => call("events.check", { custom: custom.value }).then((m) => setStatus("ev-status", m)), 400); });
  return part("names", el("div", { style: { height: "1em" } }), H3("NAMES"),
    field("Assistant's name", inp("bot-name", S.bot_name, { save: (x) => { if (x.trim()) call("settings.set", { path: "bot_name", value: x.trim().slice(0, 60) }); } })),
    field("Your name (optional)", inp("user-name", S.user_name || "", { save: (x) => call("settings.set", { path: "user_name", value: x.trim().slice(0, 60) }) })),
    el("div", { style: { height: "1em" } }), H3("SPECIAL DAYS"),
    note("On New Year, Christmas, Halloween, Easter and other special days the greeting changes and ARMSTRONG says so."),
    check("Special day greetings", ev.enabled !== false, (x) => call("settings.set", { path: "events.enabled", value: x }), "ev-on"),
    check("Include UK days (St David's, Bonfire Night, Boxing Day)", ev.uk !== false, (x) => call("settings.set", { path: "events.uk", value: x }), "ev-uk"),
    field("Your birthday", bday),
    note("Your own special days, one per line: a date then the message, e.g. '14 Feb Anniversary!' or '2027-06-20 Holiday starts!' (with a year = that year only). Short messages go in the big banner too."),
    custom, status("ev-status"),
    el("div", { style: { height: "1em" } }), H3("WEATHER"),
    check("Show the weather", S.weather !== false, (x) => call("settings.set", { path: "weather", value: x }), "weather"),
    check("Allow location: show my town before the temperature", !!S.weather_show_place, (x) => call("settings.set", { path: "weather_show_place", value: x }), "weather-place"),
    note("With the town box empty, your town is worked out from your internet address by the weather service (wttr.in). Type a town to use that instead; nothing else is shared."),
    field("Town (blank = automatic)", inp("weather-loc", S.weather_location || "", { save: saver("weather_location") })));
}

// ---------------------------------------------------------------- START & WINDOW (+ the desktop app's own options)
BUILD.startup = (sec, S) => {
  const d = S.desktop || {};
  const cap = keyCapture(S.hotkey || "", () => setHotkey());
  const setHotkey = () => { if (!cap.key) return setStatus("hk-status", "Click the key box and press a key first."); setStatus("hk-status", "Setting..."); run(() => call("hotkey.set", { key: cap.key }), "hk-status"); };
  const fs = inp("desk-fs", String(d.font_size || 15), { save: (x) => { const n = parseInt(x, 10); if (!isNaN(n)) { const v = Math.max(10, Math.min(28, n)); A.settings.desktop = Object.assign({}, A.settings.desktop, { font_size: v }); document.documentElement.style.setProperty("--fs", v + "px"); call("settings.set", { path: "desktop.font_size", value: v }); setTimeout(onResize, 30); } } });
  sec.append(H3("START & WINDOW"), note("How ARMSTRONG opens. (How the start-up screen looks is in CUSTOMISATION.)"),
    el("div", { style: { height: "1em" } }), H3("OPEN-ANYWHERE HOTKEY"),
    note("Click the box and press a letter or number (used as Ctrl + Alt + that key) or a function key like F9 (used on its own). It opens ARMSTRONG from anywhere in Windows, or brings it to the front if it's already open; in the desktop app, pressing it again while ARMSTRONG is in front tucks it away. A tiny helper waits for the key (about 10-15 MB of RAM, no CPU) and starts when you sign in. A function key on its own stops working in other apps, so pick one you don't use. F12 can't be used: Windows keeps it for its debugging tools."),
    field("Key", cap), row(btn("SET HOTKEY", () => setHotkey()), btn("REMOVE", () => { cap.reset(); run(() => call("hotkey.clear"), "hk-status"); })), status("hk-status"),
    note("The hotkey opens:"),
    radios("open-with", [["desktop", "The desktop app"], ["terminal", "The terminal version"]], S.open_with === "terminal" ? "terminal" : "desktop",
      (v) => call("settings.set", { path: "open_with", value: v })),
    el("div", { style: { height: "1em" } }), H3("WINDOW POSITION"),
    note("Where ARMSTRONG opens. The size is worked out from the screen it's on, so it stays comfortable on a laptop or a 4K monitor. 'Normal' remembers wherever you last left the window."),
    radios("win-pos", [["normal", "Normal (where you last left it)"], ["top-left", "Top left"], ["top-right", "Top right"], ["bottom-left", "Bottom left"], ["bottom-right", "Bottom right"]],
      S.window.pos, (v) => { A.settings.window = Object.assign({}, A.settings.window, { pos: v }); call("settings.set", { path: "window.pos", value: v }); }),
    note("Size:"),
    radios("win-size", [["small", "Small"], ["medium", "Medium"], ["large", "Large"]], S.window.size, (v) => { A.settings.window = Object.assign({}, A.settings.window, { size: v }); call("settings.set", { path: "window.size", value: v }); }),
    row(btn("APPLY NOW", () => { placeWindow(); setStatus("win-status", A.settings.window.pos === "normal" ? "Saved. ARMSTRONG opens where you last left it." : "Done."); })), status("win-status"),
    el("div", { style: { height: "1em" } }), H3("DESKTOP APP"),
    check("Closing the window keeps ARMSTRONG running in the tray (click the tray icon to bring it back)", !!d.close_to_tray,
      (v) => { A.settings.desktop = Object.assign({}, A.settings.desktop, { close_to_tray: v }); call("settings.set", { path: "desktop.close_to_tray", value: v }); invoke("set_close_to_tray", { on: v }); }, "desk-tray"),
    check("Keep ARMSTRONG on top of other windows", !!d.on_top,
      (v) => { A.settings.desktop = Object.assign({}, A.settings.desktop, { on_top: v }); call("settings.set", { path: "desktop.on_top", value: v }); try { TAURI.window.getCurrentWindow().setAlwaysOnTop(v); } catch (e) { /* ignore */ } }, "desk-top"),
    field("Text size (10-28)", fs), note("Ctrl + and Ctrl - change it too (Ctrl 0 goes back to normal)."));
};

// ---------------------------------------------------------------- MUSIC
BUILD.music = (sec, S) => {
  const cider = el("div", { id: "mu-cider" }, el("div", { style: { height: "1em" } }), H3("HOW TO SET UP APPLE MUSIC"),
    note("You need: an Apple Music subscription and the Cider app (cider.sh, a small one-off purchase). Cider plays Apple Music on Windows and lets ARMSTRONG control it.\n\n1. Install Cider from cider.sh, open it and sign in with your Apple ID.\n2. In Cider open Settings (the cog) > Connectivity.\n3. Make sure 'WebSockets API' (or 'RPC') is switched on.\n4. Click 'Manage External Application Access to Cider', then 'Create new', name it ARMSTRONG and copy the token it shows.\n5. Paste the token in the box below and press TEST. You should see 'Connected'.\n6. Keep Cider open (it can be minimised) whenever you want ARMSTRONG to play music.\n\nLeave the port as 10767 unless you changed it in Cider."),
    field("Cider token", inp("cider-token", S._secrets.cider_token, { password: true, save: (x) => call("settings.set", { path: "cider_token", value: x.trim() }) })),
    field("Cider port", inp("cider-port", String(S.cider_port), { save: (x) => { if (/^\d+$/.test(x.trim())) call("settings.set", { path: "cider_port", value: parseInt(x, 10) }); } })),
    row(btn("TEST", () => { prov.set("cider", true); run(() => call("music.cider_test", {}, 60000), "cider-status"); })), status("cider-status"));
  const spot = el("div", { id: "mu-spotify" }, el("div", { style: { height: "1em" } }), H3("HOW TO SET UP SPOTIFY"),
    note("You need: Spotify Premium (Spotify only lets other apps control playback for Premium accounts) and about 3 minutes. You create a free 'app' on Spotify's developer site; it's just a key that lets ARMSTRONG talk to your account.\n\n1. Go to developer.spotify.com/dashboard and log in with your normal Spotify account.\n2. Accept the developer terms if asked, then click 'Create app'.\n3. App name: ARMSTRONG. Description: anything (e.g. 'my music').\n4. Redirect URI: type exactly  http://127.0.0.1:8888/callback  and click 'Add'.\n5. Under 'Which API/SDKs are you planning to use?' tick 'Web API'. Agree to the terms and click Save.\n6. On the app's page click 'Settings' and copy the Client ID (a long code of letters and numbers).\n7. Paste it below and press CONNECT. Your browser opens: click 'Agree'. You'll see 'Connected' here.\n8. Keep the Spotify app open on any device (PC or phone) when you want ARMSTRONG to play."),
    field("Client ID", inp("sp-client", S.spotify_client_id, { save: saver("spotify_client_id") })),
    row(btn("CONNECT", () => {
      const cid = $("#sp-client").value.trim();
      if (!cid) return setStatus("sp-status", "Paste your Client ID first.");
      prov.set("spotify", true); setStatus("sp-status", "Approve ARMSTRONG in the browser window that just opened...");
      run(() => call("music.spotify_connect", { client_id: cid }, 300000), "sp-status");
    }), btn("DISCONNECT", () => run(() => call("music.spotify_disconnect"), "sp-status"))), status("sp-status"));
  const pl = el("div", { id: "mu-pl" }, el("div", { style: { height: "1em" } }), row(btn("REFRESH PLAYLISTS", () => run(() => call("music.refresh_playlists", {}, 120000), "pl-status")),
    btn("SHOW THE MUSIC APP", () => run(() => call("music.show", { show: true }), "pl-status")), btn("HIDE IT", () => run(() => call("music.show", { show: false }), "pl-status"))), status("pl-status"));
  const shown = (p) => { cider.classList.toggle("hidden", p !== "cider"); spot.classList.toggle("hidden", p !== "spotify"); pl.classList.toggle("hidden", !["cider", "spotify"].includes(p)); };
  const prov = radios("mu-prov", [["none", "None"], ["cider", "Apple Music (through the Cider app)"], ["spotify", "Spotify"]], S.music_provider,
    (p) => { call("settings.set", { path: "music_provider", value: p }).then(marks); A.musicOn = p !== "none"; shown(p); });
  const oldSet = prov.set; prov.set = (k, quiet) => { oldSet(k, true); call("settings.set", { path: "music_provider", value: k }); A.musicOn = k !== "none"; shown(k); };
  sec.append(H3("MUSIC SERVICE"), note("Pick the one you use. Its step-by-step setup appears underneath."), prov,
    check("Keep the music app running in the background, out of sight (no big window)", S.music_background !== false, (v) => call("settings.set", { path: "music_background", value: v }), "mu-bg"),
    note("ARMSTRONG starts Cider or Spotify hidden when it opens, so music commands just work. 'music show' brings the window back if you want it, 'music hide' tucks it away again."),
    cider, spot, pl);
  shown(S.music_provider);
};

// ---------------------------------------------------------------- HOME DEVICES
BUILD.home = (sec, S) => {
  const ST = A.static;
  let kind = "dirigera";
  const hubs = list("hub-list"), devs = list("dev-list");
  const rename = inp("dev-rename", "", { placeholder: "new name for the selected device" });
  const help = el("div", { class: "note", id: "dev-help" });
  const a = inp("dev-a", ""), b = inp("dev-b", "", { password: true }), c = inp("dev-c", "");
  const la = el("label", { text: "Address" }), lb = el("label", { text: "Code" }), lc = el("label", { text: "Name" });
  const rowA = el("div", { class: "field" }, la, a), rowB = el("div", { class: "field" }, lb, b), rowC = el("div", { class: "field" }, lc, c);
  const findB = btn("FIND IT FOR ME", async () => {
    setStatus("dev-add-status", "Looking on your network...");
    const r = await run(() => call("home.find", { kind }, 60000));
    if (r) { if (r.address) a.value = r.address; setStatus("dev-add-status", r.message); }
  }, { id: "dev-findbtn" });
  const goB = btn("CONNECT & IMPORT", async () => {
    const r = await run(() => call("home.connect", { kind, a: a.value, b: b.value, c: c.value }, 300000), "dev-add-status");
    if (r && /^(Connected|Added)/.test(r)) { b.value = ""; homeOn.set(true, true); refresh(); }
  }, { id: "dev-go" });
  const kindChanged = (k) => {
    kind = k;
    const [la_, lb_, lc_, canFind, go, helptext] = ST.home_forms[k];
    la.textContent = la_; lb.textContent = lb_ || ""; lc.textContent = lc_ || "";
    rowB.classList.toggle("hidden", !lb_); rowC.classList.toggle("hidden", !lc_);
    b.type = k === "http" ? "text" : "password";
    findB.classList.toggle("hidden", !canFind); setLabel(goB, go); help.textContent = helptext;
    a.placeholder = ["applehome", "homeassistant"].includes(k) ? "http://homeassistant.local:8123" : "";
  };
  let state = { hubs: [], devices: [] };
  const refresh = async () => {
    state = await call("home.state");
    hubs.fill(state.hubs.map((h) => ({ h, label: `${h.name}   ${h.address}   (${state.devices.filter((d) => d.hub === h.id).length} devices)` })), "Nothing connected yet.");
    devs.fill(state.devices.map((d) => ({ d, label: `${d.name}   ${d.room || "-"}   (${d.type})${d.hidden ? "   button hidden" : ""}` })), "No devices yet.");
    marks();
  };
  const hub = () => { const it = hubs.selected(); if (!it) setStatus("hub-status", "Pick a connection first."); return it && it.h; };
  const dev = () => { const it = devs.selected(); return it && it.d; };
  const homeOn = check("Enable HOME access", S.home_enabled, (v) => call("settings.set", { path: "home_enabled", value: v }).then(marks), "home-on");
  sec.append(H3("HOME DEVICES"), note("Your hub, devices and keys stay on this computer (keys encrypted). Nothing is shared."), homeOn,
    el("div", { style: { height: "1em" } }), H3("CONNECTED"), hubs,
    row(btn("SYNC DEVICES", async () => { const h = hub(); if (!h) return; await run(() => call("home.sync", { hub_id: h.id }, 120000), "hub-status"); refresh(); }),
      btn("DISCONNECT", async () => { const h = hub(); if (!h) return; await run(() => call("home.remove_hub", { hub_id: h.id }), "hub-status"); refresh(); })), status("hub-status"),
    el("div", { style: { height: "1em" } }), H3("YOUR DEVICES"), note("Pick one to rename it, test it, or hide its dashboard button. Type 'home' for the full panel."), devs,
    row(rename, btn("RENAME", async () => { const d = dev(); if (d && rename.value.trim()) { await call("home.rename", { id: d.id, name: rename.value.trim() }); rename.value = ""; refresh(); } }),
      btn("TEST", () => { const d = dev(); if (d) run(() => call("home.control", { target: "id:" + d.id, state: d.type === "scene" ? "on" : "toggle" }, 60000), "dev-status"); }),
      btn("HIDE/SHOW BUTTON", async () => { const d = dev(); if (d) { await call("home.hide", { id: d.id, hidden: !d.hidden }); refresh(); } }),
      btn("REMOVE", async () => { const d = dev(); if (d) { await call("home.remove", { id: d.id }); refresh(); } })), status("dev-status"),
    el("div", { style: { height: "1em" } }), H3("CONNECT YOUR HOME"), note("What runs your home?"),
    radios("dev-kind", ST.home_kinds, "dirigera", kindChanged), help, rowA, rowB, rowC, row(findB, goB), status("dev-add-status"));
  kindChanged("dirigera");
  refresh();
};

// ---------------------------------------------------------------- WEB & SEARCH
BUILD.web = (sec, S) => {
  sec.append(H3("WEB & SEARCH"), note("'search <words>' shows an AI overview, then the top 5 results. Arrow keys + Enter open a page here; Esc goes back."),
    check("AI overview at the top of searches (uses your AI model)", S.web.overview, (v) => call("settings.set", { path: "web.overview", value: v }).then(marks), "web-ai"),
    el("div", { style: { height: "1em" } }), H3("PICTURES ON WEB PAGES"),
    radios("web-pics", [["ascii", "ASCII art in the theme colour"], ["color", "Full colour (blocks)"], ["off", "Off (just the description)"]], S.web.pictures,
      (v) => call("settings.set", { path: "web.pictures", value: v })),
    note("Searches go to DuckDuckGo. Pages are fetched by ARMSTRONG directly; nothing about you is sent anywhere else."));
};

// ---------------------------------------------------------------- AI MODEL
BUILD.model = (sec, S) => {
  const ST = A.static;
  const wanted = new Set(["chat", "tools"]);
  const comp = note("..."), needs = el("div", { class: "accent wrap", id: "ft-needs" }), rec = el("div", { class: "pre wrap", id: "ft-rec" });
  const cat = list("model-list"), inst = list("inst-list");
  const where = el("div", { class: "accent wrap", id: "models-where" }), stray = el("div", { class: "alert wrap hidden", id: "stray-note" });
  const strayB = btn("MOVE THEM HERE", async () => { if (!SS.strayDir) return; await run(() => call("models.stray_move", { src: SS.strayDir }, 3600000), "drive-status"); drives(); fillInstalled(); }, { id: "stray-btn", cls: "hidden" });
  const drv = list("drive-list");
  const folder = inp("models-folder", "", { placeholder: "e.g. E:\\Games\\AI   (or press BROWSE)" });
  const rename = inp("model-rename", "", { placeholder: "e.g. Big brain (empty = its real name)", max: 30 });
  const custom = inp("model-custom", "", { placeholder: "e.g. mistral-nemo" });
  let armed = null;
  const info = async () => {
    const r = await call("models.info", { wanted: [...wanted] }, 60000);
    comp.textContent = r.computer; needs.textContent = r.needs; rec.textContent = r.rec;
    cat.fill(r.catalog.map((m) => ({ m, label: m.label })));
    $("#model-current").textContent = `Current model: ${r.current}`;
  };
  const fillInstalled = async () => {
    inst.fill([], "Checking..."); setStatus("inst-status", "");
    const r = await call("models.installed", {}, 90000).catch((e) => ({ items: [], note: String(e) }));
    inst.fill(r.items.map((x) => ({ tag: x.tag, label: x.label })), r.note);
    if (r.problem) setStatus("inst-status", r.problem);
  };
  const drives = async () => {
    const r = await call("models.drives", {}, 60000);
    where.textContent = r.where;
    drv.fill(r.drives.map((d) => ({ root: d.root, label: d.label })));
    stray.textContent = r.stray; stray.classList.toggle("hidden", !r.stray); strayB.classList.toggle("hidden", !r.stray); SS.strayDir = r.stray_dir;
    armed = null;
  };
  const install = async (tag, template_from) => {
    setStatus("model-status", `${tag}: starting...`);
    const r = await run(() => call("models.install", { tag, template_from }, 24 * 3600000), "model-status");
    if (r) { info(); fillInstalled(); }
  };
  const move = async (args) => {
    const plan = await run(() => call("models.move_plan", args));
    if (!plan) return;
    if (!plan.ok) return setStatus("drive-status", plan.message);
    if (armed !== plan.target) { armed = plan.target; return setStatus("drive-status", plan.message); }
    armed = null;
    await run(() => call("models.move", { target: plan.target }, 24 * 3600000), "drive-status");
    drives(); fillInstalled();
  };
  // ARMSTRONG's own engine (llama.cpp, no Ollama): a small model for instant small talk + the 9B for everything else
  const bc = S.brain || {};
  const brainStatus = status("brain-status");
  const brainFolder = inp("brain-folder", "", { placeholder: "e.g. D:\\ARMSTRONG  (where llama.cpp and the models go, about 7 GB)" });
  const brainRefresh = async () => { try { const r = await call("brain.status", {}, 30000); brainStatus.textContent = r.text + (r.busy ? "\n(setting up now: the progress also shows in the chat)" : ""); } catch (e) { /* engine busy */ } };
  const brainBtn = (label, fn) => btn(label, async () => { await fn(); brainRefresh(); });
  sec.append(H3("YOUR COMPUTER"), comp, el("div", { style: { height: "1em" } }),
    H3("ARMSTRONG'S OWN ENGINE (FASTEST, NO OLLAMA)"),
    note("Runs the AI with llama.cpp directly, like PewDiePie's Ajax: a small model answers greetings and small talk almost instantly, and a 9B model does everything else (music, home, mail, the web, code). Both stay loaded, so replies start straight away. The first SET UP downloads about 7 GB (less if Ollama already has the models). Everything runs on this PC and only this PC can talk to it."),
    brainStatus, progressBar("brain-prog"),
    row(brainBtn("SET UP", () => call("brain.setup", { update: false })),
      brainBtn("USE IT", () => run(() => call("brain.use", { engine: "native" }), "brain-status")),
      brainBtn("USE OLLAMA", () => run(() => call("brain.use", { engine: "ollama" }), "brain-status")),
      brainBtn("UNLOAD", () => run(() => call("brain.unload", {}), "brain-status")),
      brainBtn("UPDATE THE ENGINE", () => call("brain.setup", { update: true }))),
    field("Engine folder", brainFolder),
    row(btn("BROWSE...", async () => { const p = await pickFolder("Choose where ARMSTRONG keeps its engine and models"); if (p) brainFolder.value = p; }),
      brainBtn("KEEP THE ENGINE'S FILES HERE", () => brainFolder.value.trim() ? run(() => call("brain.move", { folder: brainFolder.value.trim() }), "brain-status") : setStatus("brain-status", "Type or BROWSE to a folder first, e.g. D:\\ARMSTRONG"))),
    check("Quick replies from the small model (greetings, thanks, small talk)", bc.quick_replies !== false, (v) => call("brain.set", { name: "quick_replies", value: v }), "brain-quick"),
    check("Speed boost: the main model guesses ahead when its file supports it", bc.speedup !== false, (v) => call("brain.set", { name: "speedup", value: v }), "brain-speed"),
    note("UNLOAD frees the graphics memory (for a game); the models load again with your next message. The main model also unloads by itself after the keep-alive time when you chose 'While gaming' in setup. Everything below is for Ollama, which ARMSTRONG uses when its own engine is off."),
    el("div", { style: { height: "1em" } }), H3("WHAT SHOULD YOUR ASSISTANT DO?"),
    ...ST.features.map(([k, label]) => check(label, wanted.has(k), (v) => { v ? wanted.add(k) : wanted.delete(k); info(); }, "ft-" + k)),
    needs, el("div", { style: { height: "1em" } }), H3("(i) RECOMMENDED FOR HOW YOU'LL USE IT"), rec,
    el("div", { style: { height: "1em" } }), H3("MODELS"), note("[+] runs well here   [~] runs, but slowly (on the CPU)   [x] too big for this computer"), cat,
    btn("INSTALL & USE SELECTED", () => { const it = cat.selected(); if (!it) return setStatus("model-status", "Pick a model in the list first."); install(it.m.tag, it.m.template_from); }),
    status("model-status"), progressBar("model-prog"),
    el("div", { style: { height: "1em" } }), H3("ALREADY INSTALLED"), inst,
    btn("USE SELECTED", async () => { const it = inst.selected(); if (!it || !it.tag) return setStatus("inst-status", inst.items.length ? "Pick a model in the list first." : "Nothing to pick yet."); await run(() => call("models.use", { tag: it.tag }), "inst-status"); fillInstalled(); info(); }),
    status("inst-status"), field("Rename selected to", rename),
    btn("RENAME", async () => { const it = inst.selected(); if (!it || !it.tag) return setStatus("inst-status", "Pick a model in the list first."); await run(() => call("models.rename", { tag: it.tag, name: rename.value }), "inst-status"); rename.value = ""; fillInstalled(); }),
    el("div", { style: { height: "1em" } }), H3("WHERE AI MODELS ARE KEPT"), where, stray, strayB,
    note("Models are big (0.4-6 GB each). If a drive is getting full, pick another one: models you already have are moved there too (one file at a time, so a nearly full drive is fine), and new downloads go there from now on."),
    drv, row(btn("KEEP AI MODELS ON THIS DRIVE", () => { const it = drv.selected(); if (!it) return setStatus("drive-status", "Pick a drive in the list first."); move({ root: it.root }); })),
    note("Or pick an exact spot on your PC (an 'AI models' folder is made inside it if it already has other files):"),
    field("Folder", folder),
    row(btn("BROWSE...", async () => { const p = await pickFolder("Choose where ARMSTRONG keeps AI models"); if (p) { folder.value = p; setStatus("drive-status", `Picked ${p}. Press KEEP AI MODELS IN THIS FOLDER to move them there.`); } }),
      btn("KEEP AI MODELS IN THIS FOLDER", () => move({ folder: folder.value }))),
    status("drive-status"), progressBar("drive-prog"),
    el("div", { style: { height: "1em" } }), H3("ANY OTHER MODEL"), note("Any name from ollama.com/library, or hf.co/<user>/<repo> for Hugging Face."),
    row(custom, btn("INSTALL & USE", () => { if (custom.value.trim()) install(custom.value.trim(), null); })),
    el("div", { class: "note", id: "model-current", text: `Current model: ${S.model || "none"}` }),
    el("div", { style: { height: "1em" } }), H3("PERSONALITY"),
    radios("ai-tone", [["match", "Match my mood (formal when I'm formal, playful when I'm weird)"], ["formal", "Always calm and formal"]], S.tone || "match", (v) => call("settings.set", { path: "tone", value: v })),
    el("div", { style: { height: "1em" } }), H3("SPEED"),
    check("Load the AI when ARMSTRONG starts (the first reply doesn't wait)", S.warm_up !== false, (v) => call("settings.set", { path: "warm_up", value: v }), "ai-warm"),
    check("Think before answering (smarter on hard questions, but much slower)", !!S.think, (v) => call("settings.set", { path: "think", value: v }), "ai-think"),
    note("Replies are fastest with a model marked [+] for this computer. The first message after a few idle minutes reloads the AI, which takes a few seconds."));
  info(); fillInstalled(); drives(); brainRefresh();
};

// ---------------------------------------------------------------- MEMORY
BUILD.memory = (sec, S) => {
  const l = list("mem-list", (it) => { pick = it.id; text.value = it.text; text.focus(); setStatus("mem-status", "Edit it and press SAVE CHANGE, or press DELETE."); });
  const text = inp("mem-text", "", { placeholder: "e.g. My sister is called Amy", max: A.static.memory_max, enter: () => add() });
  const count = el("div", { class: "note", id: "mem-count" });
  let pick = null, wipeArmed = false;
  const show = async () => {
    const r = await call("memory.info");
    l.fill(r.items.map((it, i) => ({ id: it.id, text: it.text, label: `${pad(i + 1, 3)}. ${it.text}${it.you ? "" : "  (noted by ARMSTRONG)"}` })));
    count.textContent = r.count; pick = null; wipeArmed = false;
    return r;
  };
  const add = async () => { if (!text.value.trim()) return setStatus("mem-status", "Type something to remember first."); const m = await call("memory.add", { text: text.value }); text.value = ""; await show(); setStatus("mem-status", m); };
  show().then((r) => {
    const ms = r.settings;
    sec.append(H3("MEMORY"),
      note("ARMSTRONG can remember things about you between chats: your preferences, people in your life, plans. Memories stay on this computer only, in your private ARMSTRONG folder" + (A.static.encrypted ? ", encrypted with your Windows login." : ".") + " They're never uploaded or put in the app's files."),
      note("Tell him with 'remember ...' (works with every AI model). Bigger models can also notice things themselves and say '(remembered: ...)' when they do. Type 'memories' to see the list and 'forget ...' to delete one."),
      check("Use memory", ms.enabled, (v) => call("settings.set", { path: "memory.enabled", value: v }).then(marks), "mem-on"),
      check("Let the AI save memories by itself", ms.auto, (v) => call("settings.set", { path: "memory.auto", value: v }), "mem-auto"),
      note("(Never on Featherweight: tiny models save junk. 'remember ...' still works there.)"),
      check("Smart recall: find memories by meaning", ms.smart, (v) => call("settings.set", { path: "memory.smart", value: v }), "mem-smart"),
      note("Smart recall needs a small helper model (nomic-embed-text, about 270 MB, downloaded once). Without it, memory still works by matching words. It uses almost no RAM: it only runs for a moment when you send a message."),
      row(btn("DOWNLOAD SMART RECALL", () => { setStatus("mem-smart-status", "Starting download..."); run(async () => { const m = await call("memory.smart_get", {}, 3600000); if (/smart recall is on/.test(m)) { const c = $("#mem-smart"); c && c.set(true, true); } return m; }, "mem-smart-status"); })),
      status("mem-smart-status"),
      el("div", { style: { height: "1em" } }), H3("WHAT I REMEMBER"), count, l,
      note("Pick a memory to edit or delete it. Type in the box and press ADD to make a new one."), field("Memory", text),
      row(btn("ADD", () => add()),
        btn("SAVE CHANGE", async () => { if (!pick) return setStatus("mem-status", "Pick a memory from the list first."); await call("memory.update", { id: pick, text: text.value }); text.value = ""; await show(); setStatus("mem-status", "Saved."); }),
        btn("DELETE", async () => { if (!pick) return setStatus("mem-status", "Pick a memory from the list first."); await call("memory.remove", { id: pick }); text.value = ""; await show(); setStatus("mem-status", "Deleted."); }),
        btn("FORGET EVERYTHING", async () => { if (!wipeArmed) { wipeArmed = true; return setStatus("mem-status", "This deletes every memory and can't be undone. Press FORGET EVERYTHING again to confirm."); } await call("memory.clear"); await show(); setStatus("mem-status", "Everything forgotten."); })),
      status("mem-status"));
  });
};

// ---------------------------------------------------------------- MAIL & GAMES
BUILD.mail = (sec, S) => {
  const accts = list("acct-list");
  const helpT = el("div", { class: "title", id: "mail-help-title" }), helpB = el("div", { class: "note", id: "mail-help" });
  const addr = inp("mail-addr", ""), pass = inp("mail-pass", "", { password: true }), server = inp("mail-server", "", { placeholder: "filled in for you" });
  let ht = null;
  const showHelp = () => call("mail.help", { address: addr.value.trim() }).then(([t, b]) => { helpT.textContent = t; helpB.textContent = b; });
  addr.addEventListener("input", () => { clearTimeout(ht); ht = setTimeout(showHelp, 250); });
  const nickList = el("pre", { class: "dim", id: "nick-list" });
  const nickShort = inp("nick-short", "", { placeholder: "e.g. mw2", max: 20 }), nickGame = inp("nick-game", "", { placeholder: "part of the game's name" });
  const fillAccts = async () => { const r = await call("mail.state"); accts.fill(r.accounts.map((a) => ({ a, label: `${a.address}   (${a.server})` })), "No accounts yet."); marks(); };
  const fillNicks = async () => { const n = await call("steam.nicknames"); nickList.textContent = n.map(([k, v]) => `  ${k}  ->  ${v}`).join("\n") || "  (no nicknames yet)"; };
  const sel = () => { const it = accts.selected(); return it && it.a; };
  const mailOn = check("Enable mail", !!S.mail_enabled, (v) => call("settings.set", { path: "mail_enabled", value: v }).then(marks), "mail-on");
  sec.append(H3("EMAIL ACCOUNTS (READ-ONLY)"),
    note("Type 'mailbox' to read them all in one place. ARMSTRONG never changes, moves or deletes mail.\nGmail, iCloud and Yahoo need an 'app password' from your account's security page (not your normal password). Outlook.com / Hotmail can't be added: Microsoft switched off app passwords for other apps."),
    mailOn, accts,
    row(btn("TEST SELECTED", () => { const a = sel(); if (a) run(() => call("mail.test", { id: a.id }, 60000), "acct-status"); }),
      btn("REMOVE SELECTED", async () => { const a = sel(); if (a) { await run(() => call("mail.remove", { id: a.id }), "acct-status"); fillAccts(); } })), status("acct-status"),
    el("div", { style: { height: "1em" } }), helpT, helpB,
    field("Email address", addr), field("App password", pass), field("IMAP server (auto)", server),
    row(btn("ADD & TEST", async () => {
      setStatus("mail-status", "Signing in...");
      const r = await run(() => call("mail.add", { address: addr.value, password: pass.value, server: server.value }, 90000));
      if (!r) return;
      if (r.server) server.value = r.server;
      setStatus("mail-status", r.message);
      if (r.ok) { addr.value = ""; pass.value = ""; server.value = ""; mailOn.set(true, true); fillAccts(); showHelp(); }
    })), status("mail-status"),
    el("div", { style: { height: "1em" } }), H3("STEAM GAMES"),
    note("Nothing to set up: if Steam is installed, press FIND GAMES. Games on other drives are found too. Then type 'games' or 'play game <name>'. Only if nothing is found, type your Steam folder (e.g. C:\\Program Files (x86)\\Steam)."),
    field("Steam folder (auto)", inp("steam-path", S.steam_path || "", { placeholder: "found automatically", save: saver("steam_path") })),
    row(btn("FIND GAMES", () => run(() => call("steam.find_games", {}, 60000), "steam-status"))), status("steam-status"),
    note("Short names work automatically: initials and numbers, like mw2, gta5, cs2, rdr2, bg3. For anything else, give a game your own nickname here or with 'game nick <short> <game>'."),
    field("Nickname", nickShort), field("Game", nickGame),
    row(btn("ADD NICKNAME", async () => { const r = await run(() => call("steam.nick_add", { short: nickShort.value, game: nickGame.value })); if (!r) return; setStatus("nick-status", r.message); if (r.ok) { nickShort.value = ""; nickGame.value = ""; fillNicks(); } })),
    status("nick-status"), nickList,
    el("div", { style: { height: "1em" } }), H3("PICTURES"), note("Optional: a local Stable Diffusion web UI started with --api."),
    field("Server address", inp("img-url", S.imagegen.url, { save: saver("imagegen.url") })));
  fillAccts(); fillNicks(); showHelp();
};

// ---------------------------------------------------------------- UPDATES (ARMSTRONG itself, and the desktop app)
BUILD.updates = (sec, S) => {
  sec.append(H3("UPDATES"), note(`You have ARMSTRONG ${A.version} with the desktop app ${A.desktopVersion}. Updates only replace the program, never your settings.`),
    note("How it works: whoever publishes ARMSTRONG puts the update files online (an update zip and latest.json, made with tools/make_release.py). Paste the address of latest.json below; ARMSTRONG checks it when it starts, checks the download's fingerprint (SHA-256) and swaps in the new version. GitHub Releases works well: https://github.com/<you>/<repo>/releases/latest/download/latest.json"),
    field("Update address", inp("up-url", S.updates.channel_url || "", { placeholder: "https://.../latest.json (blank = the one ARMSTRONG came with)", save: saver("updates.channel_url") })),
    check("Check for updates when ARMSTRONG starts", S.updates.check_on_start, (v) => call("settings.set", { path: "updates.check_on_start", value: v }), "up-auto"),
    row(btn("UPDATE NOW", () => run(() => call("updates.install", {}, 600000))), btn("GO BACK A VERSION", () => run(() => call("updates.rollback", {}, 60000))), btn("CHECK ONLY", () => run(() => call("updates.check", {}, 60000), "up-status"))),
    note("UPDATE NOW checks for a newer version, installs it and restarts ARMSTRONG. Your settings are kept."), status("up-status"),
    el("div", { style: { height: "1em" } }), H3("THE DESKTOP APP"),
    note("The desktop app (this window) updates separately from ARMSTRONG's engine, from the same update address."),
    row(btn("CHECK FOR A NEWER DESKTOP APP", () => run(async () => (await call("desktop.check", { current: A.desktopVersion }, 60000)).message, "desk-status")),
      btn("UPDATE THE DESKTOP APP", async () => {
        setStatus("desk-status", "Checking...");
        const r = await run(() => call("desktop.update", { current: A.desktopVersion }, 900000), "desk-status");
        if (r && r.ok) { setStatus("desk-status", r.message + " Restarting..."); setTimeout(() => invoke("relaunch", { exe: r.exe }), 1200); }
      })), status("desk-status"));
};

// ---------------------------------------------------------------- HELP
BUILD.help = (sec) => {
  sec.append(H3("COMMANDS"), note("Only the first word counts and capitals don't matter. Anything else is sent to the AI."), el("pre", { class: "helpbox", html: A.static.help_html }));
};
