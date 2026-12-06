// Echo app: the avatar's screen. Full screen on a chosen monitor, or floating over the desktop.
// Starts the core (Python) if it isn't running, and stops it on exit.
const { app, BrowserWindow, Tray, Menu, nativeImage, ipcMain, screen, protocol, net, globalShortcut, dialog, shell: desktop } = require("electron");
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
// --quit (EchoClose.vbs) tells the running instance to quit; with none running there is nothing to do
const QUIT_ARG = process.argv.includes("--quit");
if (!app.requestSingleInstanceLock()) app.quit();
else if (QUIT_ARG) app.exit(0);

let win, settingsWin, tray, core, display, state, quitting = false;

const readJson = (f, d) => { try { return JSON.parse(fs.readFileSync(f, "utf8")); } catch { return d; } };
const DISPLAY_DEFAULT = { face: "screen", mode: "screen", monitor: 1, desktop_size: 520 };
function loadDisplay() { return { ...DISPLAY_DEFAULT, ...(readJson(CONFIG, {}).display || {}) }; }
// Ajustes › General (config «app»): how the program itself behaves
const APP_DEFAULT = { autostart: false, start_hidden: false, show_on_speak: true, close_to_tray: true,
                      hotkey_toggle: "Ctrl+Alt+E", hotkey_talk: "Ctrl+Alt+Space" };
let appCfg = { ...APP_DEFAULT, ...(readJson(CONFIG, {}).app || {}) };
let startHidden = appCfg.start_hidden || process.argv.includes("--hidden");

function applyAppSettings() {
  // start with Windows: Electron with this app folder (as Echo.vbs does), hidden if so chosen
  app.setLoginItemSettings({ openAtLogin: !!appCfg.autostart, path: process.execPath, args: [path.resolve(__dirname), "--autostart"] });
  globalShortcut.unregisterAll();
  const bind = (keys, fn) => {
    if (!keys) return;
    try { if (!globalShortcut.register(keys, fn)) console.log("[hotkey] taken by another program:", keys); }
    catch (e) { console.log("[hotkey] not valid:", keys, e.message); }
  };
  bind(appCfg.hotkey_toggle, toggleWin);
  bind(appCfg.hotkey_talk, () => { sendPage({ type: "talk" }); });
}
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
    const timer = setTimeout(kill, 5000);     // it puts volumes back and frees its model first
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
    win = new BrowserWindow({ ...d.bounds, show: !startHidden, frame: false, backgroundColor: "#04070d", title: "Echo", autoHideMenuBar: true, webPreferences: webPrefs });
    win.setBounds(d.bounds);
    win.setFullScreen(true);
  } else if (display.mode === "window") {
    // a normal window: resizable, with Echo's own title bar (Windows draws the buttons over it)
    const d = displays[Math.min(display.monitor, displays.length - 1)] || screen.getPrimaryDisplay(), wa = d.workArea;
    const w = Math.min(1280, wa.width - 80), h = Math.min(760, wa.height - 80);
    const b = state.windowBounds && displays.some(x => contains(x.workArea, state.windowBounds))
      ? state.windowBounds : { width: w, height: h, x: Math.round(wa.x + (wa.width - w) / 2), y: Math.round(wa.y + (wa.height - h) / 2) };
    win = new BrowserWindow({
      ...b, show: !startHidden, minWidth: 640, minHeight: 400, title: "Echo", backgroundColor: "#04070d", autoHideMenuBar: true,
      titleBarStyle: "hidden", titleBarOverlay: { color: "#00000000", symbolColor: "#7fdcff", height: 36 }, webPreferences: webPrefs,
    });
    if (state.windowMaximized) win.maximize();
    win.on("resized", saveState); win.on("moved", saveState); win.on("maximize", saveState); win.on("unmaximize", saveState);
  } else {
    const wa = screen.getPrimaryDisplay().workArea, size = display.desktop_size;
    const b = state.desktopBounds || { width: size, height: size, x: wa.x + wa.width - size - 40, y: wa.y + wa.height - size };
    win = new BrowserWindow({
      ...b, show: !startHidden, transparent: true, frame: false, resizable: false, hasShadow: false, alwaysOnTop: true, skipTaskbar: true,
      backgroundColor: "#00000000", title: "Echo", webPreferences: webPrefs,
    });
    win.setAlwaysOnTop(true, "screen-saver");
    win.setIgnoreMouseEvents(true, { forward: true });
    win.on("moved", saveState);
  }
  // a new window (another mode, another monitor) takes the keyboard, so F, T, M… work at once
  if (!startHidden) win.webContents.once("did-finish-load", () => { if (win && !win.isDestroyed() && win.isVisible()) win.focus(); });
  startHidden = false;
  win.loadURL(pageUrl());
  // closing the window keeps Echo in the tray (or quits, if so chosen)
  win.on("close", e => { if (!quitting && appCfg.close_to_tray) { e.preventDefault(); win.hide(); } else if (!quitting) app.quit(); });
  win.webContents.on("console-message", e => { if (e.level === "error") console.log("[page]", e.message); });
  win.on("closed", () => { win = null; });
  win.on("show", refreshTray); win.on("hide", refreshTray);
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
function toggleWin() { if (!win) createWindow(); else if (win.isVisible()) win.hide(); else { win.show(); win.focus(); } refreshTray(); }
function sendPage(cmd) { win?.webContents.send("cmd", cmd); }
// the change goes to the core, which saves it and tells every page (this one too): the window follows from there
function setCfg(patch) { sendPage({ type: "set_config", patch }); }
// tray / right-click menu, in the interface's language (config ui.language)
const MENU = {
  es: { show: "Mostrar", hide: "Ocultar", write: "Escribirle…", screen: "Pantalla completa", window: "Ventana", desktop: "Sobre el escritorio",
        face1: "Cara 1 · pantalla", face2: "Cara 2 · núcleo", face3: "Cara 3 · núcleo clásico", mute: "Silenciar el micro", unmute: "Activar el micro", settings: "Ajustes…",
        restart: "Reiniciar el núcleo", language: "Idioma", quit: "Salir" },
  en: { show: "Show", hide: "Hide", write: "Write to her…", screen: "Full screen", window: "Window", desktop: "On the desktop",
        face1: "Face 1 · screen", face2: "Face 2 · core", face3: "Face 3 · classic core", mute: "Mute the mic", unmute: "Unmute the mic", settings: "Settings…",
        restart: "Restart the core", language: "Language", quit: "Quit" },
};
let uiLang = readJson(CONFIG, {}).ui?.language || "es";
let micMuted = !!readJson(CONFIG, {}).mic?.muted;
const T = k => (MENU[uiLang] ?? MENU.es)[k];

function menuTemplate() {
  const mode = m => ({ label: T(m), type: "radio", checked: display.mode === m, click: () => setMode(m) });
  return [
    { label: T(win && !win.isDestroyed() && win.isVisible() ? "hide" : "show"), click: toggleWin },
    { label: T("write"), click: () => { win?.show(); win?.focus(); sendPage({ type: "open_input" }); } },
    { type: "separator" },
    mode("screen"), mode("window"), mode("desktop"),
    { type: "separator" },
    { label: T("face1"), type: "radio", checked: display.face === "screen", click: () => setCfg({ display: { face: "screen" } }) },
    { label: T("face2"), type: "radio", checked: display.face === "orb", click: () => setCfg({ display: { face: "orb" } }) },
    { label: T("face3"), type: "radio", checked: display.face === "plasma", click: () => setCfg({ display: { face: "plasma" } }) },
    { type: "separator" },
    { label: T(micMuted ? "unmute" : "mute"), click: () => sendPage({ type: "toggle_mute" }) },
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
ipcMain.on("menu", () => Menu.buildFromTemplate(menuTemplate()).popup({ window: win }));
ipcMain.on("settings", openSettings);
// F and the HUD button: full screen <-> window (from the floating mode, back to the window). Full screen goes to the
// monitor the window is on now, not always the same one
function setMode(m) {
  if (m !== "screen") return setCfg({ display: { mode: m } });
  const here = win && !win.isDestroyed() ? screen.getDisplayMatching(win.getBounds()) : screen.getPrimaryDisplay();
  const monitor = Math.max(0, screen.getAllDisplays().findIndex(d => d.id === here.id));
  setCfg({ display: { mode: "screen", monitor } });
}
ipcMain.on("toggle-mode", () => setMode(display.mode === "screen" ? "window" : "screen"));
ipcMain.on("set-mode", (_e, m) => { if (["screen", "window", "desktop"].includes(m)) setMode(m); });
ipcMain.on("quit", () => app.quit());
ipcMain.on("restart-core", async () => { await stopCore(); setTimeout(startCore, 500); });
// the core's settings, as the screen page receives them: from the app, the settings or a browser
ipcMain.on("config", (_e, cfg) => {
  if (cfg?.display) applyDisplay(cfg.display);
  if (cfg?.ui?.language) uiLang = cfg.ui.language;
  micMuted = !!cfg?.mic?.muted;
  const next = { ...APP_DEFAULT, ...(cfg?.app || {}) };
  if (JSON.stringify(next) !== JSON.stringify(appCfg)) { appCfg = next; applyAppSettings(); }
  refreshTray();
});
// she starts talking while hidden: show her (without taking the focus from what you are doing)
ipcMain.on("speaking", () => { if (appCfg.show_on_speak && win && !win.isDestroyed() && !win.isVisible()) win.showInactive(); });
// «open in the browser» (Ajustes › General): only Echo's own page on this PC
// Ajustes › Lo que sabe: folders chosen with Windows' own dialog
ipcMain.handle("pick-folders", async e => {
  const r = await dialog.showOpenDialog(BrowserWindow.fromWebContents(e.sender), { properties: ["openDirectory", "multiSelections"] });
  return r.canceled ? [] : r.filePaths;
});
ipcMain.handle("pick-files", async e => {
  const r = await dialog.showOpenDialog(BrowserWindow.fromWebContents(e.sender), { properties: ["openFile", "multiSelections"] });
  return r.canceled ? [] : r.filePaths;
});
ipcMain.on("open-url", (_e, url) => { if (/^http:\/\/localhost:\d+\/$/.test(url)) desktop.openExternal(url); });
ipcMain.on("hotkeys-pause", (_e, on) => { if (on) globalShortcut.unregisterAll(); else applyAppSettings(); });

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
  applyAppSettings();
  // global cursor for the desktop mode's click-through
  setInterval(() => {
    if (!win || win.isDestroyed() || display.mode !== "desktop") return;
    const p = screen.getCursorScreenPoint(), b = win.getBounds();
    win.webContents.send("cursor", { x: p.x - b.x, y: p.y - b.y, w: b.width, h: b.height });
  }, 33);
});
app.on("second-instance", (_e, argv) => {
  if (argv.includes("--quit")) return app.quit();
  win?.show(); win?.focus();
});
app.on("window-all-closed", () => {});           // lives in the tray
app.on("will-quit", () => globalShortcut.unregisterAll());
app.on("before-quit", async e => {
  if (quitting) return;
  quitting = true; e.preventDefault();
  saveState();
  await stopCore();
  app.exit(0);
});
