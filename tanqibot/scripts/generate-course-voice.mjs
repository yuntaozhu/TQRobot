/**
 * Batch Doubao seed-tts for a lesson folder (courserobot/coursevoice + resource/voice).
 * Usage: node scripts/generate-course-voice.mjs "C:\\course\\第7册示范课\\坦克机器人"
 */
import crypto from "crypto";
import fs from "fs";
import path from "path";
import { createRequire } from "module";
import { fileURLToPath } from "url";

const require = createRequire(import.meta.url);
const __dirname = path.dirname(fileURLToPath(import.meta.url));
const {
  resolveApiKey,
  doubaoTtsToBuffer,
  VOICE_TYPE,
  DEFAULT_SPEECH_RATE,
} = require("../electron/doubaoTts.cjs");

const GAP_MS = 400;

function textHash(text) {
  const norm = String(text || "")
    .trim()
    .replace(/\s+/g, " ");
  return crypto.createHash("sha256").update(norm, "utf8").digest("hex").slice(0, 16);
}

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

async function synthOne(text, absOut, apiKey, force) {
  if (!force && fs.existsSync(absOut) && fs.statSync(absOut).size > 0) {
    return { cached: true, bytes: fs.statSync(absOut).size };
  }
  const buf = await doubaoTtsToBuffer(text, apiKey, DEFAULT_SPEECH_RATE);
  fs.mkdirSync(path.dirname(absOut), { recursive: true });
  fs.writeFileSync(absOut, buf);
  return { cached: false, bytes: buf.length };
}

async function main() {
  const lessonDir = path.resolve(process.argv[2] || "");
  const force = process.argv.includes("--force");
  if (!lessonDir || !fs.existsSync(lessonDir)) {
    console.error("用法: node scripts/generate-course-voice.mjs <课目录> [--force]");
    process.exit(1);
  }
  const voicePath = path.join(lessonDir, "coursevoice.json");
  const robotPath = path.join(lessonDir, "courserobot.json");
  if (!fs.existsSync(voicePath)) {
    console.error("缺少 coursevoice.json:", voicePath);
    process.exit(1);
  }
  const apiKey = resolveApiKey();
  if (!apiKey) {
    console.error("未配置 DOUBAO_TTS_API_KEY / classroom.json doubaoTtsApiKey");
    process.exit(2);
  }

  const voice = JSON.parse(fs.readFileSync(voicePath, "utf8"));
  const robot = fs.existsSync(robotPath)
    ? JSON.parse(fs.readFileSync(robotPath, "utf8"))
    : null;
  const voiceDir = path.join(lessonDir, "resource", "voice");
  fs.mkdirSync(voiceDir, { recursive: true });

  let apiCalls = 0;
  let skipped = 0;

  for (const page of voice.pages || []) {
    const idx = Number(page.index);
    const pad = String(idx).padStart(2, "0");
    const pageText =
      (page.segments || []).map((s) => s.text || "").join("") ||
      (robot?.pages?.[idx]?.text || "");
    page.textHash = textHash(pageText);

    const nextSegs = [];
    for (let si = 0; si < (page.segments || []).length; si++) {
      const seg = page.segments[si];
      const text = String(seg.text || "").trim();
      if (!text) continue;
      const rel = `resource/voice/p${pad}_s${si}.mp3`;
      const abs = path.join(lessonDir, rel);
      process.stdout.write(`p${pad}_s${si} … `);
      const r = await synthOne(text, abs, apiKey, force);
      if (r.cached) {
        skipped += 1;
        console.log(`SKIP ${r.bytes}b`);
      } else {
        apiCalls += 1;
        console.log(`OK ${r.bytes}b`);
        await sleep(GAP_MS);
      }
      nextSegs.push({ file: rel.replace(/\\/g, "/"), text, chars: [...text].length });
    }
    page.segments = nextSegs;

    for (const kind of ["success", "fail"]) {
      const fb = page[kind];
      if (!fb || !String(fb.text || "").trim()) continue;
      const text = String(fb.text).trim();
      const rel = `resource/voice/p${pad}_${kind}.mp3`;
      const abs = path.join(lessonDir, rel);
      process.stdout.write(`p${pad}_${kind} … `);
      const r = await synthOne(text, abs, apiKey, force);
      if (r.cached) {
        skipped += 1;
        console.log(`SKIP ${r.bytes}b`);
      } else {
        apiCalls += 1;
        console.log(`OK ${r.bytes}b`);
        await sleep(GAP_MS);
      }
      page[kind] = {
        file: rel.replace(/\\/g, "/"),
        text,
        chars: [...text].length,
        textHash: textHash(text),
      };
    }
  }

  voice.version = 1;
  voice.engine = "doubao-seed-tts-2.0";
  voice.speaker = VOICE_TYPE;
  voice.speech_rate = DEFAULT_SPEECH_RATE;
  voice.sample_rate = 24000;
  voice.source = "courserobot.json";
  voice.title = voice.title || robot?.title || path.basename(lessonDir);
  voice.generatedAt = new Date().toISOString();
  delete voice.note;

  fs.writeFileSync(voicePath, JSON.stringify(voice, null, 2), "utf8");
  console.log(`\n完成: api=${apiCalls} cache=${skipped} → ${voicePath}`);
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
