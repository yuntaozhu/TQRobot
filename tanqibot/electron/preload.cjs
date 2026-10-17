const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("tanqi", {
  connectBumi: () => ipcRenderer.invoke("tanqi:connectBumi"),
  bumiFetch: (payload) => ipcRenderer.invoke("tanqi:bumiFetch", payload),
  procLogs: () => ipcRenderer.invoke("tanqi:procLogs"),
  appendLog: (payload) => ipcRenderer.invoke("tanqi:appendLog", payload),
  logInfo: () => ipcRenderer.invoke("tanqi:logInfo"),
  courseInfo: () => ipcRenderer.invoke("tanqi:courseInfo"),
  listCourses: () => ipcRenderer.invoke("tanqi:listCourses"),
  getClassroom: () => ipcRenderer.invoke("tanqi:getClassroom"),
  saveClassroom: (partial) => ipcRenderer.invoke("tanqi:saveClassroom", partial),
  listPrinterPorts: () => ipcRenderer.invoke("tanqi:listPrinterPorts"),
  printerTest: () => ipcRenderer.invoke("tanqi:printerTest"),
  printerPrint: (payload) => ipcRenderer.invoke("tanqi:printerPrint", payload),
  generateImage: (payload) => ipcRenderer.invoke("tanqi:generateImage", payload),
  fetchDataUrl: (url) => ipcRenderer.invoke("tanqi:fetchDataUrl", url),
  deviceChat: (payload) => ipcRenderer.invoke("tanqi:deviceChat", payload),
  deviceVoice: (payload) => ipcRenderer.invoke("tanqi:deviceVoice", payload),
});
