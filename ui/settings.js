// Echo settings: every control with data-key edits that path of the core's config, saved as soon as it changes.
const shell = window.shell ?? null;            // Electron bridge (absent in a plain browser)
const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];

const ICONS = {
  avatar: '<circle cx="12" cy="9" r="4"/><path d="M4 20c1.5-4 4.5-6 8-6s6.5 2 8 6"/>',
  display: '<rect x="3" y="4" width="18" height="12" rx="1.5"/><path d="M9 20h6M12 16v4"/>',
  voice: '<path d="M4 10v4M8 7v10M12 4v16M16 8v8M20 11v2"/>',
  listen: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',
  memory: '<path d="M12 4a4 4 0 0 0-4 4 3.5 3.5 0 0 0-3 5.5A3.5 3.5 0 0 0 8 19h1V4.5M12 4a4 4 0 0 1 4 4 3.5 3.5 0 0 1 3 5.5A3.5 3.5 0 0 1 16 19h-1V4.5M12 4v16"/>',
  activity: '<path d="M3 12h4l3-7 4 14 3-7h4"/>',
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

// ---------- memory ----------
const KIND = { fact: "Dato", like: "Gusto", event: "Suceso" };
const SOURCE = { said: "Lo dijiste", learned: "Aprendido", manual: "Añadido" };
const SVG = {
  edit: '<svg viewBox="0 0 24 24"><path d="M4 20h4L19 9l-4-4L4 16v4zM14 6l4 4"/></svg>',
  del: '<svg viewBox="0 0 24 24"><path d="M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13"/></svg>',
};
let memories = [];
const esc = t => String(t).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const day = t => new Date(t * 1000).toLocaleDateString("es-ES", { day: "numeric", month: "short", year: "numeric" });

function renderMemories() {
  const q = $("#mem-search").value.trim().toLowerCase();
  const shown = memories.filter(m => !q || m.text.toLowerCase().includes(q));
  $("#mem-count").textContent = memories.length ? `${shown.length} de ${memories.length}` : "";
  $("#mem-empty").hidden = memories.length > 0;
  $("#mem-list").innerHTML = shown.map(m => `
    <li data-id="${m.id}">
      <span class="text">${esc(m.text)}</span>
      <span class="tools"><button class="icon-btn" data-do="edit" title="Editar">${SVG.edit}</button><button class="icon-btn del" data-do="del" title="Olvidar">${SVG.del}</button></span>
      <span class="meta"><span class="tag ${m.source === "said" ? "said" : ""}">${SOURCE[m.source] ?? m.source}</span><span>${KIND[m.kind] ?? m.kind}</span>
        <span class="imp" title="Importancia">${[0.2, 0.4, 0.6, 0.8, 1].map(k => `<i class="${m.importance >= k - 0.05 ? "on" : ""}"></i>`).join("")}</span><span>${day(m.created)}</span></span>
    </li>`).join("");
}
$("#mem-search").oninput = renderMemories;
$("#mem-list").onclick = e => {
  const b = e.target.closest("button"); if (!b) return;
  const li = b.closest("li"), id = li.dataset.id;
  if (b.dataset.do === "del") ws.send(JSON.stringify({ type: "memory_delete", id }));
  if (b.dataset.do === "edit") {
    const t = li.querySelector(".text");
    t.contentEditable = "true"; t.focus();
    getSelection().selectAllChildren(t); getSelection().collapseToEnd();
    const done = save => {
      t.contentEditable = "false"; t.onblur = t.onkeydown = null;
      const text = t.textContent.trim();
      if (save && text && text !== memories.find(m => m.id === id)?.text) ws.send(JSON.stringify({ type: "memory_update", id, text }));
      else renderMemories();
    };
    t.onkeydown = ev => { if (ev.key === "Enter") { ev.preventDefault(); done(true); } if (ev.key === "Escape") done(false); };
    t.onblur = () => done(true);
  }
};
$("#mem-add").onsubmit = e => {
  e.preventDefault();
  const text = $("#mem-new").value.trim(); if (!text) return;
  ws.send(JSON.stringify({ type: "memory_add", text, kind: $("#mem-new-kind").value }));
  $("#mem-new").value = ""; toast("Recordado");
};
// two clicks: the first one asks
let clearArmed;
$("#mem-clear").onclick = () => {
  const b = $("#mem-clear");
  if (!b.classList.contains("confirm")) {
    b.classList.add("confirm"); b.textContent = "Pulsa otra vez para olvidarlo todo";
    clearArmed = setTimeout(() => { b.classList.remove("confirm"); b.textContent = "Olvidarlo todo"; }, 4000);
    return;
  }
  clearTimeout(clearArmed); b.classList.remove("confirm"); b.textContent = "Olvidarlo todo";
  ws.send(JSON.stringify({ type: "memory_clear" })); toast("Memoria borrada");
};

// ---------- activity ----------
const ACT = {
  remembered: "Recordó", learned: "Aprendió", forgot: "Olvidó", edited: "Cambió el recuerdo", "forgot everything": "Olvidó todo lo que sabía de ti",
};
const VIA = { rule: "porque se lo dijiste", ai: "de la conversación", settings: "desde Ajustes" };
function renderActivity(items) {
  $("#act-empty").hidden = items.length > 0;
  let lastDay = "";
  $("#act-list").innerHTML = items.map(a => {
    const d = day(a.t), head = d !== lastDay ? `<li class="day">${d}</li>` : "";
    lastDay = d;
    const time = new Date(a.t * 1000).toLocaleTimeString("es-ES", { hour: "2-digit", minute: "2-digit" });
    return `${head}<li><span class="when">${time}</span><span class="what"><b>${ACT[a.what] ?? esc(a.what)}</b>${a.text ? ` · ${esc(a.text)}` : ""} <span class="meta">${VIA[a.via] ?? ""}</span></span></li>`;
  }).join("");
}
const refreshLists = () => { ws?.send(JSON.stringify({ type: "memory_list" })); ws?.send(JSON.stringify({ type: "activity_list" })); };

// ---------- connection to the core ----------
function connect() {
  ws = new WebSocket("ws://127.0.0.1:8770");
  ws.onopen = () => {
    $("#offline").hidden = true;
    ws.send(JSON.stringify({ type: "list_devices" }));
    ws.send(JSON.stringify({ type: "list_models" }));
    refreshLists();
  };
  ws.onclose = () => { $("#offline").hidden = false; setTimeout(connect, 2000); };
  ws.onmessage = ev => {
    const m = JSON.parse(ev.data);
    if (m.type === "hello" || m.type === "config") { cfg = m.config; fill(); }
    if (m.type === "memories") { memories = m.items; renderMemories(); }
    if (m.type === "memories_changed") refreshLists();
    if (m.type === "activity") renderActivity(m.items);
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
