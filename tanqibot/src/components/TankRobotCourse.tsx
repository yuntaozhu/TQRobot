"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ChevronLeft, FastForward, Pause, Play, Volume2 } from "lucide-react";
import {
  CUE_LABEL, TANK_NODES, tankMediaUrl, type ClassroomCue, type TankNode,
} from "@/data/tankRobot";
import { useRobot } from "@/components/RobotProvider";
import type { BumiActionId } from "@/lib/bumi";

const CUE_GAP_MS = 4000;
const TEACHER_CUES: { id: ClassroomCue; icon: string }[] = [
  { id: "swing", icon: "👋" },
  { id: "shake", icon: "🤝" },
  { id: "cheer", icon: "🎉" },
  { id: "tear", icon: "😢" },
  { id: "default", icon: "🛑" },
];

function speak(text: string, signal: AbortSignal): Promise<void> {
  return new Promise((resolve) => {
    if (!text || !("speechSynthesis" in window)) {
      resolve();
      return;
    }
    window.speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    u.lang = "zh-CN";
    u.rate = 0.95;
    const done = () => resolve();
    u.onend = done;
    u.onerror = done;
    if (signal.aborted) {
      done();
      return;
    }
    signal.addEventListener("abort", () => {
      window.speechSynthesis.cancel();
      done();
    }, { once: true });
    window.speechSynthesis.speak(u);
  });
}

function waitMs(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve) => {
    if (ms <= 0 || signal.aborted) {
      resolve();
      return;
    }
    const t = window.setTimeout(resolve, ms);
    signal.addEventListener("abort", () => {
      window.clearTimeout(t);
      resolve();
    }, { once: true });
  });
}

export function TankRobotCourse() {
  const { send, state } = useRobot();
  const connected = Boolean(state?.connected || ((state?.mode ?? -1) >= 0 && (state?.frames ?? 0) > 0));
  const [started, setStarted] = useState(false);
  const [idx, setIdx] = useState(0);
  const [paused, setPaused] = useState(false);
  const [remain, setRemain] = useState(0);
  const [status, setStatus] = useState("点击开始上课");
  const [picked, setPicked] = useState<number | null>(null);
  const [parts, setParts] = useState<string[]>([]);
  const [lastCueLabel, setLastCueLabel] = useState("");
  const abortRef = useRef<AbortController | null>(null);
  const pausedRef = useRef(false);
  const autoRef = useRef(true);
  const lastCueAt = useRef(0);

  const node: TankNode = TANK_NODES[idx];
  pausedRef.current = paused;

  const cueRobot = useCallback((action: ClassroomCue | BumiActionId) => {
    const now = Date.now();
    if (now - lastCueAt.current < CUE_GAP_MS && action !== "default") return;
    lastCueAt.current = now;
    setLastCueLabel(CUE_LABEL[action as ClassroomCue] || String(action));
    const extra = action === "default" ? { ver: 0, hor: 0 } : { ver: 0.3, hor: 0 };
    void send(action as BumiActionId, extra)
      .then(() => {
        if (action === "tear") {
          window.setTimeout(() => {
            void send("switch", { ver: 0, hor: 0 }).catch(() => {});
          }, 3200);
        }
      })
      .catch(() => {});
  }, [send]);

  const stopAll = useCallback(() => {
    abortRef.current?.abort();
    window.speechSynthesis?.cancel();
  }, []);

  const go = useCallback((next: number) => {
    const clamped = Math.max(0, Math.min(TANK_NODES.length - 1, next));
    stopAll();
    setPicked(null);
    setRemain(0);
    setIdx(clamped);
  }, [stopAll]);

  const completeAndNext = useCallback(() => {
    const n = TANK_NODES[idx];
    if (n.robotOnComplete) cueRobot(n.robotOnComplete);
    go(idx + 1);
  }, [cueRobot, go, idx]);

  useEffect(() => {
    if (!started) return;
    const ac = new AbortController();
    abortRef.current = ac;
    const { signal } = ac;
    const n = TANK_NODES[idx];
    autoRef.current = true;
    setStatus(n.title);
    if (n.robot) cueRobot(n.robot);

    (async () => {
      try {
        if (n.tts) await speak(n.tts, signal);
        if (signal.aborted) return;
        if (n.wait > 0) {
          for (let s = n.wait; s > 0; s--) {
            if (signal.aborted) return;
            while (pausedRef.current && !signal.aborted) await waitMs(200, signal);
            setRemain(s);
            await waitMs(1000, signal);
          }
          setRemain(0);
        }
        if (signal.aborted || !autoRef.current) return;
        if (idx < TANK_NODES.length - 1) go(idx + 1);
        else setStatus("课程结束，挥挥手说再见");
      } catch {
        /* skip */
      }
    })();

    return () => {
      ac.abort();
      window.speechSynthesis?.cancel();
    };
  }, [started, idx, go, cueRobot]);

  const replayTts = () => {
    if (node.tts) {
      const ac = new AbortController();
      void speak(node.tts, ac.signal);
    }
  };

  if (!started) {
    return (
      <div className="flex min-h-[100dvh] flex-col items-center justify-center bg-gradient-to-b from-emerald-800 via-lime-700 to-amber-200 p-6 text-center">
        <div className="max-w-xl rounded-[2rem] border-4 border-white bg-white/90 px-8 py-10 shadow-2xl">
          <div className="text-6xl">🛡️</div>
          <h1 className="mt-3 text-3xl font-black text-emerald-900 md:text-4xl">坦克机器人</h1>
          <p className="mt-2 text-stone-600">幼儿 STEAM · {TANK_NODES.length} 步互动课堂 · 可外联小布米</p>
          <p className="mt-1 text-sm text-stone-500">问好挥手、紧张擦泪、表扬欢呼、约定握手</p>
          <button
            type="button"
            onClick={() => setStarted(true)}
            className="mt-8 rounded-full bg-orange-500 px-10 py-4 text-2xl font-black text-white shadow-lg active:scale-95"
          >
            开始上课
          </button>
          <p className="mt-4 text-sm text-stone-500">
            {connected ? "小布米已连接，开场会挥手问好" : "未连接也可预览课件；连上后动作才会发出"}
          </p>
        </div>
      </div>
    );
  }

  const img = node.media ? tankMediaUrl(node.media) : "";
  const cueHint = node.robot
    ? `本页：${CUE_LABEL[node.robot]}`
    : node.robotOnComplete
      ? `搭好了：${CUE_LABEL[node.robotOnComplete]}`
      : node.quiz
        ? "答对欢呼 · 答错擦泪"
        : node.pickParts
          ? "点齐三部分会挥手"
          : "";

  return (
    <div className="relative min-h-[100dvh] overflow-hidden bg-gradient-to-b from-emerald-900 via-lime-800 to-amber-100 text-stone-900">
      <div className="absolute top-3 right-3 left-3 z-20 flex items-center gap-3">
        <span className="rounded-full bg-emerald-950/80 px-3 py-1 text-xs font-bold text-white">{node.phase}</span>
        <div className="h-2 flex-1 overflow-hidden rounded-full bg-white/30">
          <div
            className="h-full bg-orange-400"
            style={{ width: `${((idx + 1) / TANK_NODES.length) * 100}%` }}
          />
        </div>
        <span className="rounded-lg bg-white/80 px-2 py-0.5 font-mono text-sm font-bold">
          {idx + 1}/{TANK_NODES.length}
        </span>
      </div>

      <div className="flex min-h-[100dvh] flex-col gap-3 px-3 pt-14 pb-36 md:flex-row md:px-6">
        <div className="relative flex min-h-[40vh] flex-1 items-center justify-center overflow-hidden rounded-3xl border-4 border-white bg-white/90 shadow-2xl md:min-h-0">
          {img ? (
            <img src={img} alt={node.title} className="max-h-full max-w-full object-contain" draggable={false} />
          ) : (
            <div className="text-8xl">🛡️</div>
          )}
          {remain > 0 && (
            <div className="absolute top-4 right-4 rounded-2xl bg-orange-500 px-4 py-2 text-xl font-black text-white shadow-lg">
              {remain >= 60 ? `${Math.floor(remain / 60)}:${String(remain % 60).padStart(2, "0")}` : `${remain}s`}
            </div>
          )}
        </div>

        <div className="flex min-h-0 w-full flex-col gap-3 md:w-[38%]">
          <div className="flex-1 overflow-auto rounded-3xl border-4 border-white bg-white/92 p-5 shadow-xl">
            <h2 className="mb-3 text-2xl font-black text-emerald-900">{node.title}</h2>
            <p className="text-lg leading-relaxed text-stone-700">{node.tts || "看大屏幕，跟着小布米一起做。"}</p>
            <p className="mt-3 text-sm font-bold text-emerald-700">
              小布米：{cueHint || "本页不自动动"}
              {lastCueLabel ? ` · 刚才 ${lastCueLabel}` : ""}
              {connected ? "" : " · 未连接"}
            </p>
          </div>

          {node.pickParts && (
            <div className="flex gap-2">
              {["底盘", "炮台", "大眼睛"].map((p) => (
                <button
                  key={p}
                  type="button"
                  onClick={() => {
                    setParts((prev) => {
                      if (prev.includes(p)) return prev;
                      const next = [...prev, p];
                      if (next.length === 3) cueRobot("swing");
                      return next;
                    });
                  }}
                  className={`flex-1 rounded-2xl border-2 py-3 font-black ${
                    parts.includes(p)
                      ? "border-emerald-700 bg-emerald-400 text-emerald-950"
                      : "border-lime-300 bg-white text-emerald-900"
                  }`}
                >
                  {p}{parts.includes(p) ? " ✓" : ""}
                </button>
              ))}
            </div>
          )}

          {node.quiz && (
            <div className="flex flex-col gap-2">
              {node.quiz.options.map((opt, i) => (
                <button
                  key={opt}
                  type="button"
                  onClick={() => {
                    setPicked(i);
                    cueRobot(i === node.quiz!.answer ? "cheer" : "swing");
                  }}
                  className={`rounded-2xl border-2 px-4 py-3 text-left font-bold ${
                    picked === i
                      ? i === node.quiz!.answer
                        ? "border-emerald-700 bg-emerald-400"
                        : "border-rose-600 bg-rose-300"
                      : "border-lime-200 bg-white hover:bg-lime-50"
                  }`}
                >
                  {opt}
                </button>
              ))}
            </div>
          )}

          {node.wait >= 60 && remain > 0 && (
            <button
              type="button"
              onClick={completeAndNext}
              className="rounded-2xl bg-emerald-500 py-3 font-black text-white hover:bg-emerald-600"
            >
              {node.wait >= 100 ? "做好了，继续上课" : "搭好了，继续上课"}
            </button>
          )}
        </div>
      </div>

      <div className="absolute right-3 bottom-3 left-3 z-20 flex flex-col gap-2 rounded-2xl bg-emerald-950/90 px-3 py-2 text-white">
        <div className="flex flex-wrap items-center gap-1">
          <span className="mr-1 text-xs text-lime-200">老师点选</span>
          {TEACHER_CUES.map((c) => (
            <button
              key={c.id}
              type="button"
              title={CUE_LABEL[c.id]}
              className="rounded-lg bg-white/10 px-2 py-1 text-sm font-bold hover:bg-white/20"
              onClick={() => cueRobot(c.id)}
            >
              {c.icon} {CUE_LABEL[c.id]}
            </button>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" className="rounded-lg p-2 hover:bg-white/10" disabled={idx === 0} onClick={() => go(idx - 1)}>
            <ChevronLeft />
          </button>
          <button type="button" className="rounded-lg p-2 hover:bg-white/10" onClick={() => setPaused((p) => !p)}>
            {paused ? <Play /> : <Pause />}
          </button>
          <button
            type="button"
            className="flex items-center gap-1 rounded-lg bg-orange-500 px-3 py-2 font-bold hover:bg-orange-600"
            onClick={() => go(idx + 1)}
          >
            <FastForward size={16} /> 下一步
          </button>
          <button type="button" className="rounded-lg p-2 hover:bg-white/10" onClick={replayTts} title="再读一遍">
            <Volume2 />
          </button>
          <span className="flex-1 truncate text-sm text-lime-100">
            {status}{paused ? " · 已暂停计时" : ""}
          </span>
        </div>
      </div>
    </div>
  );
}
