const { app, BrowserWindow, ipcMain } = require("electron");
const path = require("path");
const fs = require("fs");
const { spawn } = require("child_process");
const http = require("http");
const classroom = require("./classroom.cjs");
const doubaoTts = require("./doubaoTts.cjs");
const courseRoot = require("./courseRoot.cjs");
const tqLog = require("./tqLog.cjs");
const { sendFileWithRange } = require("./httpRange.cjs");

let mainWindow = null;
let child = null;
let spawnedByUs = false;
const procLogs = [];
let courseServerInfo = { port: 0, root: courseRoot.courseRoot() };

function isDev() {
  return !app.isPackaged;
}

function pushLog(line) {
  const text = String(line).replace(/\r/g, "").trimEnd();
  if (!text) return;
  for (const row of text.split("\n")) {
    procLogs.push(row);
    try {
      tqLog.append("bumi", row);
    } catch (_) {}
  }
  if (procLogs.length > 200) procLogs.splice(0, procLogs.length - 200);
}

function repoRoot() {
  return path.join(__dirname, "..", "..");
}

function findBumiPython() {
  const envPy = process.env.BUMI_PYTHON;
  if (envPy && fs.existsSync(envPy)) return envPy;
  const candidates = [
    path.join("D:", "Anaconda", "envs", "bumi", "python.exe"),
    path.join(process.env.USERPROFILE || "", ".conda", "envs", "bumi", "python.exe"),
    path.join(process.env.LOCALAPPDATA || "", "anaconda3", "envs", "bumi", "python.exe"),
    path.join(process.env.LOCALAPPDATA || "", "miniconda3", "envs", "bumi", "python.exe"),
  ];
  return candidates.find((p) => p && fs.existsSync(p)) || null;
}

/** Dev / source-first: run latest bumi_server_high instead of stale BumiServer.exe. */
function preferSourceServer() {
  if (process.env.BUMI_SERVER_SOURCE === "0" || process.env.BUMI_SERVER_SOURCE === "false") {
    return false;
  }
  if (process.env.BUMI_SERVER_SOURCE === "1" || process.env.BUMI_SERVER_SOURCE === "true") {
    return true;
  }
  // Unpackaged electron (= npm run electron / electron:dev) → always latest High.
  return isDev();
}

function findBumiServer() {
  const resources = process.resourcesPath || "";
  const repo = repoRoot();
  const candidates = [
    path.join(resources, "BumiServer-High", "BumiServer-High.exe"),
    path.join(repo, "dist-autoip", "BumiServer-High", "BumiServer-High.exe"),
    path.join(repo, "dist", "BumiServer-High", "BumiServer-High.exe"),
    // Legacy names from older installs / local builds
    path.join(resources, "BumiServer", "BumiServer.exe"),
    path.join(repo, "dist-autoip", "BumiServer", "BumiServer.exe"),
    path.join(repo, "dist", "BumiServer", "BumiServer.exe"),
  ];
  return candidates.find((p) => p && fs.existsSync(p)) || null;
}

function requestJson(pathname, opts = {}) {
  const method = opts.method || "GET";
  const timeoutMs = opts.timeoutMs || 3000;
  const payload = opts.body ? Buffer.from(JSON.stringify(opts.body)) : null;
  return new Promise((resolve, reject) => {
    const req = http.request(
      {
        hostname: "127.0.0.1",
        port: 9550,
        path: pathname,
        method,
        timeout: timeoutMs,
        headers: payload
          ? { "Content-Type": "application/json", "Content-Length": payload.length }
          : {},
      },
      (res) => {
        let raw = "";
        res.setEncoding("utf8");
        res.on("data", (c) => {
          raw += c;
        });
        res.on("end", () => {
          let json = null;
          try {
            json = raw ? JSON.parse(raw) : null;
          } catch (_) {}
          resolve({ status: res.statusCode, json, raw });
        });
      }
    );
    req.on("error", reject);
    req.on("timeout", () => {
      req.destroy();
      reject(new Error("timeout"));
    });
    if (payload) req.write(payload);
    req.end();
  });
}

function robotOnline(state) {
  if (!state) return false;
  if (state.connected === true) return true;
  const mode = Number(state.mode);
  const frames = Number(state.frames || 0);
  return Number.isFinite(mode) && mode >= 0 && frames > 0;
}

async function getState() {
  try {
    const r = await requestJson("/api/state", { timeoutMs: 1500 });
    return r.json;
  } catch {
    return null;
  }
}

async function getDiagHint() {
  try {
    const r = await requestJson("/api/diag", { timeoutMs: 2000 });
    const lines = (r.json && r.json.log) || [];
    return lines.slice(-12).map((x) => (x && x.msg) || String(x));
  } catch {
    return procLogs.slice(-12);
  }
}

const CMD_PACKS = new Set(["z0x", "hy0", "x0z"]);

function resolveCmdPack() {
  try {
    const cfg = classroom.loadConfig();
    if (cfg && CMD_PACKS.has(cfg.bumiCmdPack)) {
      return cfg.bumiCmdPack;
    }
  } catch (_) {
    /* ignore */
  }
  // Classroom robots: yaw on axes[0], forward on axes[1] → hy0.
  return process.env.BUMI_CMD_PACK || "hy0";
}

function stopSpawnedServer() {
  if (spawnedByUs && child && !child.killed) {
    try {
      child.kill();
    } catch (_) {
      /* ignore */
    }
  }
  child = null;
  spawnedByUs = false;
}

function spawnServer() {
  const pack = resolveCmdPack();
  const env = {
    ...process.env,
    BUMI_CMD_PACK: pack,
  };
  const repo = repoRoot();
  const useSource = preferSourceServer();
  const py = useSource ? findBumiPython() : null;
  const highPkg = path.join(repo, "bumi_server_high", "service.py");

  let cmd;
  let args;
  let cwd;
  let label;

  if (py && fs.existsSync(highPkg)) {
    cmd = py;
    args = ["-m", "bumi_server_high.service"];
    cwd = repo;
    label = `${py} -m bumi_server_high.service`;
    pushLog(`BumiServer spawn SOURCE ${label} BUMI_CMD_PACK=${env.BUMI_CMD_PACK}`);
  } else {
    const exe = findBumiServer();
    if (!exe) {
      return {
        ok: false,
        error:
          "找不到 BumiServer-High。开发态请安装 conda 环境 bumi；或确认 dist-autoip/BumiServer-High/BumiServer-High.exe 存在。",
      };
    }
    cmd = exe;
    args = [];
    cwd = path.dirname(exe);
    label = exe;
    if (useSource) {
      pushLog("BumiServer SOURCE 不可用，回退 BumiServer.exe");
    }
    pushLog(`BumiServer spawn EXE ${label} BUMI_CMD_PACK=${env.BUMI_CMD_PACK}`);
  }

  child = spawn(cmd, args, {
    cwd,
    windowsHide: true,
    stdio: ["ignore", "pipe", "pipe"],
    env,
  });
  spawnedByUs = true;
  child.stdout.on("data", (buf) => pushLog(buf.toString("utf8")));
  child.stderr.on("data", (buf) => pushLog(buf.toString("utf8")));
  child.on("exit", (code) => {
    pushLog(`BumiServer exit code=${code}`);
    child = null;
    spawnedByUs = false;
  });
  return { ok: true, exe: label, pack, source: Boolean(py && fs.existsSync(highPkg)) };
}

async function waitHttp(ms = 20000) {
  const t0 = Date.now();
  while (Date.now() - t0 < ms) {
    const s = await getState();
    if (s) return s;
    await new Promise((r) => setTimeout(r, 400));
  }
  return null;
}

async function waitRobot(ms = 22000) {
  const t0 = Date.now();
  let last = null;
  while (Date.now() - t0 < ms) {
    last = await getState();
    if (robotOnline(last)) return last;
    await new Promise((r) => setTimeout(r, 500));
  }
  return last;
}

function failMsg(state, extraLogs) {
  const hints = extraLogs && extraLogs.length ? extraLogs : procLogs.slice(-12);
  const joined = hints.join(" | ");
  if (/未见 192\.168\.55|不在 192\.168\.55|PING .* FAIL|does not match an available interface/i.test(joined)) {
    return "电脑还没进 192.168.55.x。请先连 VONETS 热点，确认 ipconfig 是 192.168.55.100 这类地址，再点连接。";
  }
  if (/Port 9550 already in use|已经.*占用/i.test(joined)) {
    return "9550 已被另一个 BumiServer 占用。请关掉所有 BumiServer 黑窗口，只留一个再连。";
  }
  if (state && state.ok && (state.mode === -1 || state.mode == null)) {
    return "BumiServer 网页服务已起来，但没收到机器人状态。检查 Bumi 是否开机、网线/VONETS 是否通，并关掉多余的 BumiServer。";
  }
  return "未能连上小布米。" + (hints[0] ? ` 日志：${hints.slice(-3).join("；")}` : "");
}

async function connectBumi(payload) {
  const restart = Boolean(payload && payload.restart);
  if (restart) {
    pushLog("BumiServer restart requested (axis pack change)");
    stopSpawnedServer();
    // Give port 9550 a moment to free.
    await new Promise((r) => setTimeout(r, 400));
  }

  let existing = restart ? null : await getState();
  if (!existing) {
    const spawned = spawnServer();
    if (!spawned.ok) return spawned;
    existing = await waitHttp(20000);
    if (!existing) {
      return { ok: false, error: "BumiServer 启动后 9550 无响应。", logs: procLogs.slice(-20) };
    }
  }

  if (robotOnline(existing)) {
    return { ok: true, reused: !restart, state: existing, pack: resolveCmdPack() };
  }

  const state = await waitRobot(22000);
  if (robotOnline(state)) {
    return { ok: true, reused: !spawnedByUs && !restart, state, pack: resolveCmdPack() };
  }

  const logs = await getDiagHint();
  return {
    ok: false,
    error: failMsg(state, logs),
    logs,
    state: state || existing,
    pack: resolveCmdPack(),
  };
}

async function bumiFetch(payload) {
  const method = (payload && payload.method) || "GET";
  const pathname = (payload && payload.path) || "/api/state";
  const body = payload && payload.body;
  try {
    const r = await requestJson(pathname, { method, body, timeoutMs: payload && payload.timeoutMs ? payload.timeoutMs : 8000 });
    return { ok: r.status < 400, status: r.status, data: r.json };
  } catch (e) {
    return { ok: false, error: e.message || String(e) };
  }
}

const MIME = {
  ".html": "text/html; charset=utf-8",
  ".js": "application/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".json": "application/json",
  ".mp3": "audio/mpeg",
  ".mp4": "video/mp4",
  ".webm": "video/webm",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".webp": "image/webp",
  ".gif": "image/gif",
  ".ico": "image/x-icon",
  ".txt": "text/plain; charset=utf-8",
  ".map": "application/json",
};

function outDir() {
  return path.join(__dirname, "..", "out");
}

function resolveStatic(dir, urlPath) {
  let p = decodeURIComponent((urlPath || "/").split("?")[0]);
  if (!p || p === "/") p = "/index.html";
  if (p.endsWith("/")) p += "index.html";
  const root = path.normalize(dir);
  const file = path.normalize(path.join(root, p));
  if (!file.startsWith(root)) return path.join(root, "index.html");
  if (fs.existsSync(file) && fs.statSync(file).isFile()) return file;
  const indexed = path.join(file, "index.html");
  if (fs.existsSync(indexed)) return indexed;
  return path.join(root, "index.html");
}

function startUiServer() {
  const dir = outDir();
  return new Promise((resolve, reject) => {
    const server = http.createServer((req, res) => {
      try {
        const file = resolveStatic(dir, req.url || "/");
        if (!fs.existsSync(file) || !fs.statSync(file).isFile()) {
          res.statusCode = 404;
          res.end("not found");
          return;
        }
        const ext = path.extname(file).toLowerCase();
        sendFileWithRange(req, res, file, MIME[ext] || "application/octet-stream");
      } catch (e) {
        res.statusCode = 500;
        res.end(String(e));
      }
    });
    server.listen(0, "127.0.0.1", () => {
      const addr = server.address();
      resolve(addr && addr.port);
    });
    server.on("error", reject);
  });
}

async function createWindow() {
  try {
    courseServerInfo = await courseRoot.startCourseServer();
    pushLog(`Course root ${courseServerInfo.root} on :${courseServerInfo.port}`);
  } catch (e) {
    pushLog(`Course server failed: ${e && e.message ? e.message : e}`);
  }

  mainWindow = new BrowserWindow({
    width: 1280,
    height: 800,
    minWidth: 1024,
    minHeight: 700,
    title: "tanqiBot",
    backgroundColor: "#061018",
    autoHideMenuBar: true,
    webPreferences: {
      preload: path.join(__dirname, "preload.cjs"),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });
  mainWindow.maximize();
  mainWindow.on("enter-full-screen", () => {
    try {
      mainWindow.webContents.send("tanqi:windowFullscreen", { fullscreen: true });
    } catch (_) {}
  });
  mainWindow.on("leave-full-screen", () => {
    try {
      mainWindow.webContents.send("tanqi:windowFullscreen", { fullscreen: false });
    } catch (_) {}
  });
  if (isDev()) {
    await mainWindow.loadURL("http://localhost:3000");
  } else {
    const port = await startUiServer();
    await mainWindow.loadURL(`http://127.0.0.1:${port}/`);
  }
}

const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on("second-instance", () => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) mainWindow.restore();
      mainWindow.focus();
    }
  });
  async function wrap(fn, arg) {
    try {
      const data = await fn(arg);
      if (data && typeof data === "object" && data.ok === false) return data;
      return { ok: true, ...(data && typeof data === "object" && !Array.isArray(data) ? data : { data }) };
    } catch (e) {
      return { ok: false, error: e.message || String(e) };
    }
  }

  app.whenReady().then(() => {
    const logInfo = tqLog.init(app.getPath("userData"));
    pushLog(`TQ file log ${logInfo.file}`);

    ipcMain.handle("tanqi:connectBumi", (_e, payload) => connectBumi(payload || {}));
    ipcMain.handle("tanqi:bumiFetch", (_e, payload) => bumiFetch(payload));
    ipcMain.handle("tanqi:procLogs", () => procLogs.slice(-40));
    ipcMain.handle("tanqi:appendLog", (_e, payload) => {
      const tag = (payload && payload.tag) || "ui";
      const message = (payload && payload.message) || "";
      return tqLog.append(tag, message);
    });
    ipcMain.handle("tanqi:logInfo", () => tqLog.info());
    ipcMain.handle("tanqi:courseInfo", () => {
      const preferDisk = courseRoot.shouldPreferDiskCourse(app.isPackaged);
      const catalog = courseRoot.listCatalog();
      const li = tqLog.info();
      return {
        ok: true,
        root: courseServerInfo.root || courseRoot.courseRoot(),
        baseUrl: courseServerInfo.port ? `http://127.0.0.1:${courseServerInfo.port}` : "",
        preferDisk,
        isPackaged: app.isPackaged,
        catalog,
        logDir: li.dir,
        logFile: li.file,
      };
    });
    ipcMain.handle("tanqi:listCourses", () => courseRoot.listCatalog());
    ipcMain.handle("tanqi:getClassroom", () => ({ ok: true, config: classroom.loadConfig() }));
    ipcMain.handle("tanqi:saveClassroom", (_e, partial) => {
      try {
        return { ok: true, config: classroom.saveConfig(partial) };
      } catch (e) {
        return { ok: false, error: e.message || String(e) };
      }
    });
    ipcMain.handle("tanqi:listPrinterPorts", async () => {
      const listed = await classroom.listPorts();
      if (Array.isArray(listed)) return { ok: true, ports: listed };
      return { ok: false, ports: listed.ports || [], error: listed.error };
    });
    ipcMain.handle("tanqi:printerTest", () => wrap(() => classroom.testPage()));
    ipcMain.handle("tanqi:printerPrint", (_e, payload) => wrap(() => classroom.printBitmap(payload)));
    ipcMain.handle("tanqi:generateImage", (_e, payload) =>
      wrap(() => classroom.generateIdeogram(payload && payload.prompt, payload && payload.seed))
    );
    ipcMain.handle("tanqi:fetchDataUrl", (_e, url) => wrap(() => classroom.fetchDataUrl(url)));
    ipcMain.handle("tanqi:deviceChat", (_e, payload) => wrap(() => classroom.deviceChat(payload && payload.text)));
    ipcMain.handle("tanqi:deviceVoice", (_e, payload) =>
      wrap(() => classroom.deviceVoice(payload && payload.wavBase64))
    );
    ipcMain.handle("tanqi:synthesizeWelcome", (_e, payload) =>
      wrap(() =>
        doubaoTts.synthesizeWelcome(payload && payload.text, {
          force: Boolean(payload && payload.force),
        })
      )
    );
    ipcMain.handle("tanqi:setWindowFullscreen", (_e, payload) => {
      try {
        if (!mainWindow || mainWindow.isDestroyed()) {
          return { ok: false, error: "窗口未就绪" };
        }
        const next = Boolean(payload && payload.fullscreen);
        mainWindow.setFullScreen(next);
        return { ok: true, fullscreen: mainWindow.isFullScreen() };
      } catch (e) {
        return { ok: false, error: e && e.message ? e.message : String(e) };
      }
    });
    ipcMain.handle("tanqi:getWindowFullscreen", () => {
      try {
        if (!mainWindow || mainWindow.isDestroyed()) {
          return { ok: false, fullscreen: false };
        }
        return { ok: true, fullscreen: mainWindow.isFullScreen() };
      } catch (e) {
        return { ok: false, fullscreen: false, error: e && e.message ? e.message : String(e) };
      }
    });
    return createWindow();
  });
  app.on("window-all-closed", () => {
    if (spawnedByUs && child && !child.killed) {
      try {
        child.kill();
      } catch (_) {}
    }
    app.quit();
  });
}
