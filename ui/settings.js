// Echo settings: every control with data-key edits that path of the core's config, saved as soon as it changes.
import { t, setLang, getLang, applyI18n, languageName, locale } from "./i18n.js";

const shell = window.shell ?? null;            // Electron bridge (absent in a plain browser)
if (!shell) document.body.classList.add("browser");
const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

const ICONS = {
  general: '<path d="M4 7h10M18 7h2M4 17h4M12 17h8"/><circle cx="16" cy="7" r="2"/><circle cx="10" cy="17" r="2"/>',
  avatar: '<circle cx="12" cy="9" r="4"/><path d="M4 20c1.5-4 4.5-6 8-6s6.5 2 8 6"/>',
  display: '<rect x="3" y="4" width="18" height="12" rx="1.5"/><path d="M9 20h6M12 16v4"/>',
  voice: '<path d="M4 10v4M8 7v10M12 4v16M16 8v8M20 11v2"/>',
  listen: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',
  brain: '<circle cx="12" cy="12" r="3"/><path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M5.6 18.4l2.1-2.1M16.3 7.7l2.1-2.1"/>',
  memory: '<path d="M12 4a4 4 0 0 0-4 4 3.5 3.5 0 0 0-3 5.5A3.5 3.5 0 0 0 8 19h1V4.5M12 4a4 4 0 0 1 4 4 3.5 3.5 0 0 1 3 5.5A3.5 3.5 0 0 1 16 19h-1V4.5M12 4v16"/>',
  activity: '<path d="M3 12h4l3-7 4 14 3-7h4"/>',
  docs: '<path d="M3.5 6c2.6-1.2 5.6-1.2 8.5.8 2.9-2 5.9-2 8.5-.8v13c-2.6-1.2-5.6-1.2-8.5.8-2.9-2-5.9-2-8.5-.8z"/><path d="M12 6.8v13"/>',
  notes: '<path d="M6 3h9l4 4v14H6z"/><path d="M15 3v4h4M9 12h7M9 16h5"/>',
  links: '<path d="M10 14a4.5 4.5 0 0 0 6.4 0l3-3a4.5 4.5 0 0 0-6.4-6.4l-1 1M14 10a4.5 4.5 0 0 0-6.4 0l-3 3a4.5 4.5 0 0 0 6.4 6.4l1-1"/>',
  tools: '<path d="M14.7 6.3a4 4 0 0 0-5.2 5.2L4 17l3 3 5.5-5.5a4 4 0 0 0 5.2-5.2l-2.5 2.5-2.5-.5-.5-2.5z"/>',
};
const SVG = {
  edit: '<svg viewBox="0 0 24 24"><path d="M4 20h4L19 9l-4-4L4 16v4zM14 6l4 4"/></svg>',
  del: '<svg viewBox="0 0 24 24"><path d="M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13"/></svg>',
  open: '<svg viewBox="0 0 24 24"><path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/></svg>',
  out: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8"/><path d="M6.5 6.5l11 11"/></svg>',
  back: '<svg viewBox="0 0 24 24"><path d="M9 14L4 9l5-5"/><path d="M4 9h10a6 6 0 0 1 0 12h-3"/></svg>',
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
  fillMonitors(); fillVoiceLists(); renderWeb(); renderKd();
  if (cfg) { fill(); renderPresets(); renderMemories(); renderNotes(); renderDocs(); renderTools(); renderActivity(activityItems); }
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
    if (el.classList.contains("hotkey")) { if (!el.classList.contains("capturing")) showHotkey(el, v); }
    else if (el.classList.contains("toggle")) el.classList.toggle("on", !!v);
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
  send({ type: "set_config", patch });       // the app's window follows the config the core sends back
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
  if (el.classList.contains("hotkey")) continue;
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

// ---------- hotkeys: click, press the keys (Esc cancels, Backspace clears) ----------
const KEYNAME = { " ": "Space", ArrowUp: "Up", ArrowDown: "Down", ArrowLeft: "Left", ArrowRight: "Right", Escape: "Esc" };
function showHotkey(el, v) {
  el.classList.toggle("empty", !v);
  el.textContent = v ? v.replace("Space", t("general.key.space")) : t("general.key.none");
}
for (const el of $$(".hotkey")) {
  el.onclick = () => {
    $$(".hotkey.capturing").forEach(x => x !== el && x.blur());
    el.classList.add("capturing"); el.textContent = t("general.key.press");
    shell?.hotkeysPause?.(true);                    // the current ones must not fire while choosing
  };
  el.onblur = () => {
    if (!el.classList.contains("capturing")) return;
    el.classList.remove("capturing"); showHotkey(el, get(el.dataset.key)); shell?.hotkeysPause?.(false);
  };
  el.onkeydown = e => {
    if (!el.classList.contains("capturing")) return;
    e.preventDefault();
    if (e.key === "Escape") { el.blur(); return; }
    let value = null;
    if (e.key !== "Backspace" && e.key !== "Delete") {
      if (["Control", "Alt", "Shift", "Meta"].includes(e.key)) return;     // wait for the main key
      const mods = [e.ctrlKey && "Ctrl", e.altKey && "Alt", e.shiftKey && "Shift", e.metaKey && "Super"].filter(Boolean);
      if (!mods.length) return;                    // a lone key would steal it from every program
      const k = KEYNAME[e.key] ?? (e.key.length === 1 ? e.key.toUpperCase() : e.key);
      value = [...mods, k].join("+");
    }
    el.classList.remove("capturing");
    save(el.dataset.key, value); showHotkey(el, value);
    shell?.hotkeysPause?.(false);
    el.blur();
  };
}

// ---------- display ----------
function fillMonitors() {
  const sel = $('[data-key="display.monitor"]'), v = sel.value;
  sel.innerHTML = "";
  monitors.forEach((d, i) => sel.add(new Option(t("display.monitor.n", { n: i + 1, w: d.width, h: d.height }) + (d.primary ? t("display.monitor.primary") : ""), i)));
  if (v !== "") sel.value = v;
}

// ---------- browser: the addresses where Echo opens ----------
let web = null;
function renderWeb() {
  if (!web) return;
  $("#web-local").textContent = web.local;
  $("#web-lan").textContent = web.lan ?? t("web.lan.none");
  $("#web-lan").classList.toggle("none", !web.lan);
  $('[data-copy="web-lan"]').disabled = !web.lan;
}
async function copy(text) {
  try { await navigator.clipboard.writeText(text); }
  catch {                                       // http from another device: no clipboard API, the old way
    const ta = Object.assign(document.createElement("textarea"), { value: text });
    document.body.append(ta); ta.select(); document.execCommand("copy"); ta.remove();
  }
  toast(t("web.copied"));
}
$$("[data-copy]").forEach(b => b.onclick = () => copy($("#" + b.dataset.copy).textContent));
$("#web-open").onclick = () => shell?.openUrl ? shell.openUrl(web.local) : window.open(web.local, "_blank");

// ---------- connections: K-Desktop ----------
let kd = null;
function renderKd() {
  if (!kd) return;
  const on = cfg?.kdesktop?.enabled !== false;
  const st = !on ? "off" : !kd.paired ? "unpaired" : kd.reachable === false ? "unreachable" : "ok";
  $("#kd-state").textContent = t("kd.st." + st);
  $("#kd-state").classList.toggle("ok", st === "ok");
  $("#kd-state").classList.toggle("mod", st === "unreachable" || st === "unpaired");
  $("#kd-pair").hidden = kd.paired;
  if (!kd.paired && kd.error === "revoked") kdError("revoked");
  $("#kd-paired").hidden = !kd.paired;
  $("#kd-summary").innerHTML = st === "unreachable" ? esc(t("kd.summary.unreachable", { url: kd.url }))
    : t("kd.summary", { machine: esc(kd.machine ?? "K-Desktop"), commands: kd.commands, events: kd.events });
}
$("#kd-pair-form").onsubmit = e => {
  e.preventDefault();
  const code = $("#kd-code").value.trim();
  $("#kd-err").hidden = true;
  if (!code) { kdError("empty"); return; }
  $("#kd-pair-form button").disabled = true;
  send({ type: "kdesktop_pair", code });
};
function kdError(code) { $("#kd-err").textContent = t("kd.err." + code); $("#kd-err").hidden = false; }
$("#kd-refresh").onclick = () => send({ type: "kdesktop_refresh" });
$("#kd-tools").onclick = () => { show("tools"); $("#tool-search").value = ""; renderTools();
  [...document.querySelectorAll("#tool-list .topic")].at(-1)?.scrollIntoView({ behavior: "smooth", block: "start" }); };
let unpairArmed;
$("#kd-unpair").onclick = () => {
  const b = $("#kd-unpair");
  if (!b.classList.contains("confirm")) {
    b.classList.add("confirm"); b.textContent = t("kd.unpair.confirm");
    unpairArmed = setTimeout(() => { b.classList.remove("confirm"); b.textContent = t("kd.unpair"); }, 3000);
    return;
  }
  clearTimeout(unpairArmed); b.classList.remove("confirm"); b.textContent = t("kd.unpair");
  send({ type: "kdesktop_unpair" });
};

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

// ---------- tools ----------
let tools = [];
const TOPICS = ["time", "calc", "weather", "web", "pc", "files", "screen", "docs", "notes", "memory", "custom", "mcp", "kdesktop"];

// ---------- her own tools (data/tools/*.json), MCP servers, secrets ----------
let customFiles = [], mcpServers = [], secretNames = [];
function renderCustom() {
  const box = $("#custom-list");
  box.dataset.empty = t("custom.empty");
  const bad = customFiles.filter(f => f.errors.length).length;
  $("#custom-state").textContent = customFiles.length ? t("custom.count", { n: customFiles.length - bad }) + (bad ? " · " + t("custom.bad", { n: bad }) : "") : "";
  box.innerHTML = customFiles.map(f => `
    <div class="row-item ${f.enabled === false ? "off" : ""}" data-file="${esc(f.file)}">
      <span class="what"><b>${esc(f.title || f.name || f.file)}</b><em>${esc(f.file)}${f.type ? " · " + esc(f.type) : ""}</em>
        ${f.errors.length ? `<span class="err-list">${f.errors.map(esc).join("<br>")}</span>` : ""}</span>
      <span class="tag ${f.errors.length ? "bad" : "ok"}">${t(f.errors.length ? "custom.error" : f.enabled === false ? "custom.off" : "custom.ok")}</span>
      <button class="btn ghost open-file">${t("custom.edit")}</button>
    </div>`).join("");
}
$("#custom-list").onclick = e => { const b = e.target.closest(".open-file"); if (b) send({ type: "custom_open", file: b.closest(".row-item").dataset.file }); };
$("#custom-new").onclick = () => send({ type: "custom_new" });
// the core on its own at sign-in: not in the config (it is the user's Windows sign-in), asked and set through the core
$("#core-autostart").onclick = e => { e.stopPropagation(); send({ type: "core_autostart", on: !$("#core-autostart").classList.contains("on") }); };
$("#custom-folder").onclick = () => send({ type: "custom_open" });

function renderMcp() {
  const box = $("#mcp-list");
  box.dataset.empty = t("mcp.empty");
  const tools = mcpServers.reduce((a, s) => a + (s.tools || 0), 0);
  $("#mcp-state").textContent = mcpServers.length ? t("mcp.count", { n: mcpServers.length, tools }) : "";
  box.innerHTML = mcpServers.map(s => {
    const status = s.listing ? t("mcp.listing") : s.error ? t("mcp.error") : s.tools != null ? t("mcp.tools", { n: s.tools }) : "";
    return `<div class="row-item ${s.enabled === false ? "off" : ""}" data-name="${esc(s.name)}">
      <span class="what"><b>${esc(s.name)}</b><em>${esc(s.url || [s.command, ...(s.args || [])].join(" "))}</em>
        ${s.error ? `<span class="err-list">${esc(s.error)}</span>` : ""}</span>
      ${status ? `<span class="tag ${s.error ? "bad" : "ok"}" title="${esc((s.names || []).join(", "))}">${status}${s.running ? " · " + t("mcp.running") : ""}</span>` : ""}
      <button class="toggle ${s.enabled === false ? "" : "on"}"></button>
      <button class="x" title="${esc(t("mcp.remove"))}">✕</button>
    </div>`;
  }).join("");
}
const mcpSave = list => save("mcp.servers", list);
$("#mcp-list").onclick = e => {
  const row = e.target.closest(".row-item"); if (!row) return;
  const list = (cfg.mcp?.servers ?? []).map(s => ({ ...s }));
  const i = list.findIndex(s => s.name === row.dataset.name); if (i < 0) return;
  if (e.target.closest(".toggle")) { list[i].enabled = list[i].enabled === false; mcpSave(list); }
  if (e.target.closest(".x")) { list.splice(i, 1); mcpSave(list); }
};
// «npx -y @scope/server C:/a b» or «"C:/Program Files/x.exe" --flag»: words, quotes keep spaces; or an address
function splitCommand(line) {
  const out = []; let m; const rx = /"([^"]*)"|'([^']*)'|(\S+)/g;
  while ((m = rx.exec(line))) out.push(m[1] ?? m[2] ?? m[3]);
  return out;
}
$("#mcp-add").onsubmit = e => {
  e.preventDefault();
  const f = e.target, name = f.name.value.trim().replace(/[^\w.-]+/g, "_"), line = f.cmd.value.trim();
  if (!name || !line) return;
  const list = (cfg.mcp?.servers ?? []).filter(s => s.name !== name);
  const srv = /^https?:\/\//i.test(line) ? { name, url: line, enabled: true } : (() => { const [command, ...args] = splitCommand(line); return { name, command, args, env: {}, enabled: true }; })();
  list.push(srv); mcpSave(list);
  f.reset(); toast(t("mcp.added"));
};
$("#mcp-import").onclick = () => send({ type: "mcp_import" });
$("#mcp-refresh").onclick = () => send({ type: "mcp_refresh" });

function renderSecrets() {
  const box = $("#secret-list");
  box.dataset.empty = t("secrets.empty");
  box.innerHTML = secretNames.map(n => `<div class="row-item" data-name="${esc(n)}"><span class="what"><b class="code">${esc(n)}</b>
    <em>${n === "kdesktop.token" ? t("secrets.kd") : "{{secret:" + esc(n) + "}}"}</em></span><span class="tag">••••••</span>
    ${n === "kdesktop.token" ? "" : `<button class="x" title="${esc(t("secrets.remove"))}">✕</button>`}</div>`).join("");
}
$("#secret-list").onclick = e => { const b = e.target.closest(".x"); if (b) send({ type: "secret_remove", name: b.closest(".row-item").dataset.name }); };
$("#secret-add").onsubmit = e => {
  e.preventDefault();
  const f = e.target, name = f.name.value.trim(), value = f.value.value;
  if (!name || !value) return;
  send({ type: "secret_set", name, value }); f.reset(); toast(t("secrets.saved"));
};
const toolTitle = name => { const x = tools.find(x => x.name === name); return x ? (x.title[getLang()] ?? x.title.en) : name; };

function renderTools() {
  const q = $("#tool-search").value.trim().toLowerCase();
  const shown = tools.filter(x => !q || [x.name, x.title.es, x.title.en, ...x.examples].join(" ").toLowerCase().includes(q));
  $("#tool-count").textContent = t("tools.count", { n: tools.filter(x => x.enabled).length, total: tools.length });
  const open = new Set($$(".tool.open").map(e => e.dataset.name));
  $("#tool-list").innerHTML = TOPICS.map(topic => {
    const list = shown.filter(x => x.topic === topic);
    if (!list.length) return "";
    return `<div class="topic">${t("topic." + topic)}</div>` + list.map(x => `
      <div class="tool ${x.enabled ? "" : "off"} ${open.has(x.name) ? "open" : ""}" data-name="${x.name}">
        <div class="tool-head">
          <span class="name"><b>${esc(x.title[getLang()] ?? x.title.en)}</b><em>${x.examples.slice(0, 2).map(e => `«${esc(e)}»`).join(" · ")}</em></span>
          <select class="risk" title="${esc(x.description)}">${["safe", "once", "always"].map(r =>
            `<option value="${r}" ${x.risk === r ? "selected" : ""}>${t("risk." + r)}${r === "once" && x.approved ? " " + t("risk.approved") : ""}</option>`).join("")}</select>
          <button class="btn try">${t("tools.try")}</button>
          <button class="toggle ${x.enabled ? "on" : ""}"></button>
        </div>
        <form class="tool-form">
          <div class="params">${Object.entries(x.params).map(([k, p]) => `<label>${esc(k)}${p.description ? ` <small>${esc(p.description)}</small>` : ""}${
            p.enum ? `<select name="${k}">${p.enum.map(v => `<option ${v === p.default ? "selected" : ""}>${esc(v)}</option>`).join("")}</select>`
                   : `<input name="${k}" type="${p.type === "number" || p.type === "integer" ? "number" : "text"}" step="any" value="${p.default ?? ""}" spellcheck="false">`}</label>`).join("") || ""}</div>
          <div class="run-row"><button class="btn" type="submit">${t("tools.run")}</button></div>
          <pre hidden></pre>
        </form>
      </div>`).join("");
  }).join("");
}
$("#tool-search").oninput = renderTools;
$("#tool-list").onclick = e => {
  const box = e.target.closest(".tool"); if (!box) return;
  const name = box.dataset.name;
  if (e.target.closest(".toggle")) {
    const x = tools.find(x => x.name === name); x.enabled = !x.enabled;
    const off = tools.filter(x => !x.enabled).map(x => x.name);
    save("tools.disabled", off); renderTools();
  }
  if (e.target.closest(".try")) box.classList.toggle("open");
};
$("#tool-list").onchange = e => {
  if (!e.target.classList.contains("risk")) return;
  const name = e.target.closest(".tool").dataset.name;
  const risk = { ...(cfg.tools?.risk ?? {}), [name]: e.target.value };
  tools.find(x => x.name === name).risk = e.target.value;
  save("tools.risk", risk);
};
$("#tool-list").onsubmit = e => {
  e.preventDefault();
  const form = e.target, name = form.closest(".tool").dataset.name, pre = form.querySelector("pre");
  const args = {};
  for (const el of form.querySelectorAll("[name]")) if (el.value !== "") args[el.name] = el.type === "number" ? Number(el.value) : el.value;
  pre.hidden = false; pre.classList.remove("err"); pre.textContent = t("tools.running");
  send({ type: "tool_test", name, args });
};

// ---------- «Lo que sabe»: the folders she reads (knowledge.py) ----------
let docs = { folders: [], phase: "loading" }, docFilter = "all", docFiles = null, forgetArmed;
const num = n => (n ?? 0).toLocaleString(locale());
const base = p => p.split(/[\\/]/).pop();
function etaText(s) {
  if (s == null) return "";
  if (s < 60) return t("docs.eta.less");
  const m = Math.round(s / 60);
  return m < 90 ? t("docs.eta.min", { n: m }) : t("docs.eta.hours", { n: Math.round(m / 60) });
}
function renderDocs() {
  const chosen = get("knowledge.folders") ?? [];
  const key = p => p.replace(/\//g, "\\").replace(/\\+$/, "").toLowerCase();     // «D:/x/» and «D:\x» are the same folder
  const info = Object.fromEntries((docs.folders ?? []).map(f => [key(f.path), f]));
  // status: what it is doing now
  const reading = docs.phase === "indexing" || docs.phase === "scanning";
  const paused = docs.paused || docs.wait;
  let title, sub = "";
  if (!chosen.length) title = t("docs.none");
  else if (docs.paused) { title = t("docs.paused.user"); sub = t("docs.count", { files: num(docs.documents), pieces: num(docs.pieces) }); }
  else if (docs.wait) { title = t("docs.paused." + docs.wait); sub = t("docs.reading", { done: num(docs.done), total: num(docs.total) }); }
  else if (docs.phase === "scanning") title = t("docs.scanning");
  else if (docs.phase === "indexing") {
    title = t("docs.reading", { done: num(docs.done), total: num(docs.total) }) + (docs.eta != null ? " · " + etaText(docs.eta) : "");
    const [a, b] = docs.current_pieces ?? [0, 0];
    sub = (docs.current || "") + (b > 1 ? " · " + t("docs.pieces", { a, b }) : "");
  } else if (docs.phase === "loading") title = t("docs.loading");
  else {
    title = t("docs.count", { files: num(docs.documents), pieces: num(docs.pieces) });
    sub = docs.last ? t("docs.uptodate", { when: new Date(docs.last * 1000).toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" }) }) : "";
  }
  $("#docs-title").textContent = title; $("#docs-sub").textContent = sub;
  $("#docs-dot").className = !chosen.length ? "" : paused ? "wait" : reading ? "busy" : "ok";
  $("#docs-bar").hidden = !(docs.phase === "indexing" && docs.total);
  $("#docs-bar i").style.width = (docs.total ? 100 * docs.done / docs.total : 0) + "%";
  $("#docs-pause").textContent = t(docs.paused ? "docs.resume" : "docs.pause");
  $("#docs-pause").hidden = !chosen.length;
  $("#docs-rescan").disabled = reading || !chosen.length;
  // the folders and files chosen
  $("#docs-empty").hidden = chosen.length > 0;
  $("#docs-list").innerHTML = chosen.map(f => {
    const i = info[key(f)] ?? {};
    const meta = i.missing ? `<span class="tag bad">${t("docs.missing")}</span>`
      : `<span>${t(i.file ? "docs.folder.file" : "docs.folder.files", { files: num(i.files), pieces: num(i.pieces) })}</span>`
        + (i.failed ? `<span class="tag bad">${t("docs.folder.failed", { n: i.failed })}</span>` : "")
        + (i.reading ? `<span class="tag on">${t("docs.folder.reading")}</span>` : "");
    return `<li data-path="${esc(f)}"><span class="text path">${esc(f)}</span>
      <span class="tools"><button class="icon-btn del" data-do="del" title="${t("docs.remove")}">${SVG.del}</button></span>
      <span class="meta">${meta}</span></li>`;
  }).join("");
  // the files' filters
  const c = docFiles?.counts ?? {};
  $("#docs-filters").innerHTML = ["all", "ready", "waiting", "empty", "failed", "excluded"].map(k =>
    `<button class="${docFilter === k ? "on" : ""}" data-f="${k}">${t("docs.filter." + k)} <em>${num(c[k])}</em></button>`).join("");
}
function renderDocFiles() {
  const f = docFiles; if (!f) return;
  $("#docs-fcount").textContent = f.count > f.items.length ? t("docs.files.more", { n: num(f.items.length), total: num(f.count) }) : num(f.count);
  $("#docs-nofiles").hidden = f.items.length > 0;
  $("#docs-files").innerHTML = f.items.map(x => {
    const tag = `<span class="tag st-${x.state}">${t("docs.state." + x.state)}</span>`;
    const what = x.state === "ready" ? t("docs.file.ready", { pages: x.pages, pieces: x.pieces }) + (x.ocr ? " · OCR" : "")
      : x.state === "failed" ? esc(x.error || "") : "";
    const out = x.state === "excluded";
    return `<li data-path="${esc(x.path)}"><span class="text">${esc(base(x.path))}</span>
      <span class="tools"><button class="icon-btn" data-do="open" title="${t("docs.open")}">${SVG.open}</button>
        <button class="icon-btn ${out ? "" : "del"}" data-do="${out ? "back" : "out"}" title="${t(out ? "docs.putBack" : "docs.takeOut")}">${out ? SVG.back : SVG.out}</button></span>
      <span class="meta">${tag}<span>${what}</span><span class="dir">${esc(x.path.slice(0, -base(x.path).length - 1))}</span></span></li>`;
  }).join("");
}
function askFiles() { send({ type: "knowledge_files", text: $("#docs-fsearch").value, filter: docFilter }); }
let fsearchT;
$("#docs-fsearch").oninput = () => { clearTimeout(fsearchT); fsearchT = setTimeout(askFiles, 250); };
$("#docs-filters").onclick = e => { const b = e.target.closest("button"); if (!b) return; docFilter = b.dataset.f; renderDocs(); askFiles(); };
$("#docs-files").onclick = e => {
  const b = e.target.closest("button"); if (!b) return;
  const path = b.closest("li").dataset.path;
  if (b.dataset.do === "open") send({ type: "knowledge_open", path });
  else send({ type: "knowledge_exclude", path, on: b.dataset.do === "out", text: $("#docs-fsearch").value, filter: docFilter });
};
// adding: a path is checked by the core first (a whole disk, Windows, a file it can't read… are refused, with why)
let pendingAdd = [];
function addPaths(paths) {
  pendingAdd = paths.filter(Boolean);
  for (const p of pendingAdd) send({ type: "knowledge_check", path: p });
}
function onCheck(m) {
  if (!pendingAdd.includes(m.path)) return;
  pendingAdd = pendingAdd.filter(p => p !== m.path);
  if (m.problem) { $("#docs-problem").textContent = t("docs.problem." + m.problem, { path: m.path }); return; }
  $("#docs-problem").textContent = "";
  save("knowledge.folders", [...(get("knowledge.folders") ?? []), m.path.trim().replace(/^"(.*)"$/, "$1")]);
  renderDocs();
}
$("#docs-add").onsubmit = e => {
  e.preventDefault();
  const v = $("#docs-new").value.trim().replace(/^"(.*)"$/, "$1");
  if (v) { addPaths([v]); $("#docs-new").value = ""; }
};
if (shell?.pickFolders) {
  $("#docs-pick").hidden = false; $("#docs-pick-files").hidden = false;
  $("#docs-pick").onclick = async () => addPaths(await shell.pickFolders());
  $("#docs-pick-files").onclick = async () => addPaths(await shell.pickFiles());
}
$("#docs-list").onclick = e => {
  const b = e.target.closest("button[data-do=del]"); if (!b) return;
  const p = b.closest("li").dataset.path;
  save("knowledge.folders", (get("knowledge.folders") ?? []).filter(x => x !== p));
  renderDocs();
};
$("#docs-pause").onclick = () => save("knowledge.paused", !get("knowledge.paused"));
$("#docs-rescan").onclick = () => { send({ type: "knowledge_rescan" }); $("#docs-rescan").disabled = true; };
$("#docs-rebuild").onclick = () => { send({ type: "knowledge_rebuild" }); toast(t("docs.rebuild.done")); };
$("#docs-forget").onclick = () => {
  const b = $("#docs-forget");
  if (!b.classList.contains("confirm")) {
    b.classList.add("confirm"); b.textContent = t("docs.forget.confirm");
    forgetArmed = setTimeout(() => { b.classList.remove("confirm"); b.textContent = t("docs.forget"); }, 3000);
    return;
  }
  clearTimeout(forgetArmed); b.classList.remove("confirm"); b.textContent = t("docs.forget");
  send({ type: "knowledge_forget" }); toast(t("docs.forget.done"));
};
// «try a question»: what she would find for it, with the page and how well it answers
$("#docs-ask").onsubmit = e => {
  e.preventDefault();
  const q = $("#docs-q").value.trim(); if (!q) return;
  $("#docs-hits").innerHTML = ""; $("#docs-nohits").hidden = false; $("#docs-nohits").textContent = t("docs.try.searching");
  send({ type: "knowledge_search", query: q });
};
function renderHits(m) {
  $("#docs-nohits").hidden = m.hits.length > 0;
  $("#docs-nohits").textContent = t("docs.try.none");
  $("#docs-hits").innerHTML = m.hits.map(h => `<li data-path="${esc(h.path)}">
    <span class="text"><b>${esc(base(h.path))}</b>${h.pages > 1 ? " · " + t("docs.page", { n: h.page }) : ""}<br><span class="quote">${esc(h.text)}</span></span>
    <span class="tools"><button class="icon-btn" data-do="open" title="${t("docs.open")}">${SVG.open}</button></span>
    <span class="meta"><span class="tag on">${Math.round(h.score * 100)}%</span><span>${t("docs.try.how", { w: Math.round(h.words * 100), m: Math.round(h.meaning * 100) })}</span></span></li>`).join("");
}
$("#docs-hits").onclick = e => { const b = e.target.closest("button[data-do=open]"); if (b) send({ type: "knowledge_open", path: b.closest("li").dataset.path }); };

// ---------- notes ----------
let notes = [];
function renderNotes() {
  const q = $("#note-search").value.trim().toLowerCase();
  const shown = notes.filter(n => !q || n.text.toLowerCase().includes(q));
  $("#note-count").textContent = notes.length ? t("memory.count", { n: shown.length, total: notes.length }) : "";
  $("#note-empty").hidden = notes.length > 0;
  $("#note-list").innerHTML = shown.map(n => `
    <li data-id="${n.id}">
      <span class="text">${esc(n.text)}</span>
      <span class="tools"><button class="icon-btn" data-do="edit" title="${t("memory.edit")}">${SVG.edit}</button><button class="icon-btn del" data-do="del" title="${t("notes.delete")}">${SVG.del}</button></span>
      <span class="meta"><span>${day(n.created)}</span></span>
    </li>`).join("");
}
$("#note-search").oninput = renderNotes;
$("#note-list").onclick = e => {
  const b = e.target.closest("button"); if (!b) return;
  const li = b.closest("li"), id = li.dataset.id;
  if (b.dataset.do === "del") send({ type: "notes_delete", id });
  if (b.dataset.do === "edit") {
    const el = li.querySelector(".text");
    el.contentEditable = "true"; el.focus();
    getSelection().selectAllChildren(el); getSelection().collapseToEnd();
    const done = keep => {
      el.contentEditable = "false"; el.onblur = el.onkeydown = null;
      const text = el.textContent.trim();
      if (keep && text && text !== notes.find(n => n.id === id)?.text) send({ type: "notes_update", id, text });
      else renderNotes();
    };
    el.onkeydown = ev => { if (ev.key === "Enter") { ev.preventDefault(); done(true); } if (ev.key === "Escape") done(false); };
    el.onblur = () => done(true);
  }
};
$("#note-add").onsubmit = e => {
  e.preventDefault();
  const text = $("#note-new").value.trim(); if (!text) return;
  send({ type: "notes_add", text }); $("#note-new").value = ""; toast(t("notes.added"));
};

// ---------- activity ----------
let activityItems = [];
function renderActivity(items) {
  activityItems = items;
  $("#act-empty").hidden = items.length > 0;
  // «undo» reaches the last thing that can be undone, within half an hour, if nothing was undone after it
  const recent = items.filter(a => Date.now() / 1000 - a.t < 1800);
  const firstUndo = recent.findIndex(a => a.what === "undo");
  const undoable = recent.slice(0, firstUndo < 0 ? undefined : firstUndo).find(a => a.undoable && a.ok !== false);
  let lastDay = "";
  $("#act-list").innerHTML = items.map(a => {
    const d = day(a.t), head = d !== lastDay ? `<li class="day">${d}</li>` : "";
    lastDay = d;
    const time = new Date(a.t * 1000).toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" });
    const via = a.via ? t(a.via === "settings" && a.kind === "tool" ? "via.settings2" : "via." + a.via) : "";
    const what = a.kind === "tool" && a.what !== "undo" ? toolTitle(a.what) : t("act." + a.what);
    const undo = a === undoable ? ` <button class="btn undo" data-undo>${t("act.do_undo")}</button>` : "";
    return `${head}<li class="${a.ok === false ? "bad" : ""}"><span class="when">${time}</span><span class="what"><b>${esc(what)}</b>${a.text ? ` · ${esc(a.text)}` : ""} <span class="meta">${via.startsWith("via.") ? "" : esc(via)}</span>${undo}</span></li>`;
  }).join("");
}
$("#act-list").onclick = e => { if (e.target.closest("[data-undo]")) send({ type: "undo_last" }); };
const refreshLists = () => { send({ type: "memory_list" }); send({ type: "notes_list" }); send({ type: "activity_list" }); };

// ---------- connection to the core ----------
function connect() {
  // the app's pages come from echo://; in a browser, from the core itself (same address)
  ws = new WebSocket(location.protocol.startsWith("http") ? `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}` : "ws://127.0.0.1:8770");
  ws.onopen = () => {
    $("#offline").hidden = true;
    send({ type: "list_devices" }); send({ type: "list_models" }); send({ type: "tools_list" }); send({ type: "web_info" }); send({ type: "kdesktop_state" }); send({ type: "knowledge_state" }); send({ type: "knowledge_files", text: "", filter: "all" });
    send({ type: "custom_list" }); send({ type: "mcp_list" }); send({ type: "secrets_list" }); send({ type: "core_autostart" });
    refreshLists();
  };
  ws.onclose = () => { $("#offline").hidden = false; setTimeout(connect, 2000); };
  ws.onmessage = ev => {
    const m = JSON.parse(ev.data);
    // the canceller may have changed; a tool's risk may have been changed from another window
    if (m.type === "config") { send({ type: "list_devices" }); send({ type: "tools_list" }); }
    // the monitors: the app knows them; a browser gets them from the core (the app's screen sent them)
    if (!shell && (m.type === "hello" || m.type === "displays") && m.displays?.length) { monitors = m.displays; fillMonitors(); if (cfg) fill(); }
    if (m.type === "web_info") { web = m; renderWeb(); }
    if (m.type === "knowledge_state") {
      const was = docs.done + "/" + docs.phase; docs = m; renderDocs();
      if (was !== m.done + "/" + m.phase) { clearTimeout(fsearchT); fsearchT = setTimeout(askFiles, 600); }    // the list follows the reading
    }
    if (m.type === "knowledge_files") { docFiles = m; renderDocs(); renderDocFiles(); }
    if (m.type === "knowledge_check") onCheck(m);
    if (m.type === "knowledge_found") renderHits(m);
    if (m.type === "kdesktop") { kd = m; renderKd(); }
    if (m.type === "kdesktop_paired") {
      $("#kd-pair-form button").disabled = false;
      if (m.error) kdError(m.error); else { $("#kd-code").value = ""; $("#kd-err").hidden = true; toast(t("kd.paired")); }
    }
    if (m.type === "hello" || m.type === "config") {
      cfg = m.config;
      if (setLang(cfg.ui?.language ?? "es")) relabel(); else applyI18n(document, { name: avatarName() });
      fill(); renderPresets(); renderKd();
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
    if (m.type === "notes") { notes = m.items; renderNotes(); }
    if (m.type === "memories_changed") refreshLists();
    if (m.type === "activity") renderActivity(m.items);
    if (m.type === "tools") { tools = m.items; renderTools(); renderActivity(activityItems); }
    if (m.type === "custom_tools") { customFiles = m.files; renderCustom(); send({ type: "tools_list" }); }
    if (m.type === "mcp") { mcpServers = m.servers; renderMcp(); send({ type: "tools_list" }); }
    if (m.type === "mcp_imported") toast(m.count ? t("mcp.imported", { n: m.count }) : t("mcp.none"));
    if (m.type === "secrets") { secretNames = m.names; renderSecrets(); }
    if (m.type === "core_autostart") $("#core-autostart").classList.toggle("on", !!m.on);
    if (m.type === "tool_result") {
      const pre = document.querySelector(`.tool[data-name="${m.name}"] pre`);
      if (pre) { pre.hidden = false; pre.textContent = m.text; pre.classList.toggle("err", m.text.startsWith("Error")); }
    }
    if (m.type === "undone") toast(m.text ? t("act.undone") : t("act.nothing_undo"));
  };
}

(async () => {
  monitors = await shell?.displays?.() ?? [];
  relabel();
  connect();
})();

// ---- the face cards: each face drawn live (the same code as the screen), going through a few moods and talking now and then
const PREVIEW_MOODS = [["happy", 0], ["neutral", 1], ["surprised", 0], ["teasing", 1], ["thinking", 0], ["tender", 1], ["excited", 1], ["doubtful", 0]];
async function facePreviews() {
  const mods = { screen: () => import("./faces/screenface.js").then(m => m.ScreenFace), orb: () => import("./faces/orbface.js").then(m => m.OrbFace),
    plasma: () => import("./faces/classicorb.js").then(m => m.ClassicOrbFace) };
  const live = [];
  for (const box of $$(".face-preview")) {
    const speaker = { speaking: false, energy: 0, weights: { aa: 0, ih: 0, ou: 0, ee: 0, oh: 0 } };
    try {
      const face = new (await mods[box.dataset.face]())(box, speaker);
      face.scale = box.dataset.face === "screen" ? 1.55 : 1.3;
      face.setState("listening");
      live.push({ box, face, speaker });
    } catch { box.remove(); }
  }
  if (!live.length) return;
  let last = performance.now();
  (function loop(now) {
    requestAnimationFrame(loop);
    const dt = Math.min(0.1, (now - last) / 1000); last = now;
    const t = now / 1000, [mood, talks] = PREVIEW_MOODS[Math.floor(t / 2.8) % PREVIEW_MOODS.length];
    for (const { box, face, speaker } of live) {
      if (!box.offsetParent) continue;                           // its page isn't showing: nothing to draw
      if (face.f.emotion !== mood) { face.setEmotion(mood); face.setState(mood === "thinking" ? "thinking" : "listening"); }
      const r = box.getBoundingClientRect();
      if (Math.abs(r.width - face.w) > 1 || Math.abs(r.height - face.h) > 1) face.resize();
      const on = !!talks && t % 2.8 < 2.2;
      speaker.speaking = on;
      speaker.energy = on ? Math.max(0, 0.5 + 0.5 * Math.sin(t * 16) * Math.sin(t * 5.1)) : 0;
      const v = ["aa", "ih", "ou", "ee", "oh"][Math.floor(t * 6) % 5];
      for (const w in speaker.weights) speaker.weights[w] += ((w === v ? speaker.energy : 0) - speaker.weights[w]) * 0.3;
      face.update(dt);
    }
  })(last);
}
facePreviews();
