const fs = require("fs");
const os = require("os");
const path = require("path");
const { execFile } = require("child_process");
const { promisify } = require("util");
const execFileAsync = promisify(execFile);

function dataDir() {
  return path.join(process.env.APPDATA || os.homedir(), "tanqiBot");
}

function configPath() {
  return path.join(dataDir(), "classroom.json");
}

/** Ideogram API key — https://developer.ideogram.ai/ideogram-api/api-overview */
const BUILTIN_IDEOGRAM_KEY =
  "lShslcYHjJMCnvCZiDRspmv5SrQWsK7ijocKcnJOun_REMTjfA3Jj9SFHENALXWTwomVDT49Mriv5MImexViMw";

function defaultConfig() {
  return {
    printer: {
      port: "",
      baud: 115200,
      density: 8,
      paperWidthMm: 80,
      continuous: true,
      language: "escpos",
    },
    tanqiApi: "https://tanqibot.up.railway.app",
    deviceToken: "tanqibot-pad",
    ideogramApiKey: BUILTIN_IDEOGRAM_KEY,
    /** Optional Doubao seed-tts key (same as course voice). Env DOUBAO_TTS_API_KEY wins. */
    doubaoTtsApiKey: "",
    /** Walk axes: hy0=[hor,ver,0]; z0x=[hor,0,ver]; x0z=[ver,0,hor] (SDK). */
    bumiCmdPack: "hy0",
  };
}

function loadConfig() {
  const fallback = defaultConfig();
  try {
    const raw = fs.readFileSync(configPath(), "utf8");
    const parsed = JSON.parse(raw);
    const merged = {
      ...fallback,
      ...parsed,
      printer: { ...fallback.printer, ...(parsed.printer || {}) },
    };
    // 0.1.17 defaulted to z0x (forward on dead axes[2]). Soft-migrate to hy0
    // unless user already picked x0z / hy0. Re-select z0x in settings if needed.
    if (merged.bumiCmdPack === "z0x" && !parsed.bumiCmdPackPinned) {
      merged.bumiCmdPack = "hy0";
      try {
        fs.writeFileSync(configPath(), JSON.stringify({ ...merged, bumiCmdPackPinned: false }, null, 2), "utf8");
      } catch (_) {
        /* ignore */
      }
    }
    return merged;
  } catch {
    return fallback;
  }
}

function saveConfig(partial) {
  const next = {
    ...loadConfig(),
    ...(partial || {}),
    printer: { ...loadConfig().printer, ...((partial && partial.printer) || {}) },
  };
  // Explicit pack choice from settings — do not soft-migrate away.
  if (partial && partial.bumiCmdPack) {
    next.bumiCmdPackPinned = true;
  }
  fs.mkdirSync(dataDir(), { recursive: true });
  fs.writeFileSync(configPath(), JSON.stringify(next, null, 2), "utf8");
  return next;
}

function runPs(script, timeoutMs = 45000) {
  const tmp = path.join(os.tmpdir(), `tanqi-ps-${Date.now()}-${Math.random().toString(16).slice(2)}.ps1`);
  fs.writeFileSync(tmp, script, "utf8");
  return execFileAsync(
    "powershell.exe",
    ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", tmp],
    { windowsHide: true, timeout: timeoutMs, encoding: "utf8" }
  ).finally(() => {
    try {
      fs.unlinkSync(tmp);
    } catch (_) {}
  });
}

async function listPorts() {
  const script = `
$ErrorActionPreference = 'SilentlyContinue'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
$names = @()
try { $names += [System.IO.Ports.SerialPort]::GetPortNames() } catch {}
Get-CimInstance Win32_PnPEntity | ForEach-Object {
  if ($_.Name -match '(COM\\d+)') { $names += $Matches[1] }
}
$names = $names | Where-Object { $_ } | Sort-Object -Unique
$out = @()
foreach ($p in $names) {
  $label = $p
  $hit = Get-CimInstance Win32_PnPEntity | Where-Object { $_.Name -match [regex]::Escape($p) } | Select-Object -First 1
  if ($hit) { $label = $hit.Name }
  $out += @{ path = $p; label = $label }
}
$out | ConvertTo-Json -Compress
`;
  try {
    const { stdout } = await runPs(script);
    const text = (stdout || "").trim();
    if (!text) return [];
    const parsed = JSON.parse(text);
    const arr = Array.isArray(parsed) ? parsed : [parsed];
    return arr
      .filter((x) => x && x.path)
      .map((x) => ({ path: String(x.path).toUpperCase(), label: String(x.label || x.path) }));
  } catch (e) {
    return { ok: false, error: e.message || String(e), ports: [] };
  }
}

function assertPort(port) {
  const p = String(port || "").toUpperCase().replace(/^\\\\.\\/, "");
  if (!/^COM\d+$/.test(p)) throw new Error("请选择有效的 COM 口（先在 Windows 蓝牙里配对 GP-1326D）");
  return p;
}

/** GBK for 「探奇小布米 造梦打印」 — avoid native iconv in Electron. */
const TEST_TITLE_GBK = Buffer.from([
  204, 189, 198, 230, 208, 161, 178, 188, 195, 215, 32, 212, 236, 195, 206, 180, 242, 211, 161,
]);

function ascii(text) {
  return Buffer.from(String(text), "ascii");
}

function paperGap(cfg) {
  return cfg.printer.continuous === false ? "GAP 2 mm,0 mm" : "GAP 0 mm,0 mm";
}

function tsplSetup(cfg, heightMm) {
  const w = Number(cfg.printer.paperWidthMm) || 80;
  const d = Number(cfg.printer.density) || 8;
  const h = Math.max(30, Number(heightMm) || 40);
  return [
    `SIZE ${w} mm,${h} mm`,
    paperGap(cfg),
    "REFERENCE 0,0",
    "SHIFT 0",
    `DENSITY ${d}`,
    "SPEED 4",
    "DIRECTION 0",
    "CLS",
  ].join("\n") + "\n";
}

function buildTestTspl(cfg) {
  const pre = ascii(`${tsplSetup(cfg, 40)}CODEPAGE 963\nTEXT 32,32,"TSS24.BF2",0,1,1,"`);
  const post = ascii("\"\nPRINT 1,1\n");
  return Buffer.concat([pre, TEST_TITLE_GBK, post]);
}

function buildBitmapTspl({ widthBytes, height, bitmap, cfg }) {
  const heightMm = Math.max(50, Math.ceil((Number(height) + 16) / 8));
  const bmp = Buffer.isBuffer(bitmap) ? bitmap : Buffer.from(bitmap);
  return Buffer.concat([
    ascii(tsplSetup(cfg, heightMm)),
    ascii(`BITMAP 0,0,${widthBytes},${height},0,`),
    bmp,
    ascii("\nPRINT 1,1\n"),
  ]);
}

/** GP-1326D Bluetooth SPP prints as ESC/POS text; TSPL strings/hex become visible digits. */
function buildTestEscpos() {
  return Buffer.concat([
    Buffer.from([0x1b, 0x40]),
    Buffer.from([0x1b, 0x61, 0x01]),
    Buffer.from([0x1c, 0x26]),
    TEST_TITLE_GBK,
    Buffer.from([0x0a, 0x0a, 0x1b, 0x64, 0x04]),
  ]);
}

function buildBitmapEscpos({ widthBytes, height, bitmap }) {
  const bmp = Buffer.isBuffer(bitmap) ? bitmap : Buffer.from(bitmap);
  const parts = [Buffer.from([0x1b, 0x40, 0x1b, 0x61, 0x01, 0x1b, 0x33, 0x00])];
  const band = 192;
  for (let y = 0; y < height; y += band) {
    const rows = Math.min(band, height - y);
    const slice = bmp.subarray(y * widthBytes, (y + rows) * widthBytes);
    parts.push(
      Buffer.from([
        0x1d, 0x76, 0x30, 0x00,
        widthBytes & 0xff,
        (widthBytes >> 8) & 0xff,
        rows & 0xff,
        (rows >> 8) & 0xff,
      ]),
      slice
    );
  }
  parts.push(Buffer.from([0x0a, 0x0a, 0x1b, 0x64, 0x05]));
  return Buffer.concat(parts);
}

function buildTestPage(cfg) {
  return cfg.printer.language === "tspl" ? buildTestTspl(cfg) : buildTestEscpos();
}

function buildBitmapJob(payload, cfg) {
  const args = {
    widthBytes: payload.widthBytes,
    height: payload.height,
    bitmap: payload.bitmap,
    cfg,
  };
  return cfg.printer.language === "tspl" ? buildBitmapTspl(args) : buildBitmapEscpos(args);
}

async function writeCom(port, baud, payload) {
  const com = assertPort(port);
  const rate = Number(baud) || 115200;
  const bin = path.join(os.tmpdir(), `tanqi-tspl-${Date.now()}.bin`);
  fs.writeFileSync(bin, payload);
  const waitMs = Math.min(180000, 25000 + Math.ceil(payload.length / 12));
  const script = `
$ErrorActionPreference = 'Stop'
$portName = '${com}'
$baud = ${rate}
$path = '${bin.replace(/'/g, "''")}'
$p = New-Object System.IO.Ports.SerialPort $portName, $baud, None, 8, One
$p.WriteBufferSize = 4096
$p.WriteTimeout = 120000
$p.ReadTimeout = 3000
$p.Handshake = [System.IO.Ports.Handshake]::None
$p.DtrEnable = $true
$p.RtsEnable = $true
try {
  $p.Open()
  $bytes = [System.IO.File]::ReadAllBytes($path)
  $chunk = 256
  for ($i = 0; $i -lt $bytes.Length; $i += $chunk) {
    $n = [Math]::Min($chunk, $bytes.Length - $i)
    $p.Write($bytes, $i, $n)
    Start-Sleep -Milliseconds 18
  }
  Start-Sleep -Milliseconds 1200
} finally {
  if ($p.IsOpen) { $p.Close() }
  $p.Dispose()
}
`;
  try {
    await runPs(script, waitMs);
    return { ok: true, port: com, bytes: payload.length };
  } catch (e) {
    const msg = (e.stderr || e.message || String(e)).toString().slice(0, 400);
    throw new Error(`无法写入 ${com}：${msg}。请确认已蓝牙配对、打印机开机、COM 口没被其他程序占用。`);
  } finally {
    try {
      fs.unlinkSync(bin);
    } catch (_) {}
  }
}

async function testPage() {
  const cfg = loadConfig();
  if (!cfg.printer.port) throw new Error("还没选择打印机 COM 口。先在 Windows 蓝牙配对 GP-1326D。");
  const buf = buildTestPage(cfg);
  return writeCom(cfg.printer.port, cfg.printer.baud, buf);
}

async function printBitmap(payload) {
  const cfg = loadConfig();
  if (!cfg.printer.port) throw new Error("还没选择打印机 COM 口");
  const widthBytes = Number(payload.widthBytes);
  const height = Number(payload.height);
  if (!widthBytes || !height || !payload.bitmapBase64) throw new Error("打印数据不完整");
  const bitmap = Buffer.from(payload.bitmapBase64, "base64");
  const expected = widthBytes * height;
  if (bitmap.length !== expected) {
    throw new Error(`位图长度不对：got ${bitmap.length} expect ${expected}`);
  }
  const buf = buildBitmapJob({ widthBytes, height, bitmap }, cfg);
  return writeCom(cfg.printer.port, cfg.printer.baud, buf);
}

function explainNet(e, what) {
  const cause = e && e.cause;
  const raw = [e && e.message, cause && cause.code, cause && cause.message].filter(Boolean).join(" ");
  if (e && (e.name === "AbortError" || /aborted|timeout/i.test(raw))) {
    return new Error(`${what}超时。PAD 的 WiFi 只连小布米热点，上网请插 4G 网卡。`);
  }
  if (/fetch failed|Failed to fetch|ENOTFOUND|ECONNRESET|CERT|UND_ERR|ECONNREFUSED|network/i.test(raw)) {
    return new Error(
      `${what}连不上外网。WiFi 请保持 VONETS 热点；上网靠 4G。若 4G 已插仍失败，请完全退出 tanqiBot 再开一次。`
    );
  }
  return new Error(`${what}失败：${e && e.message ? e.message : raw || String(e)}`);
}

function explainIdeogramHttp(status, body) {
  const snippet = String(body || "").slice(0, 160);
  if (status === 401) return new Error("Ideogram Key 无效或已过期，请更新 Key。");
  if (status === 402) return new Error("Ideogram 额度不足或需充值。");
  if (status === 429) return new Error("Ideogram 请求太频繁，请稍后再试。");
  return new Error(`出图失败 ${status}: ${snippet}`);
}

async function fetchTimeout(url, opts, ms) {
  const ac = new AbortController();
  const timer = setTimeout(() => ac.abort(), ms);
  try {
    return await fetch(url, { ...opts, signal: ac.signal });
  } finally {
    clearTimeout(timer);
  }
}

/** Kid coloring-book line art → thermal printer friendly (thick B/W contours). */
function lineArtPrompt(prompt) {
  const subject = String(prompt || "").trim() || "a cute cartoon animal";
  return [
    "Kids coloring-book page for ages 4-8, cute cartoon.",
    "Black ink outlines ONLY on pure white background.",
    "Thick continuous contour lines, simple shapes, big friendly character,",
    "clear silhouette, generous white space, single centered subject.",
    "NO grayscale, NO shading, NO hatching, NO gradients, NO filled black areas,",
    "NO cluttered background, NO text, NO letters, NO watermark, NO color.",
    `Subject: ${subject}`,
  ].join(" ");
}

/**
 * Ideogram v2 direct — https://developer.ideogram.ai/ideogram-api/api-overview
 * Prefer JSON generate; fall back to multipart then legacy v1.
 */
async function generateIdeogram(prompt, seed) {
  const cfg = loadConfig();
  const apiKey = (process.env.IDEOGRAM_API_KEY || BUILTIN_IDEOGRAM_KEY || cfg.ideogramApiKey || "").trim();
  if (!apiKey) throw new Error("Ideogram Key 未配置。");

  const fullPrompt = lineArtPrompt(prompt);
  const headers = { "Api-Key": apiKey };
  const attempts = [];

  attempts.push(async () => {
    const body = {
      prompt: fullPrompt,
      size: "1024x1024",
      magic_prompt: "off",
      quality: "medium",
      num_images: 1,
    };
    if (seed != null) body.seed = Number(seed);
    return fetchTimeout(
      "https://api.ideogram.ai/v2/image/generate/ideogram-4-5",
      { method: "POST", headers: { ...headers, "Content-Type": "application/json" }, body: JSON.stringify(body) },
      90000
    );
  });

  attempts.push(async () => {
    const fd = new FormData();
    fd.append("prompt", fullPrompt);
    fd.append("size", "1024x1024");
    fd.append("magic_prompt", "off");
    fd.append("quality", "medium");
    fd.append("num_images", "1");
    if (seed != null) fd.append("seed", String(seed));
    return fetchTimeout(
      "https://api.ideogram.ai/v2/image/generate/ideogram-4-5",
      { method: "POST", headers, body: fd },
      90000
    );
  });

  attempts.push(async () => {
    const fd = new FormData();
    fd.append("text_prompt", fullPrompt);
    fd.append("resolution", "1024x1024");
    fd.append("rendering_speed", "TURBO");
    if (seed != null) fd.append("seed", String(seed));
    return fetchTimeout(
      "https://api.ideogram.ai/v1/ideogram-v4/generate",
      { method: "POST", headers, body: fd },
      90000
    );
  });

  let last = null;
  let data = null;
  for (const run of attempts) {
    try {
      const res = await run();
      const text = await res.text();
      if (!res.ok) {
        last = explainIdeogramHttp(res.status, text);
        continue;
      }
      data = JSON.parse(text);
      break;
    } catch (e) {
      last = e;
    }
  }
  if (!data) throw last ? explainNet(last, "出图") : new Error("出图失败");
  const url = data?.data?.[0]?.url;
  if (!url) throw new Error("Ideogram 没有返回图片地址");
  try {
    const img = await fetchTimeout(url, {}, 60000);
    if (!img.ok) throw new Error(`图片下载失败 ${img.status}`);
    const buf = Buffer.from(await img.arrayBuffer());
    const mime = img.headers.get("content-type") || "image/png";
    return { ok: true, dataUrl: `data:${mime};base64,${buf.toString("base64")}` };
  } catch (e) {
    throw explainNet(e, "下载线稿");
  }
}

async function fetchDataUrl(url) {
  const img = await fetchTimeout(url, {}, 60000);
  if (!img.ok) throw new Error(`下载失败 ${img.status}`);
  const buf = Buffer.from(await img.arrayBuffer());
  const mime = img.headers.get("content-type") || "image/png";
  return { ok: true, dataUrl: `data:${mime};base64,${buf.toString("base64")}` };
}

function tanqiBase() {
  const cfg = loadConfig();
  return {
    api: String(cfg.tanqiApi || "https://tanqibot.up.railway.app").replace(/\/$/, ""),
    token: cfg.deviceToken || "tanqibot-pad",
  };
}

async function deviceChat(text) {
  const { api, token } = tanqiBase();
  try {
    const res = await fetchTimeout(
      `${api}/api/device/v1/chat`,
      {
        method: "POST",
        headers: {
          "x-device-token": token,
          Authorization: `Bearer ${token}`,
          Accept: "application/json",
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ text }),
      },
      90000
    );
    const body = await res.text();
    if (!res.ok) throw new Error(`对话失败 ${res.status}: ${body.slice(0, 120)}`);
    return JSON.parse(body);
  } catch (e) {
    throw explainNet(e, "探奇对话");
  }
}

async function deviceVoice(wavBase64) {
  const { api, token } = tanqiBase();
  const buf = Buffer.from(String(wavBase64 || ""), "base64");
  try {
    const res = await fetchTimeout(
      `${api}/api/device/v1/voice`,
      {
        method: "POST",
        headers: {
          "x-device-token": token,
          Authorization: `Bearer ${token}`,
          Accept: "application/json",
          "Content-Type": "audio/wav",
        },
        body: buf,
      },
      90000
    );
    if (res.status === 422) throw new Error("SILENT");
    const body = await res.text();
    if (!res.ok) throw new Error(`语音失败 ${res.status}: ${body.slice(0, 120)}`);
    return JSON.parse(body);
  } catch (e) {
    if (e && e.message === "SILENT") throw e;
    throw explainNet(e, "探奇听写");
  }
}

module.exports = {
  loadConfig,
  saveConfig,
  listPorts,
  testPage,
  printBitmap,
  generateIdeogram,
  fetchDataUrl,
  deviceChat,
  deviceVoice,
};
