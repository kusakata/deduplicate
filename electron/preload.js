"use strict";

const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("vdf", {
  selectFolder: () => ipcRenderer.invoke("dialog:selectFolder"),
  startScan: (options) => ipcRenderer.invoke("scan:start", options),
  cancelScan: () => ipcRenderer.invoke("scan:cancel"),
  deleteFiles: (paths) => ipcRenderer.invoke("files:delete", paths),
  showInFolder: (filePath) => ipcRenderer.invoke("shell:showItem", filePath),
  setLocale: (locale) => ipcRenderer.invoke("app:setLocale", locale),
  getLocale: () => ipcRenderer.invoke("app:getLocale"),
  onProgress: (handler) => {
    const listener = (_event, data) => handler(data);
    ipcRenderer.on("scan:progress", listener);
    return () => ipcRenderer.removeListener("scan:progress", listener);
  },
  onLog: (handler) => {
    const listener = (_event, data) => handler(data);
    ipcRenderer.on("scan:log", listener);
    return () => ipcRenderer.removeListener("scan:log", listener);
  },
  onDone: (handler) => {
    const listener = (_event, data) => handler(data);
    ipcRenderer.on("scan:done", listener);
    return () => ipcRenderer.removeListener("scan:done", listener);
  },
});
