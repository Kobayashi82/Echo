// Echo settings: every control with data-key edits that path of the core's config, saved as soon as it changes.
import { t, setLang, getLang, applyI18n, languageName, locale } from "./i18n.js";

const shell = window.shell ?? null;            // Electron bridge (absent in a plain browser)
const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

const ICONS = {
  avatar: '<circle cx="12" cy="9" r="4"/><path d="M4 20c1.5-4 4.5-6 8-6s6.5 2 8 6"/>',
  display: '<rect x="3" y="4" width="18" height="12" rx="1.5"/><path d="M9 20h6M12 16v4"/>',
  voice: '<path d="M4 10v4M8 7v10M12 4v16M16 8v8M20 11v2"/>',
  listen: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',
  brain: '<circle cx="12" cy="12" r="3"/><path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M5.6 18.4l2.1-2.1M16.3 7.7l2.1-2.1"/>',
  memory: '<path d="M12 4a4 4 0 0 0-4 4 3.5 3.5 0 0 0-3 5.5A3.5 3.5 0 0 0 8 19h1V4.5M12 4a4 4 0 0 1 4 4 3.5 3.5 0 0 1 3 5.5A3.5 3.5 0 0 1 16 19h-1V4.5M12 4v16"/>',
  activity: '<path d="M3 12h4l3-7 4 14 3-7h4"/>',
};
const SVG = {
  edit: '<svg viewBox="0 0 24 24"><path d="M4 20h4L19 9l-4-4L4 16v4zM14 6l4 4"/></svg>',
  del: '<svg viewBox="0 0 24 24"><path d="M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13"/></svg>',
};
// Libra's voices (models/libra/config.json) and languages
const SPEAKERS = [["nina", "female"], ["sofia", "female"], ["aliya", "female"], ["maya", "female"], ["omar", "male"], ["jon", "male"], ["bob", "male"], ["sam", "male"]];
const LANGS = ["en", "es", "de", "fr", "it", "pt", "ru", "ja", "ko", "zh", "hi", "pa", "ar", "id", "bn", "ur"];
const VOICE_KEYS = ["language", "name", "pace", "effect", "pitch", "formant"];

let cfg = null, ws = null, monitors = [];
const avatarName = () => cfg?.avatar?.name || "Echo";
const send = m => ws?.readyState === 1 && ws.send(JSON.stringify(m));

// ---------- language of the interface ----------
function relabel() {
  applyI18n(document, { name: avatarName() });
  $$("#nav button").forEach(b => b.querySelector("span").textContent = t(b.dataset.title));
  $$("#ui-lang button").forEach(b => b.classList.toggle("on", b.dataset.lang === getLang()));
  document.title = `Echo · ${t("set.title").toLowerCase().replace(/^./, c => c.toUpperCase())}`;
  fillMonitors(); fillVoiceLists();
  if (cfg) { fill(); renderPresets(); renderMemories(); renderActivity(activityItems); }
}
$$("#ui-lang button").forEach(b => b.onclick = () => {
  if (setLang(b.dataset.lang)) relabel();
  save("ui.language", b.dataset.lang, false);
});

// ---------- navigation ----------
const pages = $$("section[data-page]");
for (const p of pages) {
  const b = document.createElement("button");
  b.dataset.page = p.dataset.page; b.dataset.title = p.dataset.title;
  b.innerHTML = `<svg viewBox="0 0 24 24">${ICONS[p.dataset.icon] ?? ""}</svg><span></span>`;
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
const FORMAT = { min: v => (Number(v) ? `${v} min` : "—"), pct: v => `${Math.round(v * 100)} %`, x: v => `×${Number(v).toFixed(2)}`, s: v => `${v} s`, ms: v => `${v} ms`, h: v => `${v} h` };
function paintRange(el) {
  const out = el.parentElement.querySelector("output");
  if (out) out.textContent = (FORMAT[out.dataset.format] ?? (v => v))(el.value);
  el.style.setProperty("--p", `${100 * (el.value - el.min) / (el.max - el.min)}%`);
}

function fill() {
  for (const el of $$("[data-key]")) {
    if (el === document.activeElement && el.tagName !== "SELECT") continue;   // don't overwrite what is being typed
    const v = get(el.dataset.key);
    if (el.classList.contains("toggle")) el.classList.toggle("on", !!v);
    else if (el.classList.contains("choices")) [...el.children].forEach(b => b.classList.toggle("on", b.dataset.value === String(v)));
    else if (el.tagName === "SELECT") {
      const s = v === null || v === undefined ? "" : String(v);
      if (![...el.options].some(o => o.value === s)) el.add(new Option(s || "—", s));
      el.value = s;
    } else if (v !== undefined) { el.value = v; if (el.type === "range") paintRange(el); }
  }
  conditions();
  voiceState();
}

// fields that only make sense with some values («data-when="display.mode=screen|window"»)
function conditions() {
  for (const el of $$("[data-when]")) {
    const [path, want] = el.dataset.when.split("=");
    el.hidden = !want.split("|").includes(String(get(path)));
  }
}

let toastTimer;
function toast(text) {
  $("#toast").textContent = text; $("#toast").classList.add("on");
  clearTimeout(toastTimer); toastTimer = setTimeout(() => $("#toast").classList.remove("on"), 1600);
}

function save(path, value, notify = true) {
  if (!cfg) return;
  setLocal(path, value);
  const patch = patchFor(path, value);
  send({ type: "set_config", patch });
  if (patch.display) shell?.applyDisplay?.(patch.display);
  if (notify) toast(t("set.saved"));
}
function setLocal(path, value) {
  const ks = path.split("."); let o = cfg;
  ks.slice(0, -1).forEach(k => o = o[k] ??= {});
  o[ks.at(-1)] = value;
  conditions();
  if (path.startsWith("voice.")) voiceState();
}

function parse(el, raw) {
  if (el.type === "range" || el.dataset.type === "number") return Number(raw);
  if (el.dataset.type === "device") return raw === "" ? null : raw;          // Windows endpoint id
  return raw;
}

for (const el of $$("[data-key]")) {
  const key = el.dataset.key;
  if (el.classList.contains("toggle")) {
    el.onclick = () => { const v = !el.classList.contains("on"); el.classList.toggle("on", v); save(key, v); };
  } else if (el.classList.contains("choices")) {
    for (const b of el.children) b.onclick = () => { [...el.children].forEach(x => x.classList.toggle("on", x === b)); save(key, b.dataset.value); };
  } else if (el.type === "range") {
    el.oninput = () => paintRange(el);
    el.onchange = () => save(key, parse(el, el.value));
  } else if (el.tagName === "SELECT") {
    el.onchange = () => save(key, parse(el, el.value));
  } else {   // text: saved when leaving the field, if it changed
    el.onchange = () => {
      const v = el.value.trim();
      if (key === "avatar.name" && !v) { el.value = get(key); return; }
      save(key, v);
      if (key === "avatar.name") applyI18n(document, { name: avatarName() });
    };
  }
}

// ---------- display ----------
function fillMonitors() {
  const sel = $('[data-key="display.monitor"]'), v = sel.value;
  sel.innerHTML = "";
  monitors.forEach((d, i) => sel.add(new Option(t("display.monitor.n", { n: i + 1, w: d.width, h: d.height }) + (d.primary ? t("display.monitor.primary") : ""), i)));
  if (v !== "") sel.value = v;
}

// ---------- voice: the active voice and the saved ones ----------
function fillVoiceLists() {
  const lang = $("#voice-language"), spk = $("#voice-speaker");
  const lv = lang.value, sv = spk.value;
  lang.innerHTML = ""; spk.innerHTML = "";
  LANGS.map(c => [c, languageName(c)]).sort((a, b) => a[1].localeCompare(b[1], locale()))
    .forEach(([c, n]) => lang.add(new Option(n, c)));
  SPEAKERS.forEach(([id, g]) => spk.add(new Option(`${id[0].toUpperCase() + id.slice(1)} · ${t("voice." + g)}`, id)));
  if (lv) lang.value = lv; if (sv) spk.value = sv;
}
const presets = () => cfg?.voices ?? [];
const activePreset = () => presets().find(p => p.id === cfg?.voice?.preset);
const differs = p => !p || VOICE_KEYS.some(k => String(p[k]) !== String(cfg.voice[k]));

function renderPresets() {
  const act = cfg.voice.preset;
  $("#presets").innerHTML = presets().map(p => `
    <button class="preset ${p.id === act ? "on" : ""}" data-id="${esc(p.id)}">
      <b>${esc(p.label)}</b>
      <em>${esc(languageName(p.language))} · ${esc(p.name[0].toUpperCase() + p.name.slice(1))}${p.effect ? ` · ×${Number(p.pitch).toFixed(2)}` : ""}</em>
    </button>`).join("");
}
$("#presets").onclick = e => {
  const b = e.target.closest(".preset"); if (!b) return;
  const p = presets().find(x => x.id === b.dataset.id); if (!p) return;
  const voice = { preset: p.id, ...Object.fromEntries(VOICE_KEYS.map(k => [k, p[k]])) };
  cfg.voice = { ...cfg.voice, ...voice };
  send({ type: "set_config", patch: { voice } });
  fill(); renderPresets(); toast(t("set.saved"));
};
function voiceState() {
  if (!cfg) return;
  const p = activePreset(), mod = differs(p);
  $("#voice-state").textContent = p ? t(mod ? "voice.modified" : "voice.unmodified", { name: p.label }) : "";
  $("#voice-state").classList.toggle("mod", mod);
  $("#voice-update").textContent = t("voice.update", { name: p?.label ?? "" });
  $("#voice-update").hidden = !p;
  $("#voice-update").disabled = !mod;
  $("#voice-delete").disabled = !p || presets().length <= 1;
}
function savePresets(list, active, msg) {
  cfg.voices = list;
  const patch = { voices: list };
  if (active !== undefined) { cfg.voice.preset = active; patch.voice = { preset: active }; }
  send({ type: "set_config", patch });
  renderPresets(); voiceState(); toast(msg);
}
$("#voice-test").onclick = () => send({ type: "voice_test" });
$("#voice-update").onclick = () => {
  const p = activePreset(); if (!p) return;
  savePresets(presets().map(x => x.id === p.id ? { ...x, ...Object.fromEntries(VOICE_KEYS.map(k => [k, cfg.voice[k]])) } : x), undefined, t("voice.updated"));
};
$("#voice-saveas").onclick = () => { $("#voice-new").hidden = false; $("#voice-new-name").value = ""; $("#voice-new-name").focus(); };
$("#voice-new-cancel").onclick = () => $("#voice-new").hidden = true;
$("#voice-new").onsubmit = e => {
  e.preventDefault();
  const label = $("#voice-new-name").value.trim(); if (!label) return;
  let id = label.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "voice";
  while (presets().some(p => p.id === id)) id += "-2";
  const p = { id, label, ...Object.fromEntries(VOICE_KEYS.map(k => [k, cfg.voice[k]])) };
  $("#voice-new").hidden = true;
  savePresets([...presets(), p], id, t("voice.created"));
};
let delArmed;
$("#voice-delete").onclick = () => {
  const b = $("#voice-delete"), p = activePreset(); if (!p) return;
  if (!b.classList.contains("confirm")) {
    b.classList.add("confirm"); b.textContent = t("voice.delete.confirm");
    delArmed = setTimeout(() => { b.classList.remove("confirm"); b.textContent = t("voice.delete"); }, 3000);
    return;
  }
  clearTimeout(delArmed); b.classList.remove("confirm"); b.textContent = t("voice.delete");
  const rest = presets().filter(x => x.id !== p.id);
  savePresets(rest, rest[0]?.id ?? "", t("voice.deleted"));
};

// ---------- brain ----------
$("#forget").onclick = () => { send({ type: "clear_history" }); toast(t("brain.forgotten")); };

// ---------- memory ----------
let memories = [];
const day = ts => new Date(ts * 1000).toLocaleDateString(locale(), { day: "numeric", month: "short", year: "numeric" });

function renderMemories() {
  const q = $("#mem-search").value.trim().toLowerCase();
  const shown = memories.filter(m => !q || m.text.toLowerCase().includes(q));
  $("#mem-count").textContent = memories.length ? t("memory.count", { n: shown.length, total: memories.length }) : "";
  $("#mem-empty").hidden = memories.length > 0;
  $("#mem-list").innerHTML = shown.map(m => `
    <li data-id="${m.id}">
      <span class="text">${esc(m.text)}</span>
      <span class="tools"><button class="icon-btn" data-do="edit" title="${t("memory.edit")}">${SVG.edit}</button><button class="icon-btn del" data-do="del" title="${t("memory.forget")}">${SVG.del}</button></span>
      <span class="meta"><span class="tag ${m.source === "said" ? "said" : ""}">${t("memory.src." + m.source)}</span><span>${t("memory.kind." + m.kind)}</span>
        <span class="imp" title="${t("memory.importance")}">${[0.2, 0.4, 0.6, 0.8, 1].map(k => `<i class="${m.importance >= k - 0.05 ? "on" : ""}"></i>`).join("")}</span><span>${day(m.created)}</span></span>
    </li>`).join("");
}
$("#mem-search").oninput = renderMemories;
$("#mem-list").onclick = e => {
  const b = e.target.closest("button"); if (!b) return;
  const li = b.closest("li"), id = li.dataset.id;
  if (b.dataset.do === "del") send({ type: "memory_delete", id });
  if (b.dataset.do === "edit") {
    const el = li.querySelector(".text");
    el.contentEditable = "true"; el.focus();
    getSelection().selectAllChildren(el); getSelection().collapseToEnd();
    const done = keep => {
      el.contentEditable = "false"; el.onblur = el.onkeydown = null;
      const text = el.textContent.trim();
      if (keep && text && text !== memories.find(m => m.id === id)?.text) send({ type: "memory_update", id, text });
      else renderMemories();
    };
    el.onkeydown = ev => { if (ev.key === "Enter") { ev.preventDefault(); done(true); } if (ev.key === "Escape") done(false); };
    el.onblur = () => done(true);
  }
};
$("#mem-add").onsubmit = e => {
  e.preventDefault();
  const text = $("#mem-new").value.trim(); if (!text) return;
  send({ type: "memory_add", text, kind: $("#mem-new-kind").value });
  $("#mem-new").value = ""; toast(t("memory.added"));
};
let clearArmed;
$("#mem-clear").onclick = () => {
  const b = $("#mem-clear");
  if (!b.classList.contains("confirm")) {
    b.classList.add("confirm"); b.textContent = t("memory.clear.confirm");
    clearArmed = setTimeout(() => { b.classList.remove("confirm"); b.textContent = t("memory.clear"); }, 4000);
    return;
  }
  clearTimeout(clearArmed); b.classList.remove("confirm"); b.textContent = t("memory.clear");
  send({ type: "memory_clear" }); toast(t("memory.cleared"));
};

// ---------- activity ----------
let activityItems = [];
function renderActivity(items) {
  activityItems = items;
  $("#act-empty").hidden = items.length > 0;
  let lastDay = "";
  $("#act-list").innerHTML = items.map(a => {
    const d = day(a.t), head = d !== lastDay ? `<li class="day">${d}</li>` : "";
    lastDay = d;
    const time = new Date(a.t * 1000).toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" });
    const via = a.via ? t("via." + a.via) : "";
    return `${head}<li><span class="when">${time}</span><span class="what"><b>${esc(t("act." + a.what))}</b>${a.text ? ` · ${esc(a.text)}` : ""} <span class="meta">${via.startsWith("via.") ? "" : esc(via)}</span></span></li>`;
  }).join("");
}
const refreshLists = () => { send({ type: "memory_list" }); send({ type: "activity_list" }); };

// ---------- connection to the core ----------
function connect() {
  ws = new WebSocket("ws://127.0.0.1:8770");
  ws.onopen = () => {
    $("#offline").hidden = true;
    send({ type: "list_devices" }); send({ type: "list_models" });
    refreshLists();
  };
  ws.onclose = () => { $("#offline").hidden = false; setTimeout(connect, 2000); };
  ws.onmessage = ev => {
    const m = JSON.parse(ev.data);
    if (m.type === "config") send({ type: "list_devices" });       // the canceller may have changed
    if (m.type === "hello" || m.type === "config") {
      cfg = m.config;
      if (setLang(cfg.ui?.language ?? "es")) relabel(); else applyI18n(document, { name: avatarName() });
      fill(); renderPresets();
    }
    if (m.type === "devices") {
      const s = $('[data-key="mic.device"]');
      s.innerHTML = ""; s.add(new Option(t("listen.device.default"), ""));
      m.devices.forEach(d => s.add(new Option(d.name, d.index)));
      const st = $("#aec-state");
      st.textContent = t(m.system_aec ? "listen.aec.on" : "listen.aec.off");
      st.classList.toggle("mod", !m.system_aec);
      if (cfg) fill();
    }
    if (m.type === "models") {
      const s = $("#models"); s.innerHTML = "";
      m.models.filter(id => !/embed|rerank/i.test(id)).forEach(id => s.add(new Option(id, id)));
      if (cfg) fill();
    }
    if (m.type === "memories") { memories = m.items; renderMemories(); }
    if (m.type === "memories_changed") refreshLists();
    if (m.type === "activity") renderActivity(m.items);
  };
}

(async () => {
  monitors = await shell?.displays?.() ?? [];
  relabel();
  connect();
})();
