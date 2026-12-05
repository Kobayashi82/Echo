// K-Avatar desktop shell: transparent, frameless, always-on-top window that shows one avatar.
// Click-through everywhere except over the character's pixels (decided in the renderer).
const { app, BrowserWindow, Tray, Menu, nativeImage, ipcMain, screen, protocol, net } = require("electron");
const path = require("path");
const fs = require("fs");
const { pathToFileURL } = require("url");

const ROOT = path.resolve(__dirname, "..", "lab"); // shared renderer code + assets (for now)
const STATE_FILE = path.join(app.getPath("userData"), "window.json");

protocol.registerSchemesAsPrivileged([
  { scheme: "kavatar", privileges: { standard: true, secure: true, supportFetchAPI: true, corsEnabled: true, stream: true } },
]);

const AVATARS = [
  { id: "avatar-sample-b", label: "3D · VRoid B" },
  { id: "avatar-sample-a", label: "3D · VRoid A" },
  { id: "Hiyori", label: "Live2D · Hiyori" },
  { id: "Mao", label: "Live2D · Mao" },
];
const EMOTIONS = ["neutral", "happy", "excited", "sad", "angry", "surprised", "thinking", "doubtful", "teasing", "tender"];
const STATES = ["idle", "listening", "thinking", "speaking"];
const pageUrl = () => `kavatar://app/desktop.html?avatar=${encodeURIComponent(state.avatar || "avatar-sample-b")}&frame=${state.frame || "bust"}`;

let win, tray, state;

function loadState() {
  try { return JSON.parse(fs.readFileSync(STATE_FILE, "utf8")); } catch { return {}; }
}
function saveState() {
  if (!win) return;
  state.bounds = win.getBounds();
  fs.mkdirSync(path.dirname(STATE_FILE), { recursive: true });
  fs.writeFileSync(STATE_FILE, JSON.stringify(state));
}

function createWindow() {
  const wa = screen.getPrimaryDisplay().workArea;
  const b = state.bounds || { width: 420, height: 640, x: wa.x + wa.width - 460, y: wa.y + wa.height - 640 };
  win = new BrowserWindow({
    ...b,
    transparent: true, frame: false, resizable: false, hasShadow: false,
    alwaysOnTop: true, skipTaskbar: true, focusable: true,
    backgroundColor: "#00000000",
    webPreferences: { preload: path.join(__dirname, "preload.js"), backgroundThrottling: false, autoplayPolicy: "no-user-gesture-required" },
  });
  win.webContents.on("console-message", e => { if (e.level !== "debug" && e.level !== "info") console.log(`[renderer ${e.level}] ${e.message}`); });
  win.setAlwaysOnTop(true, "screen-saver");
  win.setIgnoreMouseEvents(true, { forward: true });
  win.loadURL(pageUrl());
  win.on("moved", saveState);
  // global cursor for gaze (the window only gets mouse events over itself)
  setInterval(() => {
    if (!win || win.isDestroyed()) return;
    const p = screen.getCursorScreenPoint(), wb = win.getBounds();
    win.webContents.send("cursor", { x: p.x - wb.x, y: p.y - wb.y, w: wb.width, h: wb.height });
  }, 33);
}

function buildTray() {
  const size = 16, buf = Buffer.alloc(size * size * 4);
  for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
    const d = Math.hypot(x - 7.5, y - 7.5), i = (y * size + x) * 4;
    if (d < 7.5) { buf[i] = 0xfe; buf[i + 1] = 0x5a; buf[i + 2] = 0x3d; buf[i + 3] = 255; } // BGRA
  }
  tray = new Tray(nativeImage.createFromBitmap(buf, { width: size, height: size }));
  tray.setToolTip("K-Avatar");
  refreshTray();
}

function refreshTray() {
  const send = (...a) => win?.webContents.send(...a);
  tray.setContextMenu(Menu.buildFromTemplate([
    { label: "Avatar", submenu: AVATARS.map(a => ({
      label: a.label, type: "radio", checked: (state.avatar || "avatar-sample-b") === a.id,
      click: () => { state.avatar = a.id; saveState(); win.loadURL(pageUrl()); },
    })) },
    { label: "Encuadre", submenu: [["bust", "Busto"], ["full", "Cuerpo entero"]].map(([id, label]) => ({
      label, type: "radio", checked: (state.frame || "bust") === id,
      click: () => { state.frame = id; saveState(); win.loadURL(pageUrl()); },
    })) },
    { label: "Animación (3D)", submenu: ["idle", "walk", "dance"].map(a => ({ label: a, click: () => send("anim", a) })) },
    { label: "Estado", submenu: STATES.map(s => ({ label: s, click: () => send("state", s) })) },
    { label: "Hablar", submenu: [1, 2, 3, 4].map(n => ({ label: `Frase ${n}`, click: () => send("say", n - 1) })) },
    { label: "Emoción", submenu: EMOTIONS.map(e => ({ label: e, click: () => send("emotion", e) })) },
    { type: "separator" },
    { label: "Tamaño normal", click: () => { const b = win.getBounds(); win.setBounds({ ...b, width: 420, height: 640 }); saveState(); } },
    { label: "Herramientas de desarrollo", click: () => win.webContents.openDevTools({ mode: "detach" }) },
    { type: "separator" },
    { label: "Salir", click: () => app.quit() },
  ]));
}

ipcMain.on("hit", (_e, over) => win?.setIgnoreMouseEvents(!over, { forward: true }));
ipcMain.on("move-to", (_e, { x, y }) => { const b = win.getBounds(); win.setBounds({ ...b, x: Math.round(x), y: Math.round(y) }); });
ipcMain.handle("bounds", () => win.getBounds());
ipcMain.on("scale", (_e, k) => {
  const b = win.getBounds();
  const w = Math.round(Math.max(200, Math.min(1200, b.width * k))), h = Math.round(w * 640 / 420);
  win.setBounds({ x: Math.round(b.x + (b.width - w) / 2), y: b.y + b.height - h, width: w, height: h }); // keep feet in place
  saveState();
});
ipcMain.on("drag-end", saveState);

app.whenReady().then(() => {
  protocol.handle("kavatar", req => {
    const rel = decodeURIComponent(new URL(req.url).pathname).replace(/^\/+/, "");
    const file = path.join(ROOT, rel);
    if (!file.startsWith(ROOT)) return new Response("forbidden", { status: 403 });
    return net.fetch(pathToFileURL(file).toString());
  });
  state = loadState();
  createWindow();
  buildTray();
});
app.on("window-all-closed", () => app.quit());
