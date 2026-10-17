/**
 * Pad / desktop file logger.
 * Prefer C:\course\logs; fallback Electron userData/logs.
 */
const fs = require("fs");
const path = require("path");

let logDir = null;
let logFile = null;

function writable(dir) {
  try {
    fs.mkdirSync(dir, { recursive: true });
    const probe = path.join(dir, ".write_probe");
    fs.writeFileSync(probe, "ok");
    fs.unlinkSync(probe);
    return true;
  } catch {
    return false;
  }
}

function resolveLogDir(userData) {
  const candidates = [
    process.env.TQ_LOG_DIR,
    "C:\\course\\logs",
    userData ? path.join(userData, "logs") : null,
    path.join(process.cwd(), "logs"),
  ].filter(Boolean);
  for (const c of candidates) {
    if (writable(c)) return c;
  }
  return userData ? path.join(userData, "logs") : path.join(process.cwd(), "logs");
}

function init(userData) {
  logDir = resolveLogDir(userData);
  fs.mkdirSync(logDir, { recursive: true });
  const day = new Date().toISOString().slice(0, 10).replace(/-/g, "");
  logFile = path.join(logDir, `tanqibot-${day}.log`);
  append("main", `logger init dir=${logDir} file=${logFile}`);
  return { dir: logDir, file: logFile };
}

function append(tag, message) {
  try {
    if (!logFile) return { ok: false, error: "logger not init" };
    const t = new Date().toISOString().replace("T", " ").replace("Z", "");
    const line = `[${t}] [${tag || "app"}] ${String(message).replace(/\r?\n/g, " ")}\n`;
    fs.appendFileSync(logFile, line, "utf8");
    return { ok: true, file: logFile, dir: logDir };
  } catch (e) {
    return { ok: false, error: e.message || String(e) };
  }
}

function info() {
  return { ok: true, dir: logDir, file: logFile };
}

module.exports = { init, append, info };
