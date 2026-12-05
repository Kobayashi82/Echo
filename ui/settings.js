// Echo settings: every control with data-key edits that path of the core's config, saved as soon as it changes.
const shell = window.shell ?? null;            // Electron bridge (absent in a plain browser)
const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];

const ICONS = {
  avatar: '<circle cx="12" cy="9" r="4"/><path d="M4 20c1.5-4 4.5-6 8-6s6.5 2 8 6"/>',
  display: '<rect x="3" y="4" width="18" height="12" rx="1.5"/><path d="M9 20h6M12 16v4"/>',
  voice: '<path d="M4 10v4M8 7v10M12 4v16M16 8v8M20 11v2"/>',
  listen: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',
  brain: '<circle cx="12" cy="12" r="3"/><path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M5.6 18.4l2.1-2.1M16.3 7.7l2.1-2.1"/>',
};

let cfg = null, ws = null;

// ---------- navigation ----------
const pages = $$("section[data-page]");
for (const p of pages) {
  const b = document.createElement("button");
  b.dataset.page = p.dataset.page;
  b.innerHTML = `<svg viewBox="0 0 24 24">${ICONS[p.dataset.icon] ?? ""}</svg>${p.dataset.title}`;
  b.onclick = () => show(p.dataset.page);
  $("#nav").append(b);
}
function show(id) {
  pages.forEach(p => p.classList.toggle("on", p.dataset.page === id));
  $$("#nav button").forEach(b => b.classList.toggle("on", b.dataset.page === id));
  sessionStorage.page = id;
}
show(sessionStorage.page || pages[0].dataset.page);

// ---------- values ----------
const get = path => path.split(".").reduce((o, k) => o?.[k], cfg);
function patchFor(path, value) {
  const patch = {}, ks = path.split(".");
  let o = patch;
  ks.slice(0, -1).forEach(k => o = o[k] = {});
  o[ks.at(-1)] = value;
  return patch;
}
const FORMAT = { x: v => `×${Number(v).toFixed(2)}`, s: v => `${v} s`, ms: v => `${v} ms`, tok: v => `${v}` };
function paintRange(el) {
  const out = el.parentElement.querySelector("output");
  if (out) out.textContent = (FORMAT[out.dataset.format] ?? (v => v))(el.value);
  el.style.setProperty("--p", `${100 * (el.value - el.min) / (el.max - el.min)}%`);
}

function fill() {
  for (const el of $$("[data-key]")) {
    if (el === document.activeElement) continue;          // don't overwrite what is being typed
    const v = get(el.dataset.key);
    if (el.classList.contains("toggle")) el.classList.toggle("on", !!v);
    else if (el.classList.contains("choices")) [...el.children].forEach(b => b.classList.toggle("on", b.dataset.value === String(v)));
    else if (el.tagName === "SELECT") {
      const s = v === null || v === undefined ? "" : String(v);
      if (![...el.options].some(o => o.value === s)) el.add(new Option(s || "—", s));
      el.value = s;
    } else if (v !== undefined) { el.value = v; if (el.type === "range") paintRange(el); }
  }
  $$(".avatar-name").forEach(e => e.textContent = cfg.avatar?.name || "Echo");
  conditions();
}

// fields that only make sense with another value («data-when="mic.mode=hybrid"»)
function conditions() {
  for (const el of $$("[data-when]")) {
    const [path, want] = el.dataset.when.split("=");
    el.hidden = String(get(path)) !== want;
  }
}

let toastTimer;
function toast(text) {
  $("#toast").textContent = text; $("#toast").classList.add("on");
  clearTimeout(toastTimer); toastTimer = setTimeout(() => $("#toast").classList.remove("on"), 1600);
}

function save(path, value) {
  if (!cfg || !ws || ws.readyState !== 1) return;
  const patch = patchFor(path, value);
  ws.send(JSON.stringify({ type: "set_config", patch }));
  if (patch.display) shell?.applyDisplay?.(patch.display);
  toast("Guardado");
}

function parse(el, raw) {
  if (el.type === "range") return Number(raw);
  if (el.dataset.type === "number") return Number(raw);
  if (el.dataset.type === "device") return raw === "" ? null : Number(raw);
  return raw;
}

for (const el of $$("[data-key]")) {
  const key = el.dataset.key;
  if (el.classList.contains("toggle")) {
    el.onclick = () => { const v = !el.classList.contains("on"); el.classList.toggle("on", v); setLocal(key, v); save(key, v); };
  } else if (el.classList.contains("choices")) {
    for (const b of el.children) b.onclick = () => {
      [...el.children].forEach(x => x.classList.toggle("on", x === b)); setLocal(key, b.dataset.value); save(key, b.dataset.value);
    };
  } else if (el.type === "range") {
    el.oninput = () => paintRange(el);
    el.onchange = () => { const v = parse(el, el.value); setLocal(key, v); save(key, v); };
  } else if (el.tagName === "SELECT") {
    el.onchange = () => { const v = parse(el, el.value); setLocal(key, v); save(key, v); };
  } else {   // text: save when leaving the field, if it changed
    el.onchange = () => { const v = el.value.trim(); if (key === "avatar.name" && !v) { el.value = get(key); return; } setLocal(key, v); save(key, v); };
  }
}
function setLocal(path, value) {
  const ks = path.split("."); let o = cfg;
  ks.slice(0, -1).forEach(k => o = o[k] ??= {});
  o[ks.at(-1)] = value;
  conditions();
}

// ---------- actions ----------
$("#test-voice").onclick = () => ws?.send(JSON.stringify({ type: "say", emotion: "happy", text: "Hi! This is how I sound now. Do you like it?" }));
$("#forget").onclick = () => { ws?.send(JSON.stringify({ type: "clear_history" })); toast("Conversación olvidada"); };

// ---------- connection to the core ----------
function connect() {
  ws = new WebSocket("ws://127.0.0.1:8770");
  ws.onopen = () => {
    $("#offline").hidden = true;
    ws.send(JSON.stringify({ type: "list_devices" }));
    ws.send(JSON.stringify({ type: "list_models" }));
  };
  ws.onclose = () => { $("#offline").hidden = false; setTimeout(connect, 2000); };
  ws.onmessage = ev => {
    const m = JSON.parse(ev.data);
    if (m.type === "hello" || m.type === "config") { cfg = m.config; fill(); }
    if (m.type === "devices") {
      const s = $('[data-key="mic.device"]');
      s.innerHTML = ""; s.add(new Option("El predeterminado de Windows", ""));
      m.devices.forEach(d => s.add(new Option(d.name, d.index)));
      if (cfg) fill();
    }
    if (m.type === "models") {
      const s = $("#models"); s.innerHTML = "";
      m.models.filter(id => !/embed|rerank/i.test(id)).forEach(id => s.add(new Option(id, id)));
      if (cfg) fill();
    }
  };
}

(async () => {
  const mons = await shell?.displays?.() ?? [];
  const sel = $('[data-key="display.monitor"]');
  mons.forEach((d, i) => sel.add(new Option(`Monitor ${i + 1} · ${d.width}×${d.height}${d.primary ? " · principal" : ""}`, i)));
  connect();
})();
