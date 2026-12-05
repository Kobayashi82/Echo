const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("shell", {
  hit: over => ipcRenderer.send("hit", over),
  moveTo: (x, y) => ipcRenderer.send("move-to", { x, y }),
  dragEnd: () => ipcRenderer.send("drag-end"),
  bounds: () => ipcRenderer.invoke("bounds"),
  scale: k => ipcRenderer.send("scale", k),
  hide: () => ipcRenderer.send("hide"),
  displays: () => ipcRenderer.invoke("displays"),
  applyDisplay: patch => ipcRenderer.send("apply-display", patch),
  config: cfg => ipcRenderer.send("config", cfg),
  menu: () => ipcRenderer.send("menu"),
  settings: () => ipcRenderer.send("settings"),
  toggleMode: () => ipcRenderer.send("toggle-mode"),
  speaking: () => ipcRenderer.send("speaking"),
  hotkeysPause: on => ipcRenderer.send("hotkeys-pause", on),
  on: (ch, fn) => ipcRenderer.on(ch, (_e, data) => fn(data)),
});
