"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type MouseEvent, type PointerEvent } from "react";
import { ChevronLeft, ChevronRight, Maximize2, Minimize2, MoreHorizontal, Pause, Play } from "lucide-react";
import { CUE_LABEL, type BumiCue, type CoursePage, type CourseRobot, type CourseVoice, type WalkStep } from "@/data/courseTypes";
import { loadCoursePackage, mediaUrl, resolveCourseRuntime } from "@/lib/courseLoader";
import { useCourseUi } from "@/components/course-ui-context";
import { useRobot } from "@/components/RobotProvider";
import {
  bumiCmd,
  bumiDiag,
  bumiJog,
  bumiState,
  bumiRobotSpeakMp3,
  bumiRobotSpeakStop,
  waitForRobotSpeakIdle,
  bumiSpeakStop,
  urlToBase64,
  type BumiActionId,
} from "@/lib/bumi";
import { appLog } from "@/lib/appLog";

const CUE_GAP_MS = 2500;
const SPEAK_STOP_GAP_MS = 400;
/** Teacher cues shown under "…" — no tear / quiet-stop on chrome. */
const TEACHER_CUES: { id: BumiCue; icon: string }[] = [
  { id: "swing", icon: "👋" },
  { id: "shake", icon: "🤝" },
  { id: "cheer", icon: "🎉" },
];

function formatClock(sec: number): string {
  if (!Number.isFinite(sec) || sec < 0) return "00:00";
  const s = Math.floor(sec);
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`;
}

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

type AudioRoute = "robot" | "both" | "pad";
const ROUTE_KEY = "tq.audioRoute";
/** Traditional HTMLAudio volume boost (no Web Audio — avoids silent AudioContext). */
const MP3_LOUDER = 1.3;
const WALK_MS = 1500;
const WALK_SPEED = 0.45;
/** Legacy BumiServer without /api/jog: single pulse only — never 100ms storm. */
const WALK_FALLBACK_MS = 450;

/** Semantic speeds; BumiServer pack (BUMI_CMD_PACK) maps to wire axes. Left/right = pure yaw. */
const WALK_MOTION: Record<WalkStep, { ver: number; hor: number; label: string }> = {
  forward: { ver: WALK_SPEED, hor: 0, label: "向前" },
  back: { ver: -WALK_SPEED, hor: 0, label: "向后" },
  left: { ver: 0, hor: WALK_SPEED, label: "左转" },
  right: { ver: 0, hor: -WALK_SPEED, label: "右转" },
};

function setPadVolume(audio: HTMLAudioElement, volume: number) {
  audio.volume = Math.max(0, Math.min(1, Math.max(0, volume) * MP3_LOUDER));
}

interface PlayAudioOpts {
  volume?: number;
  /** Hold element so pause/resume keeps currentTime. */
  holdRef?: { current: HTMLAudioElement | null };
  /** When true, pause element; when false again, resume from currentTime. */
  pausedRef?: { current: boolean };
}

/** Pad / 双播：本机 HTMLAudio；支持暂停续播（不销毁 element）。 */
function playAudioUrl(url: string, signal: AbortSignal, opts: PlayAudioOpts = {}): Promise<void> {
  const volume = opts.volume ?? 1;
  return new Promise((resolve, reject) => {
    const audio = new Audio(url);
    setPadVolume(audio, volume);
    if (opts.holdRef) opts.holdRef.current = audio;
    let settled = false;
    let pollId = 0;
    const finish = (err?: Error) => {
      if (settled) return;
      settled = true;
      if (pollId) window.clearInterval(pollId);
      if (opts.holdRef?.current === audio) opts.holdRef.current = null;
      audio.pause();
      if (err) reject(err);
      else resolve();
    };
    audio.onended = () => finish();
    audio.onerror = () => finish(new Error("本机音频无法播放"));
    if (signal.aborted) {
      finish();
      return;
    }
    signal.addEventListener("abort", () => finish(), { once: true });
    if (opts.pausedRef) {
      pollId = window.setInterval(() => {
        if (settled || signal.aborted) return;
        if (opts.pausedRef!.current) {
          if (!audio.paused) audio.pause();
        } else if (audio.paused && !audio.ended && audio.currentTime > 0) {
          void audio.play().catch(() => {});
        }
      }, 200);
    }
    void audio.play().catch((e) => {
      const msg = e instanceof Error ? e.message : String(e);
      finish(new Error(msg || "本机音频无法播放"));
    });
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

function RouteBar({
  value,
  onChange,
  tone = "light",
}: {
  value: AudioRoute;
  onChange: (next: AudioRoute) => void;
  tone?: "light" | "dark";
}) {
  const items: { id: AudioRoute; label: string }[] = [
    { id: "robot", label: "仅小布米" },
    { id: "both", label: "双播" },
    { id: "pad", label: "仅 Pad" },
  ];
  return (
    <div className={`flex flex-wrap justify-center gap-1.5 ${tone === "light" ? "mt-3" : ""}`}>
      {items.map((it) => (
        <button
          key={it.id}
          type="button"
          onClick={() => onChange(it.id)}
          className={`rounded-full px-2.5 py-1 text-xs font-bold sm:text-sm ${
            tone === "dark"
              ? value === it.id
                ? "bg-cyan-400 text-sky-950"
                : "bg-white/20 text-white"
              : value === it.id
                ? "bg-sky-700 text-white"
                : "bg-stone-100 text-stone-700"
          }`}
        >
          {it.label}
        </button>
      ))}
    </div>
  );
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
  const { courseFullscreen, setCourseFullscreen } = useCourseUi();
  const connected = Boolean(state?.connected || ((state?.mode ?? -1) >= 0 && (state?.frames ?? 0) > 0));

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [base, setBase] = useState("");
  const [fromDisk, setFromDisk] = useState(false);
  const [course, setCourse] = useState<CourseRobot | null>(null);
  const [voice, setVoice] = useState<CourseVoice | null>(null);

  const [started, setStarted] = useState(false);
  const [moreOpen, setMoreOpen] = useState(false);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const [videoTime, setVideoTime] = useState(0);
  const [videoDur, setVideoDur] = useState(0);
  const [videoPlaying, setVideoPlaying] = useState(false);
  const seekingRef = useRef(false);
  const videoWasPlayingRef = useRef(false);
  const [idx, setIdx] = useState(0);
  const [paused, setPaused] = useState(false);
  const [remain, setRemain] = useState(0);
  const [status, setStatus] = useState("加载课程…");
  const [picked, setPicked] = useState<number | null>(null);
  const [lastCueLabel, setLastCueLabel] = useState("");
  const [robotSpeakHint, setRobotSpeakHint] = useState("");
  const [audioRoute, setAudioRoute] = useState<AudioRoute>("both");
  const abortRef = useRef<AbortController | null>(null);
  const pausedRef = useRef(false);
  const autoRef = useRef(true);
  const lastCueAt = useRef(0);
  const audioFxRef = useRef<HTMLAudioElement | null>(null);
  const narrateAudioRef = useRef<HTMLAudioElement | null>(null);
  const walkTimer = useRef<number | null>(null);
  const walkGen = useRef(0);
  const walkHeld = useRef(false);
  const jogOk = useRef<boolean | null>(null);
  const lastSpeakStopAt = useRef(0);
  const linkDownRef = useRef(false);

  useEffect(() => {
    try {
      const saved = localStorage.getItem(ROUTE_KEY);
      if (saved === "robot" || saved === "both" || saved === "pad") setAudioRoute(saved);
    } catch {
      /* ignore */
    }
  }, []);

  const chooseRoute = useCallback((next: AudioRoute) => {
    setAudioRoute(next);
    try {
      localStorage.setItem(ROUTE_KEY, next);
    } catch {
      /* ignore */
    }
    void appLog("course", `audio route=${next}`);
  }, []);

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

  const markLinkDown = useCallback((msg: string) => {
    linkDownRef.current = true;
    setLastCueLabel(msg);
    setStatus("机器人链路断开，将自动重试…");
  }, []);

  const clearLinkDown = useCallback((msg?: string) => {
    if (!linkDownRef.current) return;
    linkDownRef.current = false;
    if (msg) {
      setLastCueLabel(msg);
      setStatus(msg);
    }
  }, []);

  const cueRobot = useCallback(
    (action?: BumiCue | null) => {
      if (!action) return;
      if (linkDownRef.current && action !== "default") {
        setLastCueLabel("链路断开，无法动作");
        return;
      }
      const now = Date.now();
      if (now - lastCueAt.current < CUE_GAP_MS && action !== "default") {
        const left = Math.ceil((CUE_GAP_MS - (now - lastCueAt.current)) / 1000);
        setLastCueLabel(`冷却中 ${left}s`);
        return;
      }
      lastCueAt.current = now;
      setLastCueLabel(CUE_LABEL[action] || String(action));
      const extra = action === "default" ? { ver: 0, hor: 0 } : { ver: 0.3, hor: 0 };
      void send(action as BumiActionId, extra)
        .then(() => {
          clearLinkDown();
        })
        .catch((e) => {
          const msg = e instanceof Error ? e.message : "动作失败";
          setLastCueLabel(msg);
          if ((e as { dds_unmatched?: boolean })?.dds_unmatched) {
            markLinkDown(msg);
          }
          void appLog("course", "cue fail", { action, error: msg });
        });
    },
    [send, clearLinkDown, markLinkDown]
  );

  const clearWalkTimer = useCallback(() => {
    if (walkTimer.current) {
      window.clearInterval(walkTimer.current);
      walkTimer.current = null;
    }
  }, []);

  const haltWalk = useCallback((label = "停下") => {
    walkGen.current += 1;
    walkHeld.current = false;
    clearWalkTimer();
    setLastCueLabel(label);
    // Prefer default only when jog is known-unsupported (avoids jog 404 spam).
    if (jogOk.current === false) {
      void bumiCmd("default", { ver: 0, hor: 0 }).catch(() => {});
      return;
    }
    void bumiJog({ stop: true }).then((r) => {
      if (r.unsupported) {
        jogOk.current = false;
        void bumiCmd("default", { ver: 0, hor: 0 }).catch(() => {});
      }
    }).catch(() => {
      void bumiCmd("default", { ver: 0, hor: 0 }).catch(() => {});
    });
  }, [clearWalkTimer]);

  const beginWalk = useCallback((dir: WalkStep) => {
    if (linkDownRef.current) {
      setLastCueLabel("链路断开，无法行走");
      return;
    }
    const gen = ++walkGen.current;
    clearWalkTimer();
    const m = WALK_MOTION[dir];
    setLastCueLabel(`${m.label} · 按住`);

    /** Old server without /api/jog: one walk + slow re-pulse while held. Never 100ms storm. */
    const fallback = () => {
      if (walkGen.current !== gen) return;
      jogOk.current = false;
      setLastCueLabel(`${m.label} · 兼容模式（请升级 BumiServer）`);
      let busy = false;
      const pulse = () => {
        if (walkGen.current !== gen || !walkHeld.current || busy) return;
        busy = true;
        void bumiCmd("walk", { ver: m.ver, hor: m.hor })
          .catch((e) => {
            if (walkGen.current === gen) {
              const msg = e instanceof Error ? e.message : "走路失败";
              setLastCueLabel(msg);
              if ((e as { dds_unmatched?: boolean })?.dds_unmatched) {
                markLinkDown(msg);
                walkGen.current += 1;
                clearWalkTimer();
              }
            }
          })
          .finally(() => {
            busy = false;
          });
      };
      pulse();
      walkTimer.current = window.setInterval(pulse, WALK_FALLBACK_MS);
    };

    if (jogOk.current === false) {
      fallback();
      return;
    }
    void bumiJog({ ver: m.ver, hor: m.hor }).then((r) => {
      if (walkGen.current !== gen) {
        if (!r.unsupported) void bumiJog({ stop: true }).catch(() => {});
        return;
      }
      if (r.unsupported) {
        fallback();
        return;
      }
      if (r.dds_unmatched) {
        markLinkDown(r.error || "链路断开");
        return;
      }
      if (!r.ok) setLastCueLabel(r.error || "走路失败");
      else {
        jogOk.current = true;
        clearLinkDown();
      }
    }).catch(() => {
      if (walkGen.current === gen) fallback();
    });
  }, [clearWalkTimer, clearLinkDown, markLinkDown]);

  const stepWalk = useCallback(
    (dir: WalkStep | "stop") => {
      if (dir === "stop") {
        haltWalk();
        return;
      }
      beginWalk(dir);
      const gen = walkGen.current;
      window.setTimeout(() => {
        if (walkGen.current === gen && !walkHeld.current) haltWalk(WALK_MOTION[dir].label);
      }, WALK_MS);
    },
    [beginWalk, haltWalk]
  );

  const stopSpeakDebounced = useCallback(() => {
    const now = Date.now();
    if (now - lastSpeakStopAt.current < SPEAK_STOP_GAP_MS) return;
    lastSpeakStopAt.current = now;
    void bumiSpeakStop();
    if (audioRoute === "robot") void bumiRobotSpeakStop();
  }, [audioRoute]);

  const stopAll = useCallback(() => {
    abortRef.current?.abort();
    window.speechSynthesis?.cancel();
    if (audioFxRef.current) {
      audioFxRef.current.pause();
      audioFxRef.current = null;
    }
    if (narrateAudioRef.current) {
      narrateAudioRef.current.pause();
      narrateAudioRef.current = null;
    }
    stopSpeakDebounced();
    haltWalk("已停下");
    void appLog("course", "stopAll");
  }, [haltWalk, stopSpeakDebounced]);

  const resetRobotSession = useCallback(async (reason: string) => {
    walkGen.current += 1;
    walkHeld.current = false;
    clearWalkTimer();
    jogOk.current = null;
    linkDownRef.current = false;
    abortRef.current?.abort();
    window.speechSynthesis?.cancel();
    if (audioFxRef.current) {
      audioFxRef.current.pause();
      audioFxRef.current = null;
    }
    if (narrateAudioRef.current) {
      narrateAudioRef.current.pause();
      narrateAudioRef.current = null;
    }
    stopSpeakDebounced();
    try {
      const jog = await bumiJog({ stop: true });
      if (jog.unsupported) jogOk.current = false;
    } catch {
      /* ignore */
    }
    try {
      await bumiCmd("default", { ver: 0, hor: 0 });
    } catch {
      /* ignore */
    }
    void appLog("course", "resetRobotSession", { reason });
  }, [clearWalkTimer, stopSpeakDebounced]);

  const setPausedSafe = useCallback(
    (next: boolean) => {
      if (next) {
        // Keep narrate AbortController + HTMLAudio currentTime; only pause playback.
        try {
          window.speechSynthesis?.pause();
        } catch {
          /* ignore */
        }
        audioFxRef.current?.pause();
        narrateAudioRef.current?.pause();
        videoRef.current?.pause();
        if (audioRoute === "robot") void bumiRobotSpeakStop();
        haltWalk("已暂停");
        autoRef.current = false;
        setPaused(true);
        setStatus("已暂停（点播放从当前进度继续）");
        void appLog("course", "pause");
        return;
      }
      autoRef.current = true;
      setPaused(false);
      try {
        window.speechSynthesis?.resume();
      } catch {
        /* ignore */
      }
      void audioFxRef.current?.play().catch(() => {});
      void narrateAudioRef.current?.play().catch(() => {});
      void videoRef.current?.play().catch(() => {});
      setStatus(pageTitle(pages[idx] || ({} as CoursePage), idx));
      void appLog("course", "resume");
    },
    [haltWalk, idx, pages, audioRoute]
  );

  const togglePlayPause = useCallback(() => {
    setPausedSafe(!pausedRef.current);
  }, [setPausedSafe]);

  const seekVideo = useCallback((ratio: number, opts?: { resume?: boolean }) => {
    const el = videoRef.current;
    if (!el || !Number.isFinite(el.duration) || el.duration <= 0) return;
    const t = Math.max(0, Math.min(1, ratio)) * el.duration;
    el.currentTime = t;
    setVideoTime(t);
    if (opts?.resume === true) {
      void el.play().catch(() => {});
    } else if (opts?.resume === false) {
      el.pause();
    }
  }, []);

  const applyCourseFullscreen = useCallback(
    async (next: boolean) => {
      setMoreOpen(false);
      setCourseFullscreen(next);
      try {
        await window.tanqi?.setWindowFullscreen?.({ fullscreen: next });
      } catch {
        /* browser / no electron */
      }
    },
    [setCourseFullscreen]
  );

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

  const playClip = useCallback(
    async (url: string, signal: AbortSignal) => {
      // Pad / 双播：只走本机 HTMLAudio，不经 WSL。仅「小布米」走 robot_speak（WSL）。
      if (audioRoute === "pad" || audioRoute === "both") {
        setRobotSpeakHint(audioRoute === "pad" ? "仅 Pad 播放" : "双播·本机播放");
        try {
          if (!signal.aborted) {
            await playAudioUrl(url, signal, {
              volume: 1,
              holdRef: narrateAudioRef,
              pausedRef,
            });
          }
        } catch (e) {
          if (signal.aborted) return;
          const msg = e instanceof Error ? e.message : String(e);
          setRobotSpeakHint(`本机未播: ${msg}`);
        }
        return;
      }
      try {
        const b64 = await urlToBase64(url);
        if (signal.aborted) return;
        const r = await bumiRobotSpeakMp3(b64);
        if (signal.aborted || r.replaced) return;
        void appLog("course", "robot_speak result", r);
        if (r.ok) {
          const who = r.topic ? `${r.backend || "cyclone_dds"} · ${r.topic}` : r.backend;
          setRobotSpeakHint(who ? `小布米播报中 · ${who}` : "小布米播报中");
          const done = await waitForRobotSpeakIdle(signal);
          if (signal.aborted || done.replaced) return;
          if (!done.ok) setRobotSpeakHint(done.error ? `小布米未播: ${done.error}` : "小布米未播");
        } else {
          setRobotSpeakHint(r.error ? `小布米未播: ${r.error}` : "小布米未播");
          void appLog("course", "robot-only skip pad playback", r);
        }
      } catch (e) {
        const msg = e instanceof Error ? e.message : String(e);
        setRobotSpeakHint(`小布米未播: ${msg}`);
        void appLog("course", "robot_speak exception", { error: msg });
      }
    },
    [audioRoute]
  );

  const narrate = useCallback(
    async (p: CoursePage, pageIndex: number, signal: AbortSignal) => {
      const vp = voice?.pages?.find((x) => x.index === pageIndex);
      const segs = vp?.segments || [];
      if (segs.length) {
        for (const seg of segs) {
          if (signal.aborted) return;
          while (pausedRef.current && !signal.aborted) await waitMs(200, signal);
          if (signal.aborted) return;
          if (seg.file) {
            void appLog("course", `narrate page=${pageIndex} file=${seg.file} route=${audioRoute}`);
            await playClip(mediaUrl(base, seg.file), signal);
          } else if (seg.text && audioRoute !== "robot") {
            await speakBrowser(seg.text, signal);
          }
        }
        return;
      }
      while (pausedRef.current && !signal.aborted) await waitMs(200, signal);
      if (p.text && audioRoute !== "robot") await speakBrowser(p.text, signal);
    },
    [audioRoute, base, playClip, voice]
  );

  /** Soften linkDown latch: auto-clear when DDS readers come back. */
  useEffect(() => {
    if (!started) return;
    let stop = false;
    const tick = async () => {
      if (stop || !linkDownRef.current) return;
      try {
        const d = await bumiDiag();
        if (stop) return;
        if (d.ok && typeof d.cmd_readers === "number" && d.cmd_readers > 0) {
          clearLinkDown("机器人链路已恢复");
          return;
        }
        const s = await bumiState();
        if (stop) return;
        if (s.connected && d.ok && d.cmd_readers !== 0) {
          clearLinkDown("机器人链路已恢复");
        }
      } catch {
        /* ignore */
      }
    };
    void tick();
    const id = window.setInterval(() => void tick(), 2000);
    return () => {
      stop = true;
      window.clearInterval(id);
    };
  }, [started, clearLinkDown]);

  useEffect(() => {
    if (!started || !page) return;
    const ac = new AbortController();
    abortRef.current = ac;
    const { signal } = ac;
    autoRef.current = true;
    setStatus(pageTitle(page, idx));
    cueRobot(page.bumi?.onEnter);
    if (page.bumi?.step) stepWalk(page.bumi.step);

    // optional BGM / SFX on page（本机传统音量，不经 WSL）
    if (page.audio && audioRoute !== "robot") {
      const fx = new Audio(mediaUrl(base, page.audio));
      fx.loop = true;
      setPadVolume(fx, 0.7);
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
      if (narrateAudioRef.current) {
        narrateAudioRef.current.pause();
        narrateAudioRef.current = null;
      }
    };
  }, [started, idx, page, pages.length, cueRobot, stepWalk, narrate, go, base, audioRoute]);

  useEffect(() => {
    return () => {
      setCourseFullscreen(false);
      void window.tanqi?.setWindowFullscreen?.({ fullscreen: false }).catch(() => {});
      void resetRobotSession("unmount");
    };
  }, [resetRobotSession, setCourseFullscreen]);

  useEffect(() => {
    const unsub = window.tanqi?.onWindowFullscreen?.((data) => {
      const fs = Boolean(data?.fullscreen);
      setCourseFullscreen(fs);
      if (!fs) setMoreOpen(false);
    });
    return () => {
      unsub?.();
    };
  }, [setCourseFullscreen]);

  const mediaSrc = useMemo(() => (page?.image ? mediaUrl(base, page.image) : ""), [base, page]);
  const isVideo = Boolean(page?.image?.toLowerCase().endsWith(".mp4"));
  const isQuiz = page?.type === "互动题页";

  useEffect(() => {
    setVideoTime(0);
    setVideoDur(0);
    setVideoPlaying(false);
    seekingRef.current = false;
  }, [mediaSrc, isVideo]);

  useEffect(() => {
    if (isQuiz && courseFullscreen) void applyCourseFullscreen(false);
  }, [isQuiz, courseFullscreen, applyCourseFullscreen]);

  useEffect(() => {
    if (!courseFullscreen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") void applyCourseFullscreen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [courseFullscreen, applyCourseFullscreen]);

  if (loading) {
    return (
      <div className="flex min-h-[100dvh] items-center justify-center bg-[#f7f8f3] text-[#1a4d45]">
        加载课程…
      </div>
    );
  }
  if (error || !course) {
    return (
      <div className="flex min-h-[100dvh] flex-col items-center justify-center gap-3 bg-[#f7f8f3] p-6 text-center text-[#1a4d45]">
        <p className="text-[#b54747]">{error || "课程不存在"}</p>
      </div>
    );
  }

  if (!started) {
    return (
      <div className="flex min-h-[100dvh] flex-col items-center justify-center bg-[#f7f8f3] p-6 text-center">
        <div className="max-w-xl rounded-[2rem] bg-white px-8 py-10 shadow-sm">
          <div className="text-6xl">🔭</div>
          <p className="mt-2 text-sm font-bold text-[#6d7a74]">{course.category}</p>
          <h1 className="mt-1 text-3xl font-black text-[#1a4d45] md:text-4xl">{course.title}</h1>
          <p className="mt-2 text-[#6d7a74]">
            {pages.length} 页 · Bumi 互动
            {voice?.engine?.includes("fallback") ? " · 系统朗读（可后补 MP3）" : " · 预生成语音"}
            {fromDisk ? " · C:\\course" : " · 内置包"}
          </p>
          <button
            type="button"
            onClick={() => {
              void (async () => {
                await resetRobotSession("start");
                const d = await bumiDiag();
                if (d.ok && d.capabilities && d.capabilities.jog === false) {
                  setStatus("BumiServer 过旧（无 /api/jog），请升级安装包");
                } else if (d.ok && typeof d.cmd_readers === "number" && d.cmd_readers === 0) {
                  setStatus("机器人链路未匹配，请检查网线后再上课");
                  linkDownRef.current = true;
                }
                setStarted(true);
              })();
            }}
            className="mt-8 rounded-full bg-[#1a4d45] px-10 py-4 text-2xl font-black text-white shadow-lg active:scale-95"
          >
            开始上课
          </button>
          <p className="mt-4 text-sm text-[#6d7a74]">
            {connected
              ? "小布米已连接。仅小布米走 WSL/机身播报；双播与仅 Pad 只走本机喇叭。音量请用 Pad 侧边键。"
              : "未连接也可预览；双播与仅 Pad 只走本机喇叭。音量请用 Pad 侧边键。"}
          </p>
          <RouteBar value={audioRoute} onChange={chooseRoute} />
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

  const bindWalkPointer = (dir: WalkStep) => ({
    onContextMenu: (e: MouseEvent) => e.preventDefault(),
    onPointerDown: (e: PointerEvent<HTMLButtonElement>) => {
      e.preventDefault();
      walkHeld.current = true;
      try {
        e.currentTarget.setPointerCapture(e.pointerId);
      } catch {
        /* ignore */
      }
      beginWalk(dir);
    },
    onPointerUp: () => {
      walkHeld.current = false;
      haltWalk();
    },
    onPointerCancel: () => {
      walkHeld.current = false;
      haltWalk();
    },
    onLostPointerCapture: () => {
      walkHeld.current = false;
      haltWalk();
    },
  });

  const doEmergency = () => {
    stopAll();
    void emergencyStop();
    void bumiCmd("default", { ver: 0, hor: 0 }).catch(() => {});
    setPausedSafe(true);
    setMoreOpen(false);
    setStatus("已急停");
  };

  const mediaPane = (
    <div
      className={`relative flex items-center justify-center overflow-hidden bg-white ${
        courseFullscreen
          ? "aspect-video w-full max-h-[calc(100dvh-5.5rem)] max-w-[min(100%,calc((100dvh-5.5rem)*16/9))] rounded-none border-0 shadow-none"
          : "min-h-[40vh] flex-1 rounded-3xl border-4 border-white shadow-2xl md:min-h-0"
      }`}
    >
      {isVideo && mediaSrc ? (
        <video
          key={mediaSrc}
          ref={videoRef}
          src={mediaSrc}
          className="max-h-full max-w-full"
          playsInline
          autoPlay
          onTimeUpdate={(e) => {
            if (!seekingRef.current) setVideoTime(e.currentTarget.currentTime);
          }}
          onLoadedMetadata={(e) => setVideoDur(e.currentTarget.duration || 0)}
          onPlay={() => setVideoPlaying(true)}
          onPause={() => setVideoPlaying(false)}
          onEnded={() => setVideoPlaying(false)}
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
  );

  const leftWing = moreOpen ? (
    <div className="flex max-w-[42vw] flex-wrap items-center justify-end gap-1.5 sm:max-w-none">
      {TEACHER_CUES.map((c) => (
        <button
          key={c.id}
          type="button"
          title={CUE_LABEL[c.id]}
          className="min-h-11 rounded-full bg-[#d7efe4] px-3 py-2 text-sm font-bold text-[#1a4d45]"
          onClick={() => cueRobot(c.id)}
        >
          {c.icon} {CUE_LABEL[c.id]}
        </button>
      ))}
    </div>
  ) : (
    <div className="hidden min-w-[1px] sm:block sm:min-w-[8rem]" />
  );

  const rightWing = moreOpen ? (
    <div className="flex max-w-[48vw] flex-wrap items-center gap-1.5 sm:max-w-none">
      {(
        [
          ["left", "左转"],
          ["right", "右转"],
        ] as const
      ).map(([dir, label]) => (
        <button
          key={dir}
          type="button"
          className="min-h-11 touch-none rounded-xl bg-[#d7efe4] px-2.5 py-2 text-sm font-black text-[#1a4d45] select-none"
          {...bindWalkPointer(dir)}
        >
          {label}
        </button>
      ))}
    </div>
  ) : (
    <div className="hidden min-w-[1px] sm:block sm:min-w-[8rem]" />
  );

  const centerTransport = (
    <div className="flex shrink-0 items-center justify-center gap-2 sm:gap-3">
      <button
        type="button"
        className="flex h-12 w-12 items-center justify-center rounded-full bg-[#f7f8f3] text-[#1a4d45] disabled:opacity-40"
        disabled={idx === 0}
        aria-label="上一页"
        onClick={() => {
          setMoreOpen(false);
          go(idx - 1);
        }}
      >
        <ChevronLeft />
      </button>
      <button
        type="button"
        className="flex h-14 w-14 items-center justify-center rounded-full bg-[#1a4d45] text-white shadow-lg"
        title={paused ? "从当前进度继续" : "暂停（保留进度）"}
        aria-label={paused ? "播放" : "暂停"}
        onClick={() => togglePlayPause()}
      >
        {paused || (isVideo && !videoPlaying) ? <Play fill="currentColor" /> : <Pause fill="currentColor" />}
      </button>
      <button
        type="button"
        className="flex h-12 w-12 items-center justify-center rounded-full bg-[#f7f8f3] text-[#1a4d45] disabled:opacity-40"
        disabled={idx >= pages.length - 1}
        aria-label="下一页"
        onClick={() => {
          setMoreOpen(false);
          go(idx + 1);
        }}
      >
        <ChevronRight />
      </button>
      <button
        type="button"
        className={`flex h-12 w-12 items-center justify-center rounded-full ${moreOpen ? "bg-[#1a4d45] text-white" : "bg-[#f7f8f3] text-[#1a4d45]"}`}
        aria-label="更多动作"
        aria-expanded={moreOpen}
        onClick={() => setMoreOpen((v) => !v)}
      >
        <MoreHorizontal />
      </button>
      <button
        type="button"
        className={`flex h-12 w-12 items-center justify-center rounded-full ${courseFullscreen ? "bg-[#1a4d45] text-white" : "bg-[#f7f8f3] text-[#1a4d45]"}`}
        aria-label={courseFullscreen ? "退出全屏" : "课件全屏"}
        title={courseFullscreen ? "退出全屏" : "课件全屏"}
        onClick={() => {
          void applyCourseFullscreen(!courseFullscreen);
        }}
      >
        {courseFullscreen ? <Minimize2 size={20} /> : <Maximize2 size={20} />}
      </button>
      {courseFullscreen && (
        <button
          type="button"
          className="flex h-12 min-w-12 items-center justify-center rounded-full bg-rose-500 px-3 text-sm font-black text-white shadow-lg"
          aria-label="急停"
          title="急停"
          onClick={doEmergency}
        >
          急停
        </button>
      )}
    </div>
  );

  return (
    <div
      className={`relative overflow-hidden text-[#1a4d45] ${
        courseFullscreen
          ? "flex min-h-[100dvh] flex-col bg-[#f7f8f3]"
          : "min-h-[100dvh] bg-[#f7f8f3]"
      }`}
    >
      {!courseFullscreen && (
        <div className="absolute top-3 right-4 left-16 z-20 flex items-center gap-3">
          <h2 className="truncate text-2xl font-black">{course.title}</h2>
          <span className="shrink-0 rounded-full bg-white px-3 py-1 text-sm font-black text-[#6d7a74]">
            {idx + 1}/{pages.length}
          </span>
        </div>
      )}

      <div
        className={
          courseFullscreen
            ? `flex flex-1 items-center justify-center px-2 pt-2 ${moreOpen ? "pb-40" : "pb-24"}`
            : `flex min-h-[100dvh] flex-col gap-3 px-4 pt-16 md:flex-row md:px-6 ${moreOpen ? "pb-48" : "pb-36"}`
        }
      >
        {mediaPane}

        {!courseFullscreen && (
          <div className="flex min-h-0 w-full flex-col gap-3 md:w-[38%]">
            <div className="flex-1 overflow-auto rounded-3xl bg-white p-5 shadow-sm">
              <h2 className="mb-3 text-2xl font-black text-[#1a4d45]">{pageTitle(page, idx)}</h2>
              <p className="text-lg leading-relaxed text-[#1a4d45]">
                {page.question || page.text || "看大屏幕，跟着小布米一起做。"}
              </p>
              {robotSpeakHint ? (
                <p className="mt-3 text-sm font-semibold text-[#1a4d45]">{robotSpeakHint}</p>
              ) : null}
              <p className="mt-3 text-sm font-bold text-[#6d7a74]">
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
                        void playClip(mediaUrl(base, clip.file), ac.signal);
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
                className="rounded-full bg-[#1a4d45] py-3 font-black text-white"
              >
                下一环节
              </button>
            )}
          </div>
        )}
      </div>

      {/* Floating / fixed bottom: center fixed, wings open left/right */}
      <div
        className={`fixed right-0 bottom-0 left-0 z-50 px-2 pt-1 pb-[max(0.5rem,env(safe-area-inset-bottom))] text-[#1a4d45] ${
          courseFullscreen ? "bg-transparent" : "bg-[#f7f8f3]/95 backdrop-blur-md"
        }`}
      >
        {isVideo ? (
          <div
            className={`mb-1.5 flex items-center gap-1.5 ${
              courseFullscreen ? "mx-auto w-full max-w-xs px-2" : "max-w-full"
            }`}
          >
            <span className="w-10 shrink-0 font-mono text-[10px] text-[#6d7a74]">
              {formatClock(videoTime)}
            </span>
            <input
              type="range"
              min={0}
              max={1000}
              disabled={videoDur <= 0}
              value={videoDur > 0 ? Math.round((videoTime / videoDur) * 1000) : 0}
              className="h-1.5 flex-1 cursor-pointer accent-[#1a4d45] disabled:cursor-not-allowed disabled:opacity-40"
              aria-label="视频进度"
              onPointerDown={(e) => {
                e.stopPropagation();
                seekingRef.current = true;
                videoWasPlayingRef.current = Boolean(videoRef.current && !videoRef.current.paused);
              }}
              onPointerUp={(e) => {
                e.stopPropagation();
                seekVideo(Number(e.currentTarget.value) / 1000, {
                  resume: videoWasPlayingRef.current,
                });
                seekingRef.current = false;
              }}
              onPointerCancel={() => {
                seekingRef.current = false;
              }}
              onChange={(e) => {
                const ratio = Number(e.target.value) / 1000;
                if (videoDur > 0) setVideoTime(ratio * videoDur);
                if (!seekingRef.current) {
                  seekVideo(ratio, { resume: videoWasPlayingRef.current });
                }
              }}
            />
            <span className="w-10 shrink-0 text-right font-mono text-[10px] text-[#6d7a74]">
              {formatClock(videoDur)}
            </span>
          </div>
        ) : !courseFullscreen ? (
          <div className="mb-1.5 flex items-center gap-2">
            <span className="w-10 shrink-0 font-mono text-[10px] text-[#6d7a74]">{idx + 1}</span>
            <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-[#1a4d45]/15">
              <div
                className="h-full rounded-full bg-[#1a4d45]"
                style={{ width: `${((idx + 1) / Math.max(1, pages.length)) * 100}%` }}
              />
            </div>
            <span className="w-10 shrink-0 text-right font-mono text-[10px] text-[#6d7a74]">
              {pages.length}
            </span>
          </div>
        ) : null}

        <div
          className={`flex flex-wrap items-center justify-center gap-2 sm:flex-nowrap sm:gap-3 ${
            courseFullscreen ? "mx-auto w-fit max-w-[100%] px-1 py-1" : ""
          }`}
        >
          {leftWing}
          {centerTransport}
          {rightWing}
        </div>

        {moreOpen && (
          <div className="mt-1.5 flex flex-col items-center gap-1">
            <RouteBar value={audioRoute} onChange={chooseRoute} />
            {!courseFullscreen && (
              <p className="truncate text-center text-xs text-[#6d7a74]">
                {status}
                {paused ? " · 已暂停" : ""}
                {lastCueLabel ? ` · ${lastCueLabel}` : ""}
              </p>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
