import { createRequire } from "module";
import fs from "fs";
import path from "path";

const require = createRequire(import.meta.url);
const { resolveApiKey, doubaoTtsToBuffer, DEFAULT_SPEECH_RATE } = require("../electron/doubaoTts.cjs");

const lesson = process.argv[2] || "C:/course/第7册示范课/坦克机器人";
const apiKey = resolveApiKey();
if (!apiKey) {
  console.error("no api key");
  process.exit(2);
}

const jobs = [
  ["resource/voice/p14_s0.mp3", "可是，我们的坦克机器人还不会动，该怎么办呢？"],
  ["resource/voice/p14_s1.mp3", "请小朋友们观看大屏幕，一起学习如何让坦克机器人动起来。"],
  ["resource/voice/p15_demo_s0.mp3", "请看大屏幕，一起学习如何让坦克机器人动起来。"],
];

for (const [rel, text] of jobs) {
  const abs = path.join(lesson, rel);
  process.stdout.write(rel + " ... ");
  const buf = await doubaoTtsToBuffer(text, apiKey, DEFAULT_SPEECH_RATE);
  fs.mkdirSync(path.dirname(abs), { recursive: true });
  fs.writeFileSync(abs, buf);
  console.log("OK", buf.length);
  await new Promise((r) => setTimeout(r, 400));
}
console.log("done");
