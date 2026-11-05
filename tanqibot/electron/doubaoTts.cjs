/**
 * Doubao seed-tts-2.0 — same voice as coursevoice (天才童声).
 * Key: process.env.DOUBAO_TTS_API_KEY or classroom.json doubaoTtsApiKey
 */
const crypto = require("crypto");
const fs = require("fs");
const os = require("os");
const path = require("path");
const { loadConfig } = require("./classroom.cjs");

const URL = "https://openspeech.bytedance.com/api/v3/tts/unidirectional";
const RESOURCE_ID = "seed-tts-2.0";
const VOICE_TYPE = "zh_male_tiancaitongsheng_uranus_bigtts";
const DEFAULT_SPEECH_RATE = -8;
const DEFAULT_WELCOME =
  "小朋友们好，欢迎来到探奇课堂。我是小布米，很高兴见到大家。";

function cacheDir() {
  const dir = path.join(process.env.APPDATA || os.homedir(), "tanqiBot", "welcome-tts");
  fs.mkdirSync(dir, { recursive: true });
  return dir;
}

function resolveApiKey() {
  const fromEnv = String(process.env.DOUBAO_TTS_API_KEY || "").trim();
  if (fromEnv) return fromEnv;
  try {
    const cfg = loadConfig();
    return String(cfg.doubaoTtsApiKey || "").trim();
  } catch {
    return "";
  }
}

function textHash(text) {
  const norm = String(text || "")
    .trim()
    .replace(/\s+/g, " ");
  return crypto.createHash("sha256").update(norm, "utf8").digest("hex").slice(0, 16);
}

function parseDoubaoAudioResponse(text, logid) {
  const chunks = [];
  let errorMsg = "";
  let finalOk = false;
  for (const rawLine of String(text || "").split(/\r?\n/)) {
    const line = rawLine.trim();
    if (!line) continue;
    let obj;
    try {
      obj = JSON.parse(line);
    } catch (e) {
      throw new Error(`TTS 行解析失败 logid=${logid}: ${e.message}`);
    }
    const code = obj.code;
    if (code !== 0 && code !== 20000000 && code != null) {
      errorMsg = `code=${code} msg=${obj.message || ""} logid=${logid}`;
      continue;
    }
    if (code === 20000000) {
      finalOk = true;
      continue;
    }
    if (typeof obj.data === "string" && obj.data) {
      chunks.push(Buffer.from(obj.data, "base64"));
    }
  }
  if (errorMsg && !chunks.length) throw new Error(`TTS 失败 ${errorMsg}`);
  if (!chunks.length) throw new Error(`TTS 无 audio data logid=${logid} final_ok=${finalOk}`);
  return Buffer.concat(chunks);
}

async function doubaoTtsToBuffer(text, apiKey, speechRate = DEFAULT_SPEECH_RATE) {
  const clean = String(text || "").trim();
  if (!clean) throw new Error("欢迎语为空");
  const headers = {
    "X-Api-Key": apiKey,
    "X-Api-Resource-Id": RESOURCE_ID,
    "X-Api-Request-Id": crypto.randomUUID().replace(/-/g, ""),
    "Content-Type": "application/json",
  };
  const payload = {
    req_params: {
      text: clean,
      speaker: VOICE_TYPE,
      audio_params: {
        format: "mp3",
        sample_rate: 24000,
        bit_rate: 64000,
        speech_rate: speechRate,
        loudness_rate: 0,
      },
    },
  };
  let lastErr;
  for (let attempt = 1; attempt <= 3; attempt++) {
    try {
      const res = await fetch(URL, {
        method: "POST",
        headers,
        body: JSON.stringify(payload),
      });
      const bodyText = await res.text();
      const logid = res.headers.get("X-Tt-Logid") || "";
      if (!res.ok) throw new Error(`HTTP ${res.status} logid=${logid} ${bodyText.slice(0, 160)}`);
      return parseDoubaoAudioResponse(bodyText, logid);
    } catch (e) {
      lastErr = e;
      if (attempt < 3) await new Promise((r) => setTimeout(r, 800 * attempt));
    }
  }
  throw lastErr || new Error("TTS 失败");
}

/**
 * Synthesize welcome (or any) text; cache by hash under APPDATA.
 * Returns { ok, mp3Base64, cached, engine, speaker, text, file? }
 */
async function synthesizeWelcome(text, opts = {}) {
  const clean = String(text || DEFAULT_WELCOME).trim() || DEFAULT_WELCOME;
  const force = Boolean(opts && opts.force);
  const apiKey = resolveApiKey();
  const hash = textHash(clean);
  const file = path.join(cacheDir(), `w_${hash}.mp3`);
  const metaFile = path.join(cacheDir(), `w_${hash}.json`);

  if (!force && fs.existsSync(file) && fs.statSync(file).size > 0) {
    const buf = fs.readFileSync(file);
    return {
      ok: true,
      cached: true,
      mp3Base64: buf.toString("base64"),
      engine: "doubao-seed-tts-2.0",
      speaker: VOICE_TYPE,
      text: clean,
      file,
      bytes: buf.length,
    };
  }

  if (!apiKey) {
    return {
      ok: false,
      error:
        "未配置豆包 TTS Key。请设置环境变量 DOUBAO_TTS_API_KEY，或在 classroom.json 写入 doubaoTtsApiKey（与课件同音色）。",
      text: clean,
    };
  }

  const buf = await doubaoTtsToBuffer(clean, apiKey, DEFAULT_SPEECH_RATE);
  fs.writeFileSync(file, buf);
  fs.writeFileSync(
    metaFile,
    JSON.stringify(
      {
        engine: "doubao-seed-tts-2.0",
        speaker: VOICE_TYPE,
        speech_rate: DEFAULT_SPEECH_RATE,
        text: clean,
        textHash: hash,
        generatedAt: new Date().toISOString(),
        bytes: buf.length,
      },
      null,
      2
    ),
    "utf8"
  );
  return {
    ok: true,
    cached: false,
    mp3Base64: buf.toString("base64"),
    engine: "doubao-seed-tts-2.0",
    speaker: VOICE_TYPE,
    text: clean,
    file,
    bytes: buf.length,
  };
}

module.exports = {
  DEFAULT_WELCOME,
  VOICE_TYPE,
  DEFAULT_SPEECH_RATE,
  synthesizeWelcome,
  resolveApiKey,
  textHash,
  doubaoTtsToBuffer,
};
