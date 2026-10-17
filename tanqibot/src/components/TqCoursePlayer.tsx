"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ChevronLeft, FastForward, Pause, Play, Volume2 } from "lucide-react";
import { CUE_LABEL, type BumiCue, type CoursePage, type CourseRobot, type CourseVoice } from "@/data/courseTypes";
import { loadCoursePackage, mediaUrl, resolveCourseRuntime } from "@/lib/courseLoader";
import { useRobot } from "@/components/RobotProvider";
import {
  bumiRobotSpeakMp3,
  bumiRobotSpeakStop,
  bumiSpeakStop,
  urlToBase64,
  type BumiActionId,
} from "@/lib/bumi";
import { appLog } from "@/lib/appLog";

const CUE_GAP_MS = 4000;
const TEACHER_CUES: { id: BumiCue; icon: string }[] = [
  { id: "swing", icon: "👋" },
  { id: "shake", icon: "🤝" },
  { id: "cheer", icon: "🎉" },
  { id: "tear", icon: "😢" },
  { id: "default", icon: "🛑" },
];

function speakBrowser(text: string, signal: AbortSignal): Promise<void> {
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

function playAudioUrl(url: string, signal: AbortSignal): Promise<void> {
  return new Promise((resolve) => {
    const audio = new Audio(url);
    const done = () => {
      audio.pause();
      resolve();
    };
    audio.onended = done;
    audio.onerror = done;
    if (signal.aborted) {
      done();
      return;
    }
    signal.addEventListener("abort", done, { once: true });
    void audio.play().catch(done);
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

function pageTitle(page: CoursePage, index: number): string {
  if (page.type === "互动题页") return "互动问答";
  const t = (page.text || "").trim();
  if (t.length <= 16) return t || `第 ${index + 1} 页`;
  return t.slice(0, 16) + "…";
}

export function TqCoursePlayer({
  book,
  lesson,
  preferDisk,
}: {
  book: string;
  lesson: string;
  /** undefined = 自动：Pad 安装包读 C:\\course，本机开发读内置 */
  preferDisk?: boolean;
}) {
  const { send, state, emergencyStop } = useRobot();
  const connected = Boolean(state?.connected || ((state?.mode ?? -1) >= 0 && (state?.frames ?? 0) > 0));

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [base, setBase] = useState("");
  const [fromDisk, setFromDisk] = useState(false);
  const [course, setCourse] = useState<CourseRobot | null>(null);
  const [voice, setVoice] = useState<CourseVoice | null>(null);

  const [started, setStarted] = useState(false);
  const [idx, setIdx] = useState(0);
  const [paused, setPaused] = useState(false);
  const [remain, setRemain] = useState(0);
  const [status, setStatus] = useState("加载课程…");
  const [picked, setPicked] = useState<number | null>(null);
  const [lastCueLabel, setLastCueLabel] = useState("");
  const [robotSpeakHint, setRobotSpeakHint] = useState("");
  const abortRef = useRef<AbortController | null>(null);
  const pausedRef = useRef(false);
  const autoRef = useRef(true);
  const lastCueAt = useRef(0);
  const audioFxRef = useRef<HTMLAudioElement | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError("");
    (async () => {
      try {
        let useDisk = preferDisk;
        if (useDisk === undefined) {
          const rt = await resolveCourseRuntime();
          useDisk = Boolean(rt?.preferDisk);
        }
        const pkg = await loadCoursePackage(book, lesson, { preferDisk: useDisk });
        if (cancelled) return;
        setBase(pkg.base);
        setFromDisk(pkg.fromDisk);
        setCourse(pkg.course);
        setVoice(pkg.voice);
        setStatus("点击开始上课");
      } catch (e) {
        if (!cancelled) setError(e instanceof Error ? e.message : "加载失败");
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [book, lesson, preferDisk]);

  const pages = course?.pages || [];
  const page: CoursePage | undefined = pages[idx];
  pausedRef.current = paused;

  const cueRobot = useCallback(
    (action?: BumiCue | null) => {
      if (!action) return;
      const now = Date.now();
      if (now - lastCueAt.current < CUE_GAP_MS && action !== "default") return;
      lastCueAt.current = now;
      setLastCueLabel(CUE_LABEL[action] || String(action));
      const extra = action === "default" ? { ver: 0, hor: 0 } : { ver: 0.3, hor: 0 };
      void send(action as BumiActionId, extra).catch(() => {});
    },
    [send]
  );

  const stopAll = useCallback(() => {
    abortRef.current?.abort();
    window.speechSynthesis?.cancel();
    if (audioFxRef.current) {
      audioFxRef.current.pause();
      audioFxRef.current = null;
    }
    void bumiSpeakStop();
    void bumiRobotSpeakStop();
    void appLog("course", "stopAll");
  }, []);

  const go = useCallback(
    (next: number) => {
      const clamped = Math.max(0, Math.min(pages.length - 1, next));
      stopAll();
      setPicked(null);
      setRemain(0);
      setIdx(clamped);
    },
    [pages.length, stopAll]
  );

  const completeAndNext = useCallback(() => {
    const p = pages[idx];
    cueRobot(p?.bumi?.onComplete);
    if (idx < pages.length - 1) go(idx + 1);
    else setStatus("课程结束");
  }, [cueRobot, go, idx, pages]);

  const narrate = useCallback(
    async (p: CoursePage, pageIndex: number, signal: AbortSignal) => {
      const vp = voice?.pages?.find((x) => x.index === pageIndex);
      const segs = vp?.segments || [];
      if (segs.length) {
        for (const seg of segs) {
          if (signal.aborted) return;
          if (seg.file) {
            const url = mediaUrl(base, seg.file);
            void appLog("course", `narrate page=${pageIndex} file=${seg.file}`);
            // Pad local preview + robot MediaController speakers
            try {
              const b64 = await urlToBase64(url);
              if (signal.aborted) return;
              const r = await bumiRobotSpeakMp3(b64);
              void appLog("course", "robot_speak result", r);
              if (r.ok) {
                setRobotSpeakHint(r.backend ? `小布米播报中 · ${r.backend}` : "小布米播报中");
              } else {
                setRobotSpeakHint(r.error ? `小布米未播: ${r.error}` : "小布米未播");
              }
            } catch (e) {
              const msg = e instanceof Error ? e.message : String(e);
              setRobotSpeakHint(`小布米未播: ${msg}`);
              void appLog("course", "robot_speak exception", { error: msg });
            }
            await playAudioUrl(url, signal);
          } else if (seg.text) {
            await speakBrowser(seg.text, signal);
          }
        }
        return;
      }
      if (p.text) await speakBrowser(p.text, signal);
    },
    [base, voice]
  );

  useEffect(() => {
    if (!started || !page) return;
    const ac = new AbortController();
    abortRef.current = ac;
    const { signal } = ac;
    autoRef.current = true;
    setStatus(pageTitle(page, idx));
    cueRobot(page.bumi?.onEnter);

    // optional BGM / SFX on page
    if (page.audio) {
      const fx = new Audio(mediaUrl(base, page.audio));
      fx.loop = true;
      audioFxRef.current = fx;
      void fx.play().catch(() => {});
    }

    (async () => {
      try {
        await narrate(page, idx, signal);
        if (signal.aborted) return;

        const waitSec = Math.floor((page.duration || 0) / 1000);
        // duration 0 on video: wait for teacher / video element ended handled separately
        if (waitSec > 0) {
          for (let s = waitSec; s > 0; s--) {
            if (signal.aborted) return;
            while (pausedRef.current && !signal.aborted) await waitMs(200, signal);
            setRemain(s);
            await waitMs(1000, signal);
          }
          setRemain(0);
        }

        if (signal.aborted || !autoRef.current) return;
        // long activities / quiz wait for teacher
        if (page.type === "互动题页" || waitSec >= 60 || (page.duration === 0 && page.image?.endsWith(".mp4"))) {
          setStatus("老师点「下一步」或「做好了」继续");
          return;
        }
        if (idx < pages.length - 1) go(idx + 1);
        else setStatus("课程结束，挥挥手说再见");
      } catch {
        /* skip */
      }
    })();

    return () => {
      ac.abort();
      window.speechSynthesis?.cancel();
      if (audioFxRef.current) {
        audioFxRef.current.pause();
        audioFxRef.current = null;
      }
    };
  }, [started, idx, page, pages.length, cueRobot, narrate, go, base]);

  const mediaSrc = useMemo(() => (page?.image ? mediaUrl(base, page.image) : ""), [base, page]);
  const isVideo = Boolean(page?.image?.toLowerCase().endsWith(".mp4"));

  if (loading) {
    return (
      <div className="flex min-h-[100dvh] items-center justify-center bg-slate-900 text-white">
        加载课程…
      </div>
    );
  }
  if (error || !course) {
    return (
      <div className="flex min-h-[100dvh] flex-col items-center justify-center gap-3 bg-slate-900 p-6 text-center text-white">
        <p className="text-rose-300">{error || "课程不存在"}</p>
      </div>
    );
  }

  if (!started) {
    return (
      <div className="flex min-h-[100dvh] flex-col items-center justify-center bg-gradient-to-b from-sky-900 via-cyan-800 to-amber-100 p-6 text-center">
        <div className="max-w-xl rounded-[2rem] border-4 border-white bg-white/90 px-8 py-10 shadow-2xl">
          <div className="text-6xl">🔭</div>
          <p className="mt-2 text-sm font-bold text-cyan-800">{course.category}</p>
          <h1 className="mt-1 text-3xl font-black text-sky-950 md:text-4xl">{course.title}</h1>
          <p className="mt-2 text-stone-600">
            {pages.length} 页 · Bumi 互动
            {voice?.engine?.includes("fallback") ? " · 系统朗读（可后补 MP3）" : " · 预生成语音"}
            {fromDisk ? " · C:\\course" : " · 内置包"}
          </p>
          <button
            type="button"
            onClick={() => setStarted(true)}
            className="mt-8 rounded-full bg-orange-500 px-10 py-4 text-2xl font-black text-white shadow-lg active:scale-95"
          >
            开始上课
          </button>
          <p className="mt-4 text-sm text-stone-500">
            {connected
              ? "小布米已连接：旁白会推到机身扬声器（需 EDU MediaController + ffmpeg）"
              : "未连接也可预览；连上后动作与机身播报才会发出"}
          </p>
          <p className="mt-1 text-xs text-stone-400">日志：C:\course\logs 或 %APPDATA%\tanqiBot\logs</p>
        </div>
      </div>
    );
  }

  if (!page) return null;

  const cueHint = page.bumi?.onEnter
    ? `本页：${CUE_LABEL[page.bumi.onEnter]}`
    : page.bumi?.onComplete
      ? `做好了：${CUE_LABEL[page.bumi.onComplete]}`
      : page.type === "互动题页"
        ? "答对欢呼 · 答错擦泪"
        : "";

  return (
    <div className="relative min-h-[100dvh] overflow-hidden bg-gradient-to-b from-sky-950 via-cyan-900 to-amber-100 text-stone-900">
      <div className="absolute top-3 right-3 left-3 z-20 flex items-center gap-3">
        <span className="rounded-full bg-sky-950/80 px-3 py-1 text-xs font-bold text-white">
          {course.category}
        </span>
        <div className="h-2 flex-1 overflow-hidden rounded-full bg-white/30">
          <div
            className="h-full bg-orange-400"
            style={{ width: `${((idx + 1) / pages.length) * 100}%` }}
          />
        </div>
        <span className="rounded-lg bg-white/80 px-2 py-0.5 font-mono text-sm font-bold">
          {idx + 1}/{pages.length}
        </span>
      </div>

      <div className="flex min-h-[100dvh] flex-col gap-3 px-3 pt-14 pb-36 md:flex-row md:px-6">
        <div className="relative flex min-h-[40vh] flex-1 items-center justify-center overflow-hidden rounded-3xl border-4 border-white bg-white/90 shadow-2xl md:min-h-0">
          {isVideo && mediaSrc ? (
            <video
              key={mediaSrc}
              src={mediaSrc}
              className="max-h-full max-w-full"
              controls
              playsInline
              autoPlay
            />
          ) : mediaSrc ? (
            <img src={mediaSrc} alt="" className="max-h-full max-w-full object-contain" draggable={false} />
          ) : (
            <div className="text-8xl">🔭</div>
          )}
          {remain > 0 && (
            <div className="absolute top-4 right-4 rounded-2xl bg-orange-500 px-4 py-2 text-xl font-black text-white shadow-lg">
              {remain >= 60
                ? `${Math.floor(remain / 60)}:${String(remain % 60).padStart(2, "0")}`
                : `${remain}s`}
            </div>
          )}
        </div>

        <div className="flex min-h-0 w-full flex-col gap-3 md:w-[38%]">
          <div className="flex-1 overflow-auto rounded-3xl border-4 border-white bg-white/92 p-5 shadow-xl">
            <h2 className="mb-3 text-2xl font-black text-sky-950">{pageTitle(page, idx)}</h2>
            <p className="text-lg leading-relaxed text-stone-700">
              {page.question || page.text || "看大屏幕，跟着小布米一起做。"}
            </p>
            {robotSpeakHint ? (
              <p className="mt-3 text-sm font-semibold text-cyan-800">{robotSpeakHint}</p>
            ) : null}
            <p className="mt-3 text-sm font-bold text-cyan-800">
              小布米：{cueHint || "本页不自动动"}
              {lastCueLabel ? ` · 刚才 ${lastCueLabel}` : ""}
              {connected ? "" : " · 未连接"}
            </p>
          </div>

          {page.type === "互动题页" && page.options && (
            <div className="flex flex-col gap-2">
              {page.options.map((opt, i) => (
                <button
                  key={opt}
                  type="button"
                  onClick={() => {
                    setPicked(i);
                    const okAns = i === (page.correct ?? 0);
                    cueRobot(okAns ? page.bumiOnCorrect || "cheer" : page.bumiOnWrong || "tear");
                    const vp = voice?.pages?.find((x) => x.index === idx);
                    const clip = okAns ? vp?.success : vp?.fail;
                    const ac = new AbortController();
                    if (clip?.file) {
                      const url = mediaUrl(base, clip.file);
                      void urlToBase64(url)
                        .then((b64) => bumiRobotSpeakMp3(b64))
                        .then((r) => appLog("course", "quiz robot_speak", r))
                        .catch((e) => appLog("course", "quiz robot_speak fail", { error: String(e) }));
                      void playAudioUrl(url, ac.signal);
                    } else {
                      const feedback = okAns ? page.successText : page.failText;
                      if (feedback) void speakBrowser(feedback, ac.signal);
                    }
                  }}
                  className={`rounded-2xl border-2 px-4 py-3 text-left font-bold ${
                    picked === i
                      ? i === (page.correct ?? 0)
                        ? "border-emerald-700 bg-emerald-400"
                        : "border-rose-600 bg-rose-300"
                      : "border-cyan-200 bg-white hover:bg-cyan-50"
                  }`}
                >
                  {opt}
                </button>
              ))}
            </div>
          )}

          {((page.duration || 0) >= 60000 || page.duration === 0) && (
            <button
              type="button"
              onClick={completeAndNext}
              className="rounded-2xl bg-emerald-500 py-3 font-black text-white hover:bg-emerald-600"
            >
              做好了，继续上课
            </button>
          )}
        </div>
      </div>

      <div className="absolute right-3 bottom-3 left-3 z-20 flex flex-col gap-2 rounded-2xl bg-sky-950/90 px-3 py-2 text-white">
        <div className="flex flex-wrap items-center gap-1">
          <span className="mr-1 text-xs text-cyan-200">老师点选</span>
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
          <button
            type="button"
            className="ml-auto rounded-lg bg-rose-500/90 px-3 py-1 text-sm font-black"
            onClick={() => {
              stopAll();
              void emergencyStop();
              cueRobot("default");
              setPaused(true);
              setStatus("已急停");
            }}
          >
            急停
          </button>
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
          <button
            type="button"
            className="rounded-lg p-2 hover:bg-white/10"
            title="再读一遍"
            onClick={() => {
              if (!page) return;
              const ac = new AbortController();
              void narrate(page, idx, ac.signal);
            }}
          >
            <Volume2 />
          </button>
          <span className="flex-1 truncate text-sm text-cyan-100">
            {status}
            {paused ? " · 已暂停计时" : ""}
          </span>
        </div>
      </div>
    </div>
  );
}
