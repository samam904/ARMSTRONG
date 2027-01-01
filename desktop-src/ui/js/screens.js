"use strict";
/* ARMSTRONG desktop: full screens (web viewer, mailbox, home panel) and pop-ups (link list, colour picker, key capture). */

// ---------------------------------------------------------------- overlays stack: the top one gets the keys
A.overlays = [];
function pushOverlay(o) { A.overlays.push(o); A.overlay = o; }
function popOverlay(o) {
  const i = A.overlays.lastIndexOf(o);
  if (i >= 0) A.overlays.splice(i, 1);
  A.overlay = A.overlays[A.overlays.length - 1] || null;
}
const screenStack = [];
function openScreen(node, key, onclose) {
  const s = $("#screen");
  if (screenStack.length) screenStack[screenStack.length - 1].node.remove();
  const entry = { node, key, onclose };
  screenStack.push(entry);
  s.append(node); s.classList.add("on");
  entry.ov = { key };
  pushOverlay(entry.ov);
  return entry;
}
function closeScreen(entry) {
  const i = screenStack.indexOf(entry);
  if (i < 0) return;
  screenStack.splice(i, 1);
  entry.node.remove();
  popOverlay(entry.ov);
  entry.onclose && entry.onclose();
  const s = $("#screen");
  if (screenStack.length) s.append(screenStack[screenStack.length - 1].node);
  else { s.classList.remove("on"); $("#prompt").focus(); }
}
function netloc(u) { try { return new URL(u).host; } catch (e) { return u; } }

// ====================================================================== web: search + AI overview + page viewer
function openWeb({ query = null, url = null }) {
  const W = { results: [], stack: [], gen: 0, pgen: 0, links: [], page: null, ai: "", hi: 0, mode: "over" };
  const q = el("input", { id: "wb-q", placeholder: "search the web, or type an address" });
  const status = el("span", { class: "st", id: "wb-status" });
  const aiBox = el("div", { id: "wb-ai", class: "wrap" });
  const results = el("div", { id: "wb-results", tabindex: "0" });
  const over = el("div", { class: "sbody", id: "wb-over", tabindex: "0" }, el("div", { class: "title", text: "AI OVERVIEW" }), aiBox,
    el("div", { style: { height: "1em" } }), el("div", { class: "title", text: "TOP RESULTS" }), results);
  const text = el("div", { id: "wb-text", class: "pre" });
  const pageBox = el("div", { class: "sbody hidden", id: "wb-page", tabindex: "0" }, text);
  const keys = el("div", { class: "skeys" });
  const node = el("div", { style: { display: "flex", flexDirection: "column", height: "100%", width: "100%" } },
    el("div", { class: "sbar" }, btn("< BACK", () => back(), { id: "wb-back" }), q, status, btn("OPEN OUTSIDE", () => outside())), over, pageBox, keys);
  const entry = openScreen(node, key, () => call("web.cancel").catch(() => {}));
  const setStatus = (t) => { status.textContent = t; };
  const show = (which) => {
    W.mode = which;
    over.classList.toggle("hidden", which !== "over"); pageBox.classList.toggle("hidden", which !== "page");
    keys.textContent = which === "over" ? "up/down choose   enter open   click [1] for a source   / new search   esc back"
      : "up/down/pgup/pgdn scroll   L list links   O open outside   esc/backspace back";
  };
  const note = (t) => { W.ai = ""; aiBox.innerHTML = `<span class="dim">${esc(t)}</span>`; };
  const paintAi = () => {
    aiBox.innerHTML = esc(W.ai).replace(/\[(\d)\]/g, (m, n) => (+n >= 1 && +n <= W.results.length ? `<span class="lnk accent" style="font-weight:bold" data-result="${+n - 1}">${m}</span>` : m));
  };
  const paintResults = () => {
    results.innerHTML = "";
    W.results.forEach((r, i) => {
      const o = el("div", { class: "opt" + (i === W.hi ? " on" : "") },
        el("div", { class: "accent", style: { fontWeight: "bold" }, text: `${i + 1}. ${r.title}` }),
        el("div", { style: { color: "var(--muted)" }, text: "   " + netloc(r.url) }),
        el("div", { text: "   " + (r.snippet || "").slice(0, 240) }));
      o.addEventListener("click", () => openResult(i));
      results.append(o);
      if (i < W.results.length - 1) results.append(el("div", { class: "sep", text: "─".repeat(200) }));
    });
  };
  const search = async (qq) => {
    q.value = qq; W.stack = []; W.results = []; W.hi = 0; paintResults(); note("Searching..."); setStatus("searching..."); show("over"); results.focus();
    let r;
    try { r = await call("web.search", { q: qq }, 60000); } catch (e) { note(`The search didn't work: ${e}`); setStatus(""); return; }
    W.gen = r.gen; W.results = r.results || []; paintResults();
    if (!W.results.length) note("No results.");
    setStatus(`${W.results.length} results`);
  };
  const openResult = (i) => { if (i >= 0 && i < W.results.length) { W.stack = []; openPage(W.results[i].url); } };
  const openPage = async (u, push = true) => {
    if (push) W.stack.push(u);
    show("page"); setStatus("loading " + netloc(u)); text.innerHTML = `<span class="dim">Loading...</span>`; pageBox.focus();
    let p;
    try { p = await call("web.page", { url: u, cols: Math.max(48, cells(pageBox.clientWidth)) }, 90000); }
    catch (e) { text.innerHTML = `<span class="alert">Couldn't open that page: ${esc(String(e))}</span>`; setStatus(""); return; }
    W.pgen = p.gen; W.page = p; W.links = p.links || [];
    setStatus((p.title || netloc(p.url)).slice(0, 48));
    paintPage(p.html);
    pageBox.scrollTop = 0;
  };
  const paintPage = (html) => {
    const p = W.page;
    text.innerHTML = (p.title ? `<span class="accent" style="font-weight:bold">${esc(p.title)}</span>\n` : "") + `<span class="dim">${esc(p.url)}</span>\n\n` + html;
  };
  const onAi = (d) => {
    if (!screenStack.includes(entry) || d.gen !== W.gen) return;
    if (d.note) note(d.note); else { W.ai += d.text; paintAi(); }
  };
  const onPage = (d) => { if (screenStack.includes(entry) && W.page && d.gen === W.pgen) { W.links = d.links || W.links; paintPage(d.html); } };
  on("web.ai", onAi); on("web.page", onPage);
  const follow = (i) => { const l = W.links[i]; if (l && /^https?:\/\//.test(l[0])) openPage(l[0]); };
  node.addEventListener("click", (e) => {
    const r = e.target.closest("[data-result]"); if (r) return openResult(+r.dataset.result);
    const c = e.target.closest("[data-click]");
    if (c) { e.stopPropagation(); const m = c.dataset.click.match(/follow\((\d+)\)/); if (m) follow(+m[1]); else { const u = c.dataset.click.match(/open_url\('(.*)'\)/); if (u) openPage(u[1]); } }
  }, true);
  function back() {
    if (W.mode === "page") {
      W.pgen++;
      if (W.stack.length > 1) { W.stack.pop(); return openPage(W.stack[W.stack.length - 1], false); }
      W.stack = [];
      if (W.results.length || query) { show("over"); setStatus(`${W.results.length} results`); results.focus(); return; }
    }
    W.gen++;
    closeScreen(entry);
  }
  function outside() {
    if (W.mode === "page" && W.page) call("app.open_external", { url: W.page.url });
    else if (W.results[W.hi]) call("app.open_external", { url: W.results[W.hi].url });
  }
  function linksPicker() {
    if (W.mode !== "page" || !W.links.length) return;
    const l = list("lp-list", null, (it) => { popOverlay(ov); closeOverlayOnly(); follow(it.i); });
    l.fill(W.links.map(([u, label], i) => ({ label: `${(label || u).slice(0, 70)}   ${netloc(u)}`, i })));
    const box = el("div", { class: "panel", style: { width: "80%", height: "70%", display: "flex", flexDirection: "column" } },
      el("div", { class: "title", text: "LINKS ON THIS PAGE  (enter opens, esc closes)" }), l);
    l.style.maxHeight = "none"; l.style.flex = "1";
    const m = $("#modal"); m.innerHTML = ""; m.append(box); m.classList.add("on");
    const ov = { key: (e) => { if (e.key === "Escape") { e.preventDefault(); popOverlay(ov); closeOverlayOnly(); } else return false; } };
    pushOverlay(ov);
    l.focus(); l.select(0);
  }
  function key(e) {
    const inQ = document.activeElement === q;
    if (inQ) {
      if (e.key === "Enter") { e.preventDefault(); const v = q.value.trim(); if (!v) return; call("web.normalize", { text: v }).then((u) => (u.includes("duckduckgo.com/html") ? search(v) : (W.stack = [], openPage(u)))); return; }
      if (e.key === "Escape") { e.preventDefault(); (W.mode === "page" ? pageBox : results).focus(); return; }
      return false;
    }
    if (e.key === "Escape" || e.key === "Backspace" || (e.altKey && e.key === "ArrowLeft")) { e.preventDefault(); return back(); }
    if (e.key === "/") { e.preventDefault(); q.focus(); q.select(); return; }
    if (e.key === "o" || e.key === "O") { e.preventDefault(); return outside(); }
    if ((e.key === "l" || e.key === "L") && W.mode === "page") { e.preventDefault(); return linksPicker(); }
    if (W.mode === "over") {
      if (e.key === "ArrowDown") { e.preventDefault(); W.hi = Math.min(W.results.length - 1, W.hi + 1); paintResults(); results.children[W.hi * 2] && results.children[W.hi * 2].scrollIntoView({ block: "nearest" }); return; }
      if (e.key === "ArrowUp") { e.preventDefault(); W.hi = Math.max(0, W.hi - 1); paintResults(); results.children[W.hi * 2] && results.children[W.hi * 2].scrollIntoView({ block: "nearest" }); return; }
      if (e.key === "Enter") { e.preventDefault(); return openResult(W.hi); }
    } else {
      const step = e.key === "ArrowDown" ? A.lh : e.key === "ArrowUp" ? -A.lh : e.key === "PageDown" ? pageBox.clientHeight - A.lh * 2 : e.key === "PageUp" ? -(pageBox.clientHeight - A.lh * 2) : 0;
      if (step) { e.preventDefault(); pageBox.scrollTop += step; return; }
    }
    return false;
  }
  show("over");
  if (query) search(query); else if (url) openPage(url);
}
function closeOverlayOnly() { const m = $("#modal"); m.classList.remove("on", "top-right"); m.innerHTML = ""; }

// ====================================================================== mailbox (read-only)
function openMailbox() {
  const MB = { msgs: [], open: null, q: "", gen: 0, rgen: 0, loading: false, done: false, hi: 0, links: [], multi: false, accounts: 0 };
  const q = el("input", { id: "mb-q", placeholder: "search all accounts  ( / )" });
  const status = el("span", { class: "st", id: "mb-status" });
  const lst = el("div", { id: "mb-list", tabindex: "0" });
  const head = el("div", { class: "pre wrap", id: "mb-head" }), body = el("div", { class: "pre wrap", id: "mb-text" });
  const reader = el("div", { id: "mb-read", tabindex: "0" }, head, body);
  const wrap = el("div", { class: "mb-wrap" }, lst, reader);
  const keys = el("div", { class: "skeys" });
  const node = el("div", { style: { display: "flex", flexDirection: "column", height: "100%", width: "100%" } },
    el("div", { class: "sbar" }, btn("< BACK", () => back()), el("span", { class: "title", text: "MAILBOX" }), q, status, btn("REFRESH", () => load())), wrap, keys);
  const entry = openScreen(node, key);
  const reading = () => wrap.classList.contains("reading");
  const paintKeys = () => { keys.textContent = reading() ? "enter read   right/tab scroll email   left list   S save files   / search   R refresh   esc close"
    : "up/down choose   enter read   / search   R refresh   esc back   (read-only: your mail is never changed)"; };
  const row = (m) => {
    const o = el("div", { class: "opt" + (MB.msgs.indexOf(m) === MB.hi ? " on" : ""), "data-key": m.key });
    const unread = m.unread;
    o.innerHTML = `<span class="accent" style="font-weight:bold">${unread ? "* " : "  "}</span><span style="color:${unread ? "var(--ac)" : "var(--fg)"};${unread ? "font-weight:bold" : ""}">${esc((m.from || "").slice(0, 28).padEnd(29))}</span><span class="dim">${esc(m.date_short || "")}</span>\n  <span style="color:${unread ? "var(--fg)" : (MB.open && m.key !== MB.open ? "var(--dim)" : "var(--fg)")}">${esc(m.subject || "")}</span>${MB.multi ? `\n  <span class="dim">${esc(m.account || "")}</span>` : ""}`;
    o.addEventListener("click", () => { MB.hi = MB.msgs.indexOf(m); paint(); openMail(m.key); });
    return o;
  };
  const paint = () => {
    lst.innerHTML = "";
    if (!MB.msgs.length) lst.append(el("div", { class: "opt head dim", text: MB.q ? "No emails match." : "Your inbox is empty." }));
    MB.msgs.forEach((m, i) => { lst.append(row(m)); if (i < MB.msgs.length - 1) lst.append(el("div", { class: "sep", text: "─".repeat(200) })); });
    const cur = lst.querySelector(".opt.on"); cur && cur.scrollIntoView({ block: "nearest" });
  };
  async function load(more = false) {
    if (MB.loading || (more && MB.done)) return;
    MB.loading = true;
    if (!more) { MB.gen++; MB.done = false; }
    const gen = MB.gen;
    const before = {};
    if (more) for (const m of MB.msgs) { const [aid, uid] = m.key.split(":"); before[aid] = Math.min(+uid, before[aid] || 1e12); }
    status.textContent = MB.q && !more ? `searching for '${MB.q}'...` : more ? "loading older mail..." : "loading...";
    let r;
    try { r = await call("mail.gather", { count: 40, before: more ? before : null, search: MB.q || null }, 90000); }
    catch (e) { r = { msgs: [], errors: [String(e)], multi: false, accounts: 0 }; }
    MB.loading = false;
    if (gen !== MB.gen) return;
    if (more && !r.msgs.length) MB.done = true;
    MB.msgs = more ? MB.msgs.concat(r.msgs) : r.msgs; MB.multi = r.multi; MB.accounts = r.accounts;
    if (!more) MB.hi = 0;
    paint();
    const what = MB.q ? `${MB.msgs.length} results for '${MB.q}'` : `${MB.msgs.length} emails` + (r.multi ? ` from ${r.accounts} accounts` : "");
    status.textContent = what + (r.errors && r.errors.length ? "   ! " + r.errors.join("; ") : "");
  }
  async function openMail(k) {
    MB.rgen++; const gen = MB.rgen; MB.open = k;
    wrap.classList.add("reading"); paintKeys();
    const m = MB.msgs.find((x) => x.key === k);
    head.innerHTML = `<span class="accent" style="font-weight:bold">${esc(m ? m.subject : "")}</span>`;
    body.innerHTML = `<span class="dim">Opening...</span>`; reader.scrollTop = 0;
    let e;
    try { e = await call("mail.read", { key: k, cols: Math.max(40, cells(reader.clientWidth || 600)) }, 90000); }
    catch (ex) { if (gen === MB.rgen) body.innerHTML = `<span class="alert">Couldn't open this email: ${esc(String(ex))}</span>`; return; }
    if (gen !== MB.rgen) return;
    MB.links = e.links || [];
    let h = `<span class="accent" style="font-weight:bold">${esc(e.subject || "")}</span>\n\n`;
    for (const [label, val] of [["From", e.from], ["To", e.to], ["Cc", e.cc], ["Date", e.date], ["Account", e.multi ? e.account : ""]])
      if (val) h += `<span class="dim">${esc((label + ":").padEnd(9))}</span>${esc(val)}\n`;
    if (e.attachments && e.attachments.length) h += `<span class="dim">${"Files:".padEnd(9)}</span><span class="accent">${esc(e.attachments.map((a) => `${a.name} (${Math.max(1, Math.floor(a.size / 1024))} KB)`).join(", "))}</span><span class="dim">   press S to save them to Downloads</span>\n`;
    h += `<span class="dim">${"─".repeat(40)}</span>`;
    head.innerHTML = h;
    body.innerHTML = e.body_html;
    if (m) { m.unread = false; paint(); }
  }
  node.addEventListener("click", (e) => {
    const c = e.target.closest("[data-click]"); if (!c) return;
    e.stopPropagation();
    const mm = c.dataset.click.match(/follow\((\d+)\)/);
    if (mm && MB.links[+mm[1]]) openWeb({ url: MB.links[+mm[1]][0] });
  }, true);
  function back() {
    if (document.activeElement === q) return lst.focus();
    if (reading()) { wrap.classList.remove("reading"); MB.open = null; paintKeys(); paint(); return lst.focus(); }
    if (MB.q) { MB.q = ""; q.value = ""; return load(); }
    closeScreen(entry);
  }
  function key(e) {
    if (document.activeElement === q) {
      if (e.key === "Enter") { e.preventDefault(); MB.q = q.value.trim(); wrap.classList.remove("reading"); MB.open = null; paintKeys(); lst.focus(); load(); return; }
      if (e.key === "Escape" || e.key === "Tab") { e.preventDefault(); lst.focus(); return; }
      return false;
    }
    if (e.key === "Escape") { e.preventDefault(); return back(); }
    if (e.key === "/") { e.preventDefault(); return q.focus(); }
    if (e.key === "r" || e.key === "R") { e.preventDefault(); return load(); }
    if (e.key === "s" || e.key === "S") {
      e.preventDefault(); if (!MB.open) return;
      status.textContent = "saving attachments...";
      call("mail.save_attachments", { key: MB.open }, 120000).then((m) => { status.textContent = m; }).catch((x) => { status.textContent = `Couldn't save: ${x}`; });
      return;
    }
    if (e.key === "ArrowRight" || (e.key === "Tab" && !e.shiftKey)) { if (reading()) { e.preventDefault(); reader.focus(); } return; }
    if (e.key === "ArrowLeft") { e.preventDefault(); return lst.focus(); }
    if (document.activeElement === reader) {
      const step = e.key === "ArrowDown" ? A.lh : e.key === "ArrowUp" ? -A.lh : e.key === "PageDown" ? reader.clientHeight - 2 * A.lh : e.key === "PageUp" ? -(reader.clientHeight - 2 * A.lh) : 0;
      if (step) { e.preventDefault(); reader.scrollTop += step; }
      return;
    }
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      MB.hi = Math.max(0, Math.min(MB.msgs.length - 1, MB.hi + (e.key === "ArrowDown" ? 1 : -1)));
      paint();
      if (MB.hi === MB.msgs.length - 1 && MB.msgs.length >= 40) load(true);
      return;
    }
    if (e.key === "Enter" && MB.msgs[MB.hi]) { e.preventDefault(); return openMail(MB.msgs[MB.hi].key); }
    return false;
  }
  paintKeys(); lst.focus(); load();
}

// ====================================================================== the HOME panel
function openHome() {
  const H = { devs: [], st: {}, hi: null, pending: {}, debounce: {}, neutral: 4000 };
  const status = el("span", { class: "st" });
  const lst = el("div", { id: "hp-list", tabindex: "0" });
  const node = el("div", { style: { display: "flex", flexDirection: "column", height: "100%", width: "100%" } },
    el("div", { class: "sbar" }, btn("< BACK", () => closeScreen(entry)), el("span", { class: "title", text: "HOME" }), status, btn("REFRESH", () => refresh()), btn("ALL OFF", () => allOff())),
    lst, el("div", { class: "skeys", text: "enter on/off   left/right dim   1-9,0 = 10-100%   W warmer   C cooler   A all off   R refresh   esc back" }));
  const entry = openScreen(node, key, () => clearInterval(timer));
  const warmth = (k) => (!k ? "" : k <= 3000 ? "warm" : k >= 5000 ? "cool" : "neutral");
  const ordered = () => {
    const devs = H.devs.filter((d) => d.type !== "scene");
    const rooms = [];
    for (const d of devs) { const r = d.room || "OTHER"; if (!rooms.includes(r)) rooms.push(r); }
    rooms.sort((a, b) => (a === "OTHER") - (b === "OTHER") || a.toLowerCase().localeCompare(b.toLowerCase()));
    const out = rooms.map((r) => [r, devs.filter((d) => (d.room || "OTHER") === r)]);
    const scenes = H.devs.filter((d) => d.type === "scene");
    if (scenes.length) out.push(["SCENES", scenes]);
    return out;
  };
  const rowHtml = (d) => {
    const st = H.st[d.id] || {};
    if (d.type === "scene") return `<span class="accent">  >  </span>${esc(d.name)}<span class="dim">   enter = start</span>`;
    const onn = st.on, reach = st.reachable !== false;
    const mark = onn ? "X" : onn === false ? "-" : "?";
    let h = `<span class="dim"> [</span><span class="${onn ? "accent" : "dim"}" style="${onn ? "font-weight:bold" : ""}">${mark}</span><span class="dim">] </span>`;
    h += `<span class="${reach ? "" : "dim"}">${esc(d.name.slice(0, 24).padEnd(25))}</span>`;
    h += `<span class="dim">${esc((d.type === "blind" ? "open/closed" : ({ light: "light", plug: "plug", blind: "blind", fan: "fan", speaker: "speaker", switch: "switch" }[d.type] || "")).padEnd(12))}</span>`;
    if ((d.caps || []).includes("dim")) {
      const lvl = st.level || 0, n = Math.round(lvl / 10);
      h += `<span class="${onn ? "" : "dim"}">${"█".repeat(n)}</span><span class="dim">${"░".repeat(10 - n)}</span><span class="${onn ? "" : "dim"}"> ${pad(lvl, 3)}%  </span>`;
    }
    if ((d.caps || []).includes("temp")) h += `<span class="${onn ? "" : "dim"}">${esc(warmth(st.temp).padEnd(8))}</span>`;
    if (!reach) h += `<span class="alert">  offline</span>`;
    return h;
  };
  const paint = () => {
    lst.innerHTML = "";
    const groups = ordered();
    if (!groups.length) { lst.append(el("div", { class: "opt head dim", text: "No devices yet. Connect your hub in Settings > Home devices." })); return; }
    const ids = [];
    for (const [room, devs] of groups) {
      lst.append(el("div", { class: "opt head", text: room.toUpperCase() }));
      for (const d of devs) {
        ids.push(d.id);
        const o = el("div", { class: "opt" + (d.id === H.hi ? " on" : ""), html: rowHtml(d) });
        o.addEventListener("click", () => { H.hi = d.id; paint(); toggle(); });
        lst.append(o);
      }
    }
    if (!H.hi || !ids.includes(H.hi)) { H.hi = ids[0]; paint(); }
    const cur = lst.querySelector(".opt.on"); cur && cur.scrollIntoView({ block: "nearest" });
    H.ids = ids;
  };
  const sel = () => H.devs.find((d) => d.id === H.hi);
  const send = (d, args, done) => call("home.set", Object.assign({ id: d.id }, args), 30000).then(() => done && (status.textContent = done)).catch((e) => (status.textContent = `Couldn't do that: ${e}`));
  async function refresh() {
    status.textContent = "checking devices...";
    try {
      const st = await call("home.states", {}, 60000);
      Object.assign(H.st, st);
    } catch (e) { status.textContent = String(e); return; }
    paint();
    const devs = H.devs.filter((d) => d.type !== "scene");
    status.textContent = `${devs.filter((d) => (H.st[d.id] || {}).on).length} on, ${devs.length} devices`;
  }
  function toggle() {
    const d = sel(); if (!d) return;
    if (d.type === "scene") return send(d, { on: true }, `Scene '${d.name}' started.`);
    const st = H.st[d.id] = H.st[d.id] || {};
    st.on = !st.on; paint();
    send(d, { on: st.on }, `${d.name} ${st.on ? "on" : "off"}.`);
  }
  function later(d) {
    clearTimeout(H.debounce[d.id]);
    H.debounce[d.id] = setTimeout(() => { const p = H.pending[d.id] || {}; delete H.pending[d.id]; send(d, { on: true, level: p.level, temp: p.temp }); }, 350);
  }
  function level(fn) {
    const d = sel(); if (!d) return;
    if (!(d.caps || []).includes("dim")) { if (d.type !== "scene") status.textContent = "That device can't be dimmed."; return; }
    const st = H.st[d.id] = H.st[d.id] || {};
    const lvl = Math.max(1, Math.min(100, fn(st.level || (!st.on ? 0 : 100))));
    Object.assign(st, { level: lvl, on: true }); (H.pending[d.id] = H.pending[d.id] || {}).level = lvl; paint(); later(d);
  }
  function temp(delta) {
    const d = sel(); if (!d) return;
    if (!(d.caps || []).includes("temp")) { if (d.type === "light") status.textContent = "That light has one colour of white."; return; }
    const st = H.st[d.id] = H.st[d.id] || {};
    const k = Math.max(2200, Math.min(6500, (st.temp || H.neutral) + delta));
    Object.assign(st, { temp: k, on: true }); (H.pending[d.id] = H.pending[d.id] || {}).temp = k; paint(); later(d);
  }
  function allOff() {
    for (const d of H.devs) if (d.type !== "scene") (H.st[d.id] = H.st[d.id] || {}).on = false;
    paint();
    call("home.control", { target: "all", state: "off" }, 60000).then((m) => (status.textContent = m || "All off.")).catch((e) => (status.textContent = `Couldn't do that: ${e}`));
  }
  function key(e) {
    const k = e.key;
    if (k === "Escape" || k === "Backspace") { e.preventDefault(); return closeScreen(entry); }
    if (k === "ArrowDown" || k === "ArrowUp") {
      e.preventDefault(); const ids = H.ids || []; const i = ids.indexOf(H.hi);
      H.hi = ids[Math.max(0, Math.min(ids.length - 1, i + (k === "ArrowDown" ? 1 : -1)))]; paint(); return;
    }
    if (k === "Enter" || k === " ") { e.preventDefault(); return toggle(); }
    if (k === "ArrowLeft" || k === "ArrowRight") { e.preventDefault(); return level((c) => c + (k === "ArrowLeft" ? -10 : 10)); }
    if (/^[0-9]$/.test(k)) { e.preventDefault(); const v = +k * 10 || 100; return level(() => v); }
    if (k === "w" || k === "W") { e.preventDefault(); return temp(-600); }
    if (k === "c" || k === "C") { e.preventDefault(); return temp(600); }
    if (k === "a" || k === "A") { e.preventDefault(); return allOff(); }
    if (k === "r" || k === "R") { e.preventDefault(); return refresh(); }
    return false;
  }
  const timer = setInterval(refresh, 15000);
  call("home.state").then((s) => { H.devs = s.devices || []; H.neutral = s.neutral || 4000; paint(); refresh(); }).catch((e) => (status.textContent = String(e)));
  lst.focus();
}

// ====================================================================== colour picker (hue across, saturation down, brightness slider)
function hexToHsv(hex) {
  const n = parseInt(hex.slice(1), 16), r = (n >> 16 & 255) / 255, g = (n >> 8 & 255) / 255, b = (n & 255) / 255;
  const mx = Math.max(r, g, b), mn = Math.min(r, g, b), d = mx - mn;
  let h = 0;
  if (d) h = mx === r ? ((g - b) / d) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4;
  return [((h * 60) + 360) % 360 / 360, mx ? d / mx : 0, mx];
}
function hsvToHex(h, s, v) {
  const f = (n) => { const k = (n + h * 6) % 6; return v - v * s * Math.max(0, Math.min(k, 4 - k, 1)); };
  return "#" + [f(5), f(3), f(1)].map((x) => Math.round(x * 255).toString(16).padStart(2, "0")).join("");
}
function colorPicker(start, title, done) {
  let [h, s, v] = hexToHsv(/^#[0-9a-f]{6}$/i.test(start) ? start : "#33ff66");
  const wheel = el("canvas", { width: 360, height: 120 }), slider = el("canvas", { width: 360, height: 16 });
  const sw = el("div", { class: "cpsw" }), hex = el("input", { value: start, style: { width: "10ch" } });
  const box = el("div", { id: "cp-box", class: "panel" }, el("div", { class: "title", text: title }), wheel, slider,
    el("div", { class: "cprow" }, sw, hex, btn("OK", () => finish(hsvToHex(h, s, v))), btn("CANCEL", () => finish(null))));
  const draw = () => {
    const c = wheel.getContext("2d");
    for (let x = 0; x < 360; x += 4) for (let y = 0; y < 120; y += 4) { c.fillStyle = hsvToHex(x / 360, 1 - y / 120, v); c.fillRect(x, y, 4, 4); }
    c.strokeStyle = v > 0.5 ? "#000" : "#fff"; c.strokeRect(h * 360 - 3, (1 - s) * 120 - 3, 6, 6);
    const d = slider.getContext("2d");
    for (let x = 0; x < 360; x += 4) { d.fillStyle = hsvToHex(h, s, x / 360); d.fillRect(x, 0, 4, 16); }
    d.fillStyle = v > 0.5 ? "#000" : "#fff"; d.fillRect(v * 360 - 1, 0, 3, 16);
    const col = hsvToHex(h, s, v); sw.style.background = col; if (document.activeElement !== hex) hex.value = col;
  };
  const drag = (canvas, fn) => {
    let down = false;
    const go = (e) => { const r = canvas.getBoundingClientRect(); fn(Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)), Math.max(0, Math.min(1, (e.clientY - r.top) / r.height))); draw(); };
    canvas.addEventListener("mousedown", (e) => { down = true; go(e); });
    window.addEventListener("mousemove", (e) => down && go(e));
    window.addEventListener("mouseup", () => { down = false; });
  };
  drag(wheel, (x, y) => { h = x; s = 1 - y; });
  drag(slider, (x) => { v = x; });
  hex.addEventListener("input", () => { if (/^#?[0-9a-f]{6}$/i.test(hex.value.trim())) { [h, s, v] = hexToHsv("#" + hex.value.trim().replace("#", "")); draw(); } });
  const m = $("#modal"); const prev = [...m.childNodes]; const wasOn = m.classList.contains("on");
  m.innerHTML = ""; m.append(box); m.classList.add("on");
  const ov = { key: (e) => { if (e.key === "Escape") { e.preventDefault(); finish(null); } else if (e.key === "Enter") { e.preventDefault(); finish(hsvToHex(h, s, v)); } else return false; } };
  pushOverlay(ov);
  function finish(c) {
    popOverlay(ov); box.remove();
    if (prev.length) { m.append(...prev); } else if (!wasOn) m.classList.remove("on");
    done(c);
  }
  draw();
}

/* the hotkey box: click it, then press F1-F24, a letter or a number (nothing is typed) */
function keyCapture(current, oncaught) {
  const k = el("span", { class: "keycap", tabindex: "0" });
  k.key = current || "";
  const label = (x) => (x.startsWith("F") ? x : `Ctrl + Alt + ${x}`);
  const show = () => { k.textContent = document.activeElement === k ? "press a key now..." : (k.key ? `[ ${label(k.key)} ]` : "[ click, then press a key ]"); };
  k.addEventListener("focus", show); k.addEventListener("blur", show); k.addEventListener("click", () => k.focus());
  k.addEventListener("keydown", (e) => {
    if (["Tab", "Escape"].includes(e.key)) return;
    e.preventDefault(); e.stopPropagation();
    let name = null;
    if (/^F([1-9]|1[0-9]|2[0-4])$/.test(e.key)) name = e.key;
    else if (e.key.length === 1 && /[a-z0-9]/i.test(e.key)) name = e.key.toUpperCase();
    if (name) { k.key = name; k.blur(); show(); oncaught && oncaught(name); }
  });
  k.reset = () => { k.key = ""; show(); };
  show();
  return k;
}
