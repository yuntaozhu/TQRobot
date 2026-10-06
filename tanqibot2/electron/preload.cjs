const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("tanqi", {
  connectBumi: () => ipcRenderer.invoke("tanqi:connectBumi"),
  bumiFetch: (payload) => ipcRenderer.invoke("tanqi:bumiFetch", payload),
  procLogs: () => ipcRenderer.invoke("tanqi:procLogs"),
});
