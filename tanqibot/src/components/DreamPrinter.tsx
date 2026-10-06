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
  const [status, setStatus] = useState("先到配置页连小布米和打印机。想画可以说「画出来」。");
  const [text, setText] = useState("");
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
      await printerPrint({ ...bmp, title: panel.title.replace(/[a-zA-Z🎨✨]/g, "").slice(0, 12) });
      setStatus("已送到 GP-1326D。");
      cue("cheer");
    } catch (e) {
      setStatus(e instanceof Error ? e.message : "打印失败");
    } finally {
      setBusy("");
    }
  }

  async function printAll() {
    for (const panel of panels.filter((p) => p.url)) {
      await printPanel(panel);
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

  return (
    <div className="rounded-[28px] border border-cyan-400/20 bg-[#08202a]/80 p-5">
      <p className="text-base font-semibold text-cyan-100">{status}</p>
      <p className="mt-1 text-sm text-slate-400">
        {cfg?.printer.port ? `打印机 ${cfg.printer.port} · ESC/POS 蓝牙` : "请先到配置页选择打印机 COM 口"}
      </p>

      <div className="mt-4 min-h-56 space-y-4">
        {panels.length === 0 && (
          <p className="py-14 text-center text-lg leading-relaxed text-slate-300">
            先和小探宝聊，想好了再说「画出来」。
          </p>
        )}
        {panels.map((panel) => (
          <div key={panel.id} className="overflow-hidden rounded-2xl border border-cyan-400/15 bg-black/25">
            {panel.url ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={panel.url} alt={panel.title} className="mx-auto max-h-80 bg-white object-contain" />
            ) : (
              <div className="py-16 text-center text-slate-400">探奇正在作画...</div>
            )}
            <div className="flex items-center justify-between gap-2 px-4 py-3">
              <div className="font-semibold">{panel.title}</div>
              <button
                type="button"
                disabled={!panel.url || !!busy}
                onClick={() => void printPanel(panel)}
                className="min-h-12 rounded-2xl bg-cyan-400 px-4 font-black text-[#042028] disabled:opacity-40"
              >
                {busy === panel.id ? "打印中…" : "蓝牙打印"}
              </button>
            </div>
          </div>
        ))}
      </div>

      <form onSubmit={(e) => void submitText(e)} className="mt-4 flex gap-2">
        <input
          className="min-h-14 min-w-0 flex-1 rounded-2xl px-4 text-base"
          placeholder="先聊一聊，想好了再说画出来..."
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
        <button type="submit" className="min-h-14 rounded-2xl bg-cyan-400 px-5 font-black text-[#042028]">
          发送
        </button>
      </form>
      <div className="mt-3 flex flex-wrap gap-2">
        {!recording ? (
          <button type="button" onClick={() => void startMic()} className="min-h-12 rounded-2xl bg-cyan-400 px-5 font-black text-[#042028]">
            开始说话
          </button>
        ) : (
          <button type="button" onClick={stopMic} className="min-h-12 rounded-2xl bg-rose-500 px-5 font-black text-white">
            停止麦克风
          </button>
        )}
        {panels.some((p) => p.url) && (
          <button
            type="button"
            disabled={!!busy}
            onClick={() => void printAll()}
            className="min-h-12 rounded-2xl border border-cyan-300/40 px-5 font-bold disabled:opacity-40"
          >
            打印全部
          </button>
        )}
        <button type="button" onClick={() => cue("swing")} className="min-h-12 rounded-2xl border border-cyan-400/20 px-4 font-semibold">
          挥手
        </button>
        <button type="button" onClick={() => cue("cheer")} className="min-h-12 rounded-2xl border border-cyan-400/20 px-4 font-semibold">
          欢呼
        </button>
        <button type="button" onClick={() => void send("default", { ver: 0, hor: 0 })} className="min-h-12 rounded-2xl border border-cyan-400/20 px-4 font-semibold">
          停止
        </button>
      </div>
    </div>
  );
}
