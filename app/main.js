// Echo app: the avatar's screen. Full screen on a chosen monitor, or floating over the desktop.
// Starts the core (Python) if it isn't running, and stops it on exit.
const { app, BrowserWindow, Tray, Menu, nativeImage, ipcMain, screen, protocol, net } = require("electron");
const path = require("path");
const fs = require("fs");
const netMod = require("net");
const { spawn, execFile } = require("child_process");
const { pathToFileURL } = require("url");

const ROOT = path.resolve(__dirname, "..");
const WEB = path.join(ROOT, "ui");                   // pages
const CORE = path.join(ROOT, "core");
const CONFIG = path.join(ROOT, "config", "config.json");
const STATE_FILE = path.join(app.getPath("userData"), "window.json");

protocol.registerSchemesAsPrivileged([
  { scheme: "echo", privileges: { standard: true, secure: true, supportFetchAPI: true, corsEnabled: true, stream: true } },
]);
if (!app.requestSingleInstanceLock()) app.quit();

let win, settingsWin, tray, core, display, state, quitting = false;

const readJson = (f, d) => { try { return JSON.parse(fs.readFileSync(f, "utf8")); } catch { return d; } };
const DISPLAY_DEFAULT = { face: "screen", mode: "screen", monitor: 1, desktop_size: 520 };
function loadDisplay() { return { ...DISPLAY_DEFAULT, ...(readJson(CONFIG, {}).display || {}) }; }
function saveState() {
  if (win && !win.isDestroyed() && display.mode === "desktop") state.desktopBounds = win.getBounds();
  if (win && !win.isDestroyed() && display.mode === "window" && !win.isMaximized() && !win.isMinimized()) state.windowBounds = win.getBounds();
  if (win && !win.isDestroyed() && display.mode === "window") state.windowMaximized = win.isMaximized();
  fs.mkdirSync(path.dirname(STATE_FILE), { recursive: true });
  fs.writeFileSync(STATE_FILE, JSON.stringify(state));
}

// ---------- core process ----------
function portOpen(port) {
  return new Promise(res => { const s = netMod.connect(port, "127.0.0.1", () => { s.end(); res(true); }); s.on("error", () => res(false)); });
}
async function startCore() {
  if (await portOpen(8770)) return;                      // already running (started by hand)
  fs.mkdirSync(path.join(ROOT, "logs"), { recursive: true });
  const out = fs.openSync(path.join(ROOT, "logs", "core.out"), "a");
  core = spawn("uv", ["run", "python", "-m", "echo.server"], {
    cwd: CORE, windowsHide: true, stdio: ["ignore", out, out], env: { ...process.env, PYTHONIOENCODING: "utf-8" },
  });
  core.on("exit", code => { core = null; if (!quitting) console.log("core exited", code); });
}
// Asks the core to close by itself first (it puts other programs' volume back), and only then kills it.
function stopCore() {
  const proc = core; core = null;
  if (!proc?.pid) return Promise.resolve();
  return new Promise(resolve => {
    const kill = () => { execFile("taskkill", ["/PID", String(proc.pid), "/T", "/F"], () => resolve()); };
    const timer = setTimeout(kill, 2500);
    proc.once("exit", () => { clearTimeout(timer); kill(); });
    try {
      const ws = new WebSocket("ws://127.0.0.1:8770");
      ws.onopen = () => ws.send(JSON.stringify({ type: "shutdown" }));
      ws.onerror = () => {};
    } catch { /* no WebSocket: the timer kills it */ }
  });
}

// ---------- windows ----------
function pageUrl() { return `echo://app/index.html?mode=${display.mode}`; }
const webPrefs = { preload: path.join(__dirname, "preload.js"), backgroundThrottling: false, autoplayPolicy: "no-user-gesture-required" };

function createWindow() {
  if (win && !win.isDestroyed()) { win.removeAllListeners("closed"); win.destroy(); }
  const displays = screen.getAllDisplays();
  if (display.mode === "screen") {
    const d = displays[Math.min(display.monitor, displays.length - 1)] || screen.getPrimaryDisplay();
    win = new BrowserWindow({ ...d.bounds, frame: false, backgroundColor: "#04070d", title: "Echo", autoHideMenuBar: true, webPreferences: webPrefs });
    win.setBounds(d.bounds);
    win.setFullScreen(true);
  } else if (display.mode === "window") {
    // a normal window: resizable, with Echo's own title bar (Windows draws the buttons over it)
    const d = displays[Math.min(display.monitor, displays.length - 1)] || screen.getPrimaryDisplay(), wa = d.workArea;
    const w = Math.min(1280, wa.width - 80), h = Math.min(760, wa.height - 80);
    const b = state.windowBounds && displays.some(x => contains(x.workArea, state.windowBounds))
      ? state.windowBounds : { width: w, height: h, x: Math.round(wa.x + (wa.width - w) / 2), y: Math.round(wa.y + (wa.height - h) / 2) };
    win = new BrowserWindow({
      ...b, minWidth: 640, minHeight: 400, title: "Echo", backgroundColor: "#04070d", autoHideMenuBar: true,
      titleBarStyle: "hidden", titleBarOverlay: { color: "#00000000", symbolColor: "#7fdcff", height: 36 }, webPreferences: webPrefs,
    });
    if (state.windowMaximized) win.maximize();
    win.on("resized", saveState); win.on("moved", saveState); win.on("maximize", saveState); win.on("unmaximize", saveState);
  } else {
    const wa = screen.getPrimaryDisplay().workArea, size = display.desktop_size;
    const b = state.desktopBounds || { width: size, height: size, x: wa.x + wa.width - size - 40, y: wa.y + wa.height - size };
    win = new BrowserWindow({
      ...b, transparent: true, frame: false, resizable: false, hasShadow: false, alwaysOnTop: true, skipTaskbar: true,
      backgroundColor: "#00000000", title: "Echo", webPreferences: webPrefs,
    });
    win.setAlwaysOnTop(true, "screen-saver");
    win.setIgnoreMouseEvents(true, { forward: true });
    win.on("moved", saveState);
  }
  win.loadURL(pageUrl());
  win.webContents.on("console-message", e => { if (e.level === "error") console.log("[page]", e.message); });
  win.on("closed", () => { win = null; });
}

function contains(area, b) {
  const cx = b.x + b.width / 2, cy = b.y + b.height / 2;
  return cx >= area.x && cx <= area.x + area.width && cy >= area.y && cy <= area.y + area.height;
}

function openSettings() {
  if (settingsWin && !settingsWin.isDestroyed()) { settingsWin.focus(); return; }
  settingsWin = new BrowserWindow({
    width: 980, height: 760, minWidth: 820, minHeight: 560, title: "Echo · Ajustes", autoHideMenuBar: true, backgroundColor: "#04070d",
    titleBarStyle: "hidden", titleBarOverlay: { color: "#04070d", symbolColor: "#7fdcff", height: 40 },
    webPreferences: { preload: path.join(__dirname, "preload.js") },
  });
  settingsWin.loadURL("echo://app/settings.html");
}

function applyDisplay(patch) {
  const before = { ...display };
  display = { ...display, ...(patch || {}) };
  if (display.mode === "desktop" && before.desktop_size !== display.desktop_size && state.desktopBounds) {
    state.desktopBounds = { ...state.desktopBounds, width: display.desktop_size, height: display.desktop_size };
  }
  const rebuild = before.mode !== display.mode || before.monitor !== display.monitor ||
    (display.mode === "desktop" && before.desktop_size !== display.desktop_size);
  if (rebuild) createWindow();
  refreshTray();
}

// ---------- tray ----------
function trayIcon() {
  const n = 16, buf = Buffer.alloc(n * n * 4);
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
    const d = Math.hypot(x - 7.5, y - 7.5), i = (y * n + x) * 4;
    if ((d < 7.5 && d > 4.5) || d < 2.2) { buf[i] = 0xff; buf[i + 1] = 0xe0; buf[i + 2] = 0x46; buf[i + 3] = 255; } // BGRA cyan
  }
  return nativeImage.createFromBitmap(buf, { width: n, height: n });
}
function toggleWin() { if (!win) createWindow(); else if (win.isVisible()) win.hide(); else { win.show(); win.focus(); } }
function sendPage(cmd) { win?.webContents.send("cmd", cmd); }
function setCfg(patch) { sendPage({ type: "set_config", patch }); if (patch.display) applyDisplay(patch.display); }
// tray / right-click menu, in the interface's language (config ui.language)
const MENU = {
  es: { show: "Mostrar / ocultar", write: "Escribirle…", screen: "Pantalla completa", window: "Ventana", desktop: "Sobre el escritorio",
        face1: "Cara 1 · pantalla", face2: "Cara 2 · núcleo", mute: "Silenciar / activar micro", settings: "Ajustes…",
        restart: "Reiniciar el núcleo", language: "Idioma", quit: "Salir" },
  en: { show: "Show / hide", write: "Write to her…", screen: "Full screen", window: "Window", desktop: "On the desktop",
        face1: "Face 1 · screen", face2: "Face 2 · core", mute: "Mute / unmute mic", settings: "Settings…",
        restart: "Restart the core", language: "Language", quit: "Quit" },
};
let uiLang = readJson(CONFIG, {}).ui?.language || "es";
const T = k => (MENU[uiLang] ?? MENU.es)[k];

function menuTemplate() {
  const mode = m => ({ label: T(m), type: "radio", checked: display.mode === m, click: () => setCfg({ display: { mode: m } }) });
  return [
    { label: T("show"), click: toggleWin },
    { label: T("write"), click: () => { win?.show(); win?.focus(); sendPage({ type: "open_input" }); } },
    { type: "separator" },
    mode("screen"), mode("window"), mode("desktop"),
    { type: "separator" },
    { label: T("face1"), type: "radio", checked: display.face === "screen", click: () => setCfg({ display: { face: "screen" } }) },
    { label: T("face2"), type: "radio", checked: display.face === "orb", click: () => setCfg({ display: { face: "orb" } }) },
    { type: "separator" },
    { label: T("mute"), click: () => sendPage({ type: "toggle_mute" }) },
    { label: T("settings"), click: openSettings },
    { label: T("language"), submenu: [["es", "Español"], ["en", "English"]].map(([code, name]) => ({
      label: name, type: "radio", checked: uiLang === code, click: () => sendPage({ type: "set_config", patch: { ui: { language: code } } }) })) },
    { label: T("restart"), click: async () => { await stopCore(); setTimeout(startCore, 500); } },
    { type: "separator" },
    { label: T("quit"), click: () => app.quit() },
  ];
}
function refreshTray() { tray?.setContextMenu(Menu.buildFromTemplate(menuTemplate())); }

// ---------- IPC from the pages ----------
ipcMain.on("hit", (_e, over) => { if (display.mode === "desktop") win?.setIgnoreMouseEvents(!over, { forward: true }); });
ipcMain.on("move-to", (_e, { x, y }) => { const b = win.getBounds(); win.setBounds({ ...b, x: Math.round(x), y: Math.round(y) }); });
ipcMain.handle("bounds", () => win.getBounds());
ipcMain.on("scale", (_e, k) => {
  const b = win.getBounds(), w = Math.round(Math.max(220, Math.min(1000, b.width * k)));
  win.setBounds({ x: Math.round(b.x + (b.width - w) / 2), y: b.y + b.height - w, width: w, height: w });
  saveState();
});
ipcMain.on("drag-end", saveState);
ipcMain.on("hide", () => win?.hide());
ipcMain.handle("displays", () => screen.getAllDisplays().map(d => ({ width: d.bounds.width, height: d.bounds.height, primary: d.id === screen.getPrimaryDisplay().id })));
ipcMain.on("apply-display", (_e, patch) => applyDisplay(patch));
ipcMain.on("menu", () => Menu.buildFromTemplate(menuTemplate()).popup({ window: win }));
ipcMain.on("settings", openSettings);
// F and the HUD button: full screen <-> window (from the floating mode, back to the window)
ipcMain.on("toggle-mode", () => setCfg({ display: { mode: display.mode === "screen" ? "window" : "screen" } }));
ipcMain.on("config", (_e, cfg) => {
  if (cfg?.display) display = { ...display, face: cfg.display.face };
  if (cfg?.ui?.language) uiLang = cfg.ui.language;
  refreshTray();
});

app.whenReady().then(async () => {
  protocol.handle("echo", req => {
    const rel = decodeURIComponent(new URL(req.url).pathname).replace(/^\/+/, "");
    const file = path.join(WEB, rel);
    if (!file.startsWith(WEB)) return new Response("forbidden", { status: 403 });
    return net.fetch(pathToFileURL(file).toString());
  });
  state = readJson(STATE_FILE, {});
  display = loadDisplay();
  await startCore();
  createWindow();
  tray = new Tray(trayIcon());
  tray.setToolTip("Echo");
  tray.on("click", toggleWin);
  refreshTray();
  // global cursor for the desktop mode's click-through
  setInterval(() => {
    if (!win || win.isDestroyed() || display.mode !== "desktop") return;
    const p = screen.getCursorScreenPoint(), b = win.getBounds();
    win.webContents.send("cursor", { x: p.x - b.x, y: p.y - b.y, w: b.width, h: b.height });
  }, 33);
});
app.on("second-instance", () => { win?.show(); win?.focus(); });
app.on("window-all-closed", () => {});           // lives in the tray
app.on("before-quit", async e => {
  if (quitting) return;
  quitting = true; e.preventDefault();
  saveState();
  await stopCore();
  app.exit(0);
});
