"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRobot } from "@/components/RobotProvider";
import {
  generateLineArt,
  imageToDataUrl,
  loadClassroom,
  printerPrint,
} from "@/lib/classroom";
import { imageToTsplBitmap } from "@/lib/tsplBitmap";
import {
  concatInt16,
  doubaoChat,
  doubaoVoice,
  drawingPromptFromTurn,
  floatToPcm16,
  pcm16ToWav,
  playTtsBase64,
  rms,
  wantsDrawing,
  type DoubaoTurn,
} from "@/lib/tanqiApi";
import type { ClassroomConfig } from "@/lib/electron";

type Panel = { id: string; url: string; prompt: string; title: string };

const WORKLET = `
class PCMProcessor extends AudioWorkletProcessor {
  constructor() { super(); this.i = 0; this.buf = new Float32Array(4096); }
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (ch) {
      for (let n = 0; n < ch.length; n++) {
        this.buf[this.i++] = ch[n];
        if (this.i >= this.buf.length) { this.port.postMessage(this.buf.slice(0)); this.i = 0; }
      }
    }
    return true;
  }
}
registerProcessor('pcm-processor', PCMProcessor);
`;

export function DreamPrinter() {
  const { send } = useRobot();
  const [cfg, setCfg] = useState<ClassroomConfig | null>(null);
  const [status, setStatus] = useState("想画可以说「画出来」。打印机在右上角设置里选择。");
  const [text, setText] = useState("");
  const [copies, setCopies] = useState(1);
  const [panels, setPanels] = useState<Panel[]>([]);
  const [recording, setRecording] = useState(false);
  const [busy, setBusy] = useState("");
  const recRef = useRef(false);
  const ttsRef = useRef(false);
  const flightRef = useRef(false);
  const pcmRef = useRef<Int16Array[]>([]);
  const speechRef = useRef(false);
  const silenceRef = useRef(0);
  const samplesRef = useRef(0);
  const streamRef = useRef<MediaStream | null>(null);
  const downloadRef = useRef<HTMLAnchorElement | null>(null);
  const ctxRef = useRef<AudioContext | null>(null);
  const nodeRef = useRef<AudioWorkletNode | null>(null);

  useEffect(() => {
    void loadClassroom().then(setCfg);
  }, []);

  const cue = useCallback(
    (action: "swing" | "cheer" | "tear") => {
      void send(action, { ver: 0.3, hor: 0 }).catch(() => {});
    },
    [send]
  );

  async function onTurn(data: DoubaoTurn) {
    const reply = (data.text_response || "").trim();
    if (reply) setStatus(reply);
    const prompt = wantsDrawing(data) ? drawingPromptFromTurn(data) : "";
    if (prompt) await addPanel(prompt);
    ttsRef.current = true;
    try {
      await playTtsBase64(data.audio_base64);
    } finally {
      ttsRef.current = false;
    }
  }

  async function addPanel(prompt: string) {
    const id = String(Date.now());
    const title = `🎨 ${prompt.replace(/\s+/g, "").slice(0, 8) || "奇妙画作"}`;
    setPanels((p) => [...p, { id, url: "", prompt, title: "正在构思..." }]);
    setStatus("正在作画...");
    setBusy("draw");
    try {
      const raw = await generateLineArt(prompt, Math.floor(Math.random() * 2147483647));
      setPanels((p) => p.map((x) => (x.id === id ? { ...x, url: raw, title } : x)));
      setStatus("画成。可以点打印，送到 GP-1326D。");
      cue("swing");
    } catch (e) {
      setPanels((p) => p.filter((x) => x.id !== id));
      setStatus(e instanceof Error ? e.message : "笔墨受阻，请稍后再试。");
      cue("tear");
    } finally {
      setBusy("");
    }
  }

  async function printPanel(panel: Panel) {
    if (!panel.url) return;
    setBusy(panel.id);
    setStatus("正在送到热敏打印机...");
    try {
      const src = await imageToDataUrl(panel.url);
      const bmp = await imageToTsplBitmap(src, 576);
      const n = Math.min(3, Math.max(1, copies));
      for (let i = 0; i < n; i++) {
        await printerPrint({ ...bmp, title: panel.title.replace(/[a-zA-Z🎨✨]/g, "").slice(0, 12) });
      }
      setStatus(n > 1 ? `已送打印 ${n} 份。` : "已送到打印机。");
      cue("cheer");
    } catch (e) {
      setStatus(e instanceof Error ? e.message : "打印失败");
    } finally {
      setBusy("");
    }
  }

  async function submitText(e?: React.FormEvent) {
    e?.preventDefault();
    const prompt = text.trim();
    if (!prompt || !cfg || flightRef.current) return;
    setText("");
    setStatus("小探宝在听...");
    flightRef.current = true;
    try {
      const data = await doubaoChat(cfg.tanqiApi, cfg.deviceToken, prompt);
      await onTurn(data);
    } catch (err) {
      setStatus(err instanceof Error ? err.message : "小探宝走神了，请再说一次。");
    } finally {
      flightRef.current = false;
    }
  }

  const flushUtterance = useCallback(async () => {
    if (!cfg || flightRef.current || ttsRef.current) return;
    flightRef.current = true;
    const pcm = concatInt16(pcmRef.current);
    pcmRef.current = [];
    speechRef.current = false;
    silenceRef.current = 0;
    samplesRef.current = 0;
    if (pcm.length < 6400) {
      flightRef.current = false;
      return;
    }
    setStatus("小探宝在听...");
    try {
      const data = await doubaoVoice(cfg.tanqiApi, cfg.deviceToken, pcm16ToWav(pcm));
      await onTurn(data);
    } catch (err) {
      setStatus(err instanceof Error && err.message === "SILENT" ? "请靠近麦克风再说一次。" : "小探宝走神了，请再说一次。");
    } finally {
      flightRef.current = false;
    }
  }, [cfg]);

  function onPcm(float32: Float32Array) {
    if (!recRef.current || ttsRef.current || flightRef.current) return;
    const energy = rms(float32);
    const chunkMs = (float32.length / 16000) * 1000;
    if (energy > 0.018) {
      speechRef.current = true;
      silenceRef.current = 0;
      pcmRef.current.push(floatToPcm16(float32));
      samplesRef.current += float32.length;
    } else if (speechRef.current) {
      pcmRef.current.push(floatToPcm16(float32));
      samplesRef.current += float32.length;
      silenceRef.current += chunkMs;
    }
    const utteredMs = (samplesRef.current / 16000) * 1000;
    if (speechRef.current && (silenceRef.current >= 900 || utteredMs >= 8000)) {
      void flushUtterance();
    }
  }

  async function startMic() {
    const ctx = new AudioContext({ sampleRate: 16000 });
    ctxRef.current = ctx;
    await ctx.resume();
    const blob = new Blob([WORKLET], { type: "application/javascript" });
    await ctx.audioWorklet.addModule(URL.createObjectURL(blob));
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    streamRef.current = stream;
    const src = ctx.createMediaStreamSource(stream);
    const node = new AudioWorkletNode(ctx, "pcm-processor");
    nodeRef.current = node;
    node.port.onmessage = (ev) => onPcm(ev.data as Float32Array);
    src.connect(node);
    recRef.current = true;
    setRecording(true);
    setStatus("请说，想好了可以说画出来。");
  }

  function stopMic() {
    recRef.current = false;
    setRecording(false);
    nodeRef.current?.disconnect();
    nodeRef.current = null;
    streamRef.current?.getTracks().forEach((t) => t.stop());
    streamRef.current = null;
    void ctxRef.current?.close();
    ctxRef.current = null;
    setStatus("画师已歇息。");
  }

  const latest = [...panels].reverse().find((p) => p.url) || panels[panels.length - 1];

  function downloadLatest() {
    const a = downloadRef.current;
    if (!latest?.url || !a) return;
    a.href = latest.url;
    a.download = "tanqi-drawing.png";
    a.click();
  }

  return (
    <div className="grid h-full min-h-0 items-stretch gap-4 text-[#1a4d45] lg:grid-cols-[1.2fr_0.8fr]">
      <a ref={downloadRef} className="hidden" />
      <div className="flex min-h-0 items-center justify-center overflow-hidden rounded-[32px] bg-white p-4">
        {latest?.url ? (
          <img src={latest.url} alt={latest.title} className="max-h-full w-full object-contain" />
        ) : (
          <p className="px-6 text-center text-lg font-bold text-[#6d7a74]">
            {busy === "draw" ? "正在画画…" : "说出想画的东西，这里会出现线稿。"}
          </p>
        )}
      </div>

      <div>
        <p className="text-sm font-bold text-[#6d7a74]">想画什么?</p>
        <form onSubmit={(e) => void submitText(e)} className="mt-2">
          <input
            className="min-h-14 w-full rounded-full px-5 text-base"
            placeholder="月球上的小机器人"
            value={text}
            onChange={(e) => setText(e.target.value)}
          />
        </form>
        <p className="mt-2 text-sm text-[#6d7a74]">{status}</p>

        <div className="mt-4 grid grid-cols-2 gap-3">
          {!recording ? (
            <button
              type="button"
              onClick={() => void startMic()}
              className="min-h-14 rounded-full bg-[#d7efe4] font-black"
            >
              说出想法
            </button>
          ) : (
            <button type="button" onClick={stopMic} className="min-h-14 rounded-full bg-[#fdeaea] font-black text-[#b54747]">
              停止说话
            </button>
          )}
          <button
            type="button"
            disabled={!text.trim() || !!busy}
            onClick={() => void addPanel(text.trim())}
            className="min-h-14 rounded-full bg-white font-black disabled:opacity-40"
          >
            重画
          </button>
        </div>

        <div className="mt-5 flex items-center justify-between">
          <span className="font-black">打印份数</span>
          <div className="flex items-center gap-3 rounded-full bg-white px-3 py-1">
            <button type="button" className="h-10 w-10 font-black" onClick={() => setCopies((n) => Math.max(1, n - 1))}>
              −
            </button>
            <span className="w-6 text-center font-black">{copies}</span>
            <button type="button" className="h-10 w-10 font-black" onClick={() => setCopies((n) => Math.min(3, n + 1))}>
              +
            </button>
          </div>
        </div>

        <div className="mt-4 flex gap-3">
          <button
            type="button"
            disabled={!latest?.url || !!busy}
            onClick={() => latest && void printPanel(latest)}
            className="min-h-16 flex-1 rounded-full bg-[#1a4d45] text-lg font-black text-white disabled:opacity-40"
          >
            {busy && busy !== "draw" ? "打印中…" : "打印"}
          </button>
          <button
            type="button"
            disabled={!latest?.url}
            onClick={downloadLatest}
            aria-label="下载"
            className="flex h-16 w-16 items-center justify-center rounded-full bg-white text-xl font-black disabled:opacity-40"
          >
            ↓
          </button>
        </div>
      </div>
    </div>
  );
}
