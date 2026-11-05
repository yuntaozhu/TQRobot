"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type PointerEvent } from "react";
import {
  ChevronLeft,
  ChevronRight,
  Maximize2,
  Minimize2,
  MoreHorizontal,
  Pause,
  Play,
  RotateCcw,
  RotateCw,
  Square,
} from "lucide-react";
import {
  CUE_LABEL,
  TEACH_SLOT_LABEL,
  WAYPOINT_LABEL,
  type AwaitClickStep,
  type BumiCue,
  type CoursePage,
  type CourseRobot,
  type CourseVoice,
  type WalkStep,
  type WaypointId,
} from "@/data/courseTypes";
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
import { useBumiWalk } from "@/hooks/use-bumi-walk";
import { runBumiSequence, waypointConfirmLabel } from "@/services/course-director";

const CUE_GAP_MS = 2500;
const SPEAK_STOP_GAP_MS = 400;
const VIDEO_SKIP_SEC = 10;
/** Fullscreen chrome auto-hides after idle (Pad + browser). */
const FS_CHROME_IDLE_MS = 7000;
const EDGE_PAGE_RATIO = 0.15;
const SWIPE_MIN_PX = 40;
const SWIPE_SEC_PER_80PX = 10;
const SPACE_BG = "/images/background.jpg";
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

function finiteDuration(el: HTMLVideoElement | null, fallback = 0): number {
  if (!el) return fallback > 0 && Number.isFinite(fallback) ? fallback : 0;
  const d = el.duration;
  if (Number.isFinite(d) && d > 0) return d;
  if (Number.isFinite(fallback) && fallback > 0) return fallback;
  return 0;
}

/** Wait until currentTime lands (or timeout) so Electron/Chromium Range seek can finish. */
function waitVideoSeeked(el: HTMLVideoElement, timeoutMs = 900): Promise<void> {
  return new Promise((resolve) => {
    let settled = false;
    const done = () => {
      if (settled) return;
      settled = true;
      el.removeEventListener("seeked", done);
      window.clearTimeout(timer);
      resolve();
    };
    const timer = window.setTimeout(done, timeoutMs);
    el.addEventListener("seeked", done);
    queueMicrotask(() => {
      if (!el.seeking) done();
    });
  });
}

function usableDuration(el: HTMLVideoElement | null, fallback = 0): number {
  if (!el) return Number.isFinite(fallback) && fallback > 0 ? fallback : 0;
  const d = el.duration;
  if (Number.isFinite(d) && d > 0) return d;
  if (Number.isFinite(fallback) && fallback > 0) return fallback;
  return 0;
}

/** Wait until currentTime settle (or timeout) so play() after seek is reliable on Electron. */
function waitForSeeked(el: HTMLVideoElement, timeoutMs = 900): Promise<void> {
  return new Promise((resolve) => {
    let settled = false;
    const done = () => {
      if (settled) return;
      settled = true;
      el.removeEventListener("seeked", done);
      window.clearTimeout(timer);
      resolve();
    };
    el.addEventListener("seeked", done);
    const timer = window.setTimeout(done, timeoutMs);
  });
}

/** Touch-friendly seek track — avoids flaky native range on Pad/Electron. */
function VideoSeekTrack({
  time,
  duration,
  disabled,
  dark,
  onSeekStart,
  onSeek,
  onSeekEnd,
}: {
  time: number;
  duration: number;
  disabled?: boolean;
  dark?: boolean;
  onSeekStart: () => void;
  onSeek: (ratio: number) => void;
  onSeekEnd: (ratio: number) => void;
}) {
  const trackRef = useRef<HTMLDivElement | null>(null);
  const dragging = useRef(false);

  const ratioFromClientX = (clientX: number) => {
    const el = trackRef.current;
    if (!el || duration <= 0) return 0;
    const rect = el.getBoundingClientRect();
    if (rect.width <= 0) return 0;
    return Math.max(0, Math.min(1, (clientX - rect.left) / rect.width));
  };

  const ratio = duration > 0 ? Math.max(0, Math.min(1, time / duration)) : 0;

  return (
    <div
      ref={trackRef}
      role="slider"
      aria-label="视频进度"
      aria-valuemin={0}
      aria-valuemax={Math.max(0, Math.floor(duration))}
      aria-valuenow={Math.floor(time)}
      aria-disabled={disabled || undefined}
      className={`relative flex h-11 min-h-11 flex-1 touch-none items-center ${
        disabled ? "cursor-not-allowed opacity-40" : "cursor-pointer"
      }`}
      onPointerDown={(e) => {
        if (disabled) return;
        e.preventDefault();
        e.stopPropagation();
        dragging.current = true;
        try {
          e.currentTarget.setPointerCapture(e.pointerId);
        } catch {
          /* ignore */
        }
        onSeekStart();
        onSeek(ratioFromClientX(e.clientX));
      }}
      onPointerMove={(e) => {
        if (!dragging.current || disabled) return;
        e.preventDefault();
        onSeek(ratioFromClientX(e.clientX));
      }}
      onPointerUp={(e) => {
        if (!dragging.current) return;
        dragging.current = false;
        try {
          e.currentTarget.releasePointerCapture(e.pointerId);
        } catch {
          /* ignore */
        }
        onSeekEnd(ratioFromClientX(e.clientX));
      }}
      onPointerCancel={(e) => {
        if (!dragging.current) return;
        dragging.current = false;
        onSeekEnd(ratioFromClientX(e.clientX));
      }}
    >
      <div className={`h-1.5 w-full overflow-hidden rounded-full ${dark ? "bg-white/25" : "bg-[#1a4d45]/20"}`}>
        <div
          className={`h-full rounded-full ${dark ? "bg-white" : "bg-[#1a4d45]"}`}
          style={{ width: `${ratio * 100}%` }}
        />
      </div>
      <div
        className={`pointer-events-none absolute top-1/2 h-7 w-7 -translate-y-1/2 rounded-full shadow ${
          dark ? "bg-white" : "bg-[#1a4d45]"
        }`}
        style={{ left: `calc(${ratio * 100}% - 14px)` }}
      />
    </div>
  );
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
  const [fsChromeVisible, setFsChromeVisible] = useState(true);
  /** Fullscreen: walk pad collapsed by default to keep chrome short. */
  const [fsWalkOpen, setFsWalkOpen] = useState(false);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const [videoTime, setVideoTime] = useState(0);
  const [videoDur, setVideoDur] = useState(0);
  const [videoPlaying, setVideoPlaying] = useState(false);
  const seekingRef = useRef(false);
  const videoWasPlayingRef = useRef(false);
  const fsChromeTimer = useRef<number | null>(null);
  const swipeOrigin = useRef<{ x: number; y: number; id: number } | null>(null);
  const [idx, setIdx] = useState(0);
  const [paused, setPaused] = useState(false);
  const [remain, setRemain] = useState(0);
  const [pageLocked, setPageLocked] = useState(false);
  const [lockSkippable, setLockSkippable] = useState(false);
  const [pendingWaypoint, setPendingWaypoint] = useState<WaypointId | null>(null);
  const [pendingClick, setPendingClick] = useState<AwaitClickStep | null>(null);
  const [status, setStatus] = useState("加载课程…");
  const [picked, setPicked] = useState<number | null>(null);
  const [lastCueLabel, setLastCueLabel] = useState("");
  const [robotSpeakHint, setRobotSpeakHint] = useState("");
  const [audioRoute, setAudioRoute] = useState<AudioRoute>("both");
  const [preclassBusy, setPreclassBusy] = useState(false);
  const abortRef = useRef<AbortController | null>(null);
  const pausedRef = useRef(false);
  const autoRef = useRef(true);
  const lastCueAt = useRef(0);
  const audioFxRef = useRef<HTMLAudioElement | null>(null);
  const narrateAudioRef = useRef<HTMLAudioElement | null>(null);
  const lastSpeakStopAt = useRef(0);
  const linkDownRef = useRef(false);
  const pageLockedRef = useRef(false);
  /** Keep countdown out of go()/effect deps — setRemain must not restart narrate. */
  const remainRef = useRef(0);
  const skipLockRef = useRef(false);
  const waypointResolveRef = useRef<(() => void) | null>(null);
  const clickResolveRef = useRef<(() => void) | null>(null);
  const playedOverlayRef = useRef<Set<string>>(new Set());
  const goRef = useRef<(next: number) => void>(() => {});
  const narrateRef = useRef<
    (p: CoursePage, pageIndex: number, signal: AbortSignal) => Promise<void>
  >(async () => {});
  const cueRobotRef = useRef<
    (action?: BumiCue | null, teachIndex?: number, opts?: { force?: boolean }) => void
  >(() => {});
  const cueAsyncRef = useRef<
    (action: BumiCue, teachIndex: number | undefined, signal: AbortSignal) => Promise<void>
  >(async () => {});
  const stepWalkRef = useRef<(step: WalkStep) => void>(() => {});
  const playClipRef = useRef<(url: string, signal: AbortSignal) => Promise<void>>(async () => {});
  const requestWaypointRef = useRef<(id: WaypointId, signal: AbortSignal) => Promise<void>>(
    async () => {}
  );
  const requestClickRef = useRef<(click: AwaitClickStep, signal: AbortSignal) => Promise<void>>(
    async () => {}
  );
  const setLockStateRef = useRef<
    (locked: boolean, remainSec: number, meta?: { skippable: boolean }) => void
  >(() => {});
  const classroomGateOpen = Boolean(pendingWaypoint || pendingClick);

  const {
    haltWalk,
    stepWalk,
    bindWalkPointer,
    markJogUnsupported,
    resetJogProbe,
  } = useBumiWalk({
    speed: 0.45,
    onLabel: (label) => setLastCueLabel(label),
    isLinkDown: () => linkDownRef.current,
    onLinkDown: (msg) => {
      linkDownRef.current = true;
      setLastCueLabel(msg);
      setStatus(msg);
    },
    onLinkUp: () => {
      linkDownRef.current = false;
    },
  });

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
    (action?: BumiCue | null, teachIndex?: number, opts?: { force?: boolean }) => {
      if (!action) return;
      if (linkDownRef.current && action !== "default") {
        setLastCueLabel("链路断开，无法动作");
        return;
      }
      const now = Date.now();
      if (!opts?.force && now - lastCueAt.current < CUE_GAP_MS && action !== "default") {
        const left = Math.ceil((CUE_GAP_MS - (now - lastCueAt.current)) / 1000);
        setLastCueLabel(`冷却中 ${left}s`);
        return;
      }
      lastCueAt.current = now;
      const slot = action === "playteach" ? teachIndex ?? 0 : undefined;
      const teachName =
        action === "playteach" && slot !== undefined
          ? TEACH_SLOT_LABEL[slot] || `槽${slot}`
          : "";
      setLastCueLabel(
        action === "playteach"
          ? `示教 #${slot} ${teachName}`.trim()
          : CUE_LABEL[action] || String(action)
      );
      const extra =
        action === "default"
          ? { ver: 0, hor: 0 }
          : action === "playteach"
            ? { ver: 0.3, hor: 0, index: slot ?? 0 }
            : { ver: 0.3, hor: 0 };
      void send(action as BumiActionId, extra)
        .then(() => {
          clearLinkDown();
          // TEAR often stays in workmode 33; nudge back to prepare after the preset plays.
          if (action === "tear" || action === "playteach") {
            window.setTimeout(() => {
              void send("switch", { ver: 0, hor: 0 }).catch(() => {});
            }, action === "playteach" ? 4500 : 3200);
          }
        })
        .catch((e) => {
          const msg = e instanceof Error ? e.message : "动作失败";
          setLastCueLabel(msg);
          if ((e as { dds_unmatched?: boolean })?.dds_unmatched) {
            markLinkDown(msg);
          }
          void appLog("course", "cue fail", { action, teachIndex: slot, error: msg });
        });
    },
    [send, clearLinkDown, markLinkDown]
  );

  const cueAsync = useCallback(
    async (action: BumiCue, teachIndex?: number, signal?: AbortSignal) => {
      cueRobot(action, teachIndex, { force: true });
      const hold =
        action === "playteach"
          ? 3200
          : action === "dance" || action === "dance1" || action === "dance2"
            ? 7000
            : 2200;
      await waitMs(hold, signal || new AbortController().signal);
    },
    [cueRobot]
  );

  const requestWaypoint = useCallback((id: WaypointId, signal: AbortSignal) => {
    return new Promise<void>((resolve) => {
      setPendingWaypoint(id);
      const finish = () => {
        if (waypointResolveRef.current === finish) waypointResolveRef.current = null;
        setPendingWaypoint((cur) => (cur === id ? null : cur));
        resolve();
      };
      waypointResolveRef.current = finish;
      if (signal.aborted) {
        finish();
        return;
      }
      signal.addEventListener("abort", finish, { once: true });
    });
  }, []);

  const confirmWaypoint = useCallback(() => {
    const fn = waypointResolveRef.current;
    if (fn) fn();
  }, []);

  const requestClick = useCallback((click: AwaitClickStep, signal: AbortSignal) => {
    return new Promise<void>((resolve) => {
      setPendingClick(click);
      const finish = () => {
        if (clickResolveRef.current === finish) clickResolveRef.current = null;
        setPendingClick((cur) => (cur?.id === click.id ? null : cur));
        resolve();
      };
      clickResolveRef.current = finish;
      if (signal.aborted) {
        finish();
        return;
      }
      signal.addEventListener("abort", finish, { once: true });
    });
  }, []);

  const confirmClick = useCallback(() => {
    const fn = clickResolveRef.current;
    if (fn) fn();
  }, []);

  const setLockState = useCallback(
    (locked: boolean, remainSec: number, meta?: { skippable: boolean }) => {
      pageLockedRef.current = locked;
      setPageLocked(locked);
      if (!locked) {
        skipLockRef.current = false;
        setLockSkippable(false);
      } else if (meta && typeof meta.skippable === "boolean") {
        setLockSkippable(meta.skippable);
      }
      remainRef.current = locked ? remainSec : 0;
      setRemain(locked ? remainSec : 0);
    },
    []
  );

  const requestSkipLock = useCallback(() => {
    if (!pageLockedRef.current || !lockSkippable) return;
    if (
      typeof window !== "undefined" &&
      !window.confirm("提前结束锁定等待？\n孩子都做完了再点确认。")
    ) {
      return;
    }
    skipLockRef.current = true;
    setStatus("正在提前结束锁定…");
  }, [lockSkippable]);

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
    haltWalk("已停下");
    resetJogProbe();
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
      if (jog.unsupported) markJogUnsupported();
    } catch {
      /* ignore */
    }
    try {
      await bumiCmd("default", { ver: 0, hor: 0 });
    } catch {
      /* ignore */
    }
    void appLog("course", "resetRobotSession", { reason });
  }, [haltWalk, resetJogProbe, markJogUnsupported, stopSpeakDebounced]);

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

  /** Stop the clip that is playing now so the next action can start immediately. */
  const cutVoice = useCallback(() => {
    abortRef.current?.abort();
    window.speechSynthesis?.cancel();
    if (audioFxRef.current) audioFxRef.current.pause();
    if (narrateAudioRef.current) {
      narrateAudioRef.current.pause();
      narrateAudioRef.current.src = "";
      narrateAudioRef.current = null;
    }
    void bumiSpeakStop();
    void bumiRobotSpeakStop();
  }, []);

  const seekVideo = useCallback(
    (ratio: number, opts?: { resume?: boolean }) => {
      const el = videoRef.current;
      const dur = finiteDuration(el, videoDur);
      if (!el || dur <= 0) return;
      const t = Math.max(0, Math.min(1, ratio)) * dur;
      try {
        el.currentTime = t;
      } catch {
        setStatus("无法跳转视频进度");
        return;
      }
      setVideoTime(t);
      void waitVideoSeeked(el).then(() => {
        if (opts?.resume === true) {
          void el.play().catch(() => {});
        } else if (opts?.resume === false) {
          el.pause();
        }
      });
    },
    [videoDur]
  );

  const skipVideo = useCallback(
    (deltaSec: number) => {
      const el = videoRef.current;
      const dur = finiteDuration(el, videoDur);
      if (!el || dur <= 0) return;
      const wasPlaying = !el.paused;
      const next = Math.max(0, Math.min(dur, el.currentTime + deltaSec));
      try {
        if (wasPlaying) el.pause();
        el.currentTime = next;
      } catch {
        setStatus("无法跳转视频进度");
        if (wasPlaying) void el.play().catch(() => {});
        return;
      }
      setVideoTime(next);
      void waitVideoSeeked(el).then(() => {
        if (wasPlaying) void el.play().catch(() => {});
      });
    },
    [videoDur]
  );

  const bumpFsChrome = useCallback(() => {
    setFsChromeVisible(true);
    if (fsChromeTimer.current) window.clearTimeout(fsChromeTimer.current);
    fsChromeTimer.current = window.setTimeout(() => {
      if (!fsWalkOpen) setFsChromeVisible(false);
    }, FS_CHROME_IDLE_MS);
  }, [fsWalkOpen]);

  const hideFsChrome = useCallback(() => {
    if (fsChromeTimer.current) window.clearTimeout(fsChromeTimer.current);
    setFsWalkOpen(false);
    setFsChromeVisible(false);
  }, []);

  const applyCourseFullscreen = useCallback(
    async (next: boolean) => {
      setMoreOpen(false);
      setFsWalkOpen(false);
      setCourseFullscreen(next);
      if (fsChromeTimer.current) window.clearTimeout(fsChromeTimer.current);
      // Enter fullscreen → hide chrome (tap center to show). Leave → restore.
      setFsChromeVisible(!next);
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
      if (pageLockedRef.current && next > idx) {
        setStatus(`页已锁定，请等待倒计时结束（剩余约 ${remainRef.current}s）`);
        return;
      }
      const clamped = Math.max(0, Math.min(pages.length - 1, next));
      stopAll();
      setPicked(null);
      remainRef.current = 0;
      setRemain(0);
      pageLockedRef.current = false;
      setPageLocked(false);
      setPendingWaypoint(null);
      waypointResolveRef.current = null;
      setPendingClick(null);
      clickResolveRef.current = null;
      playedOverlayRef.current.clear();
      setIdx(clamped);
    },
    [pages.length, stopAll, idx]
  );

  const completeAndNext = useCallback(() => {
    if (pageLockedRef.current) {
      setStatus(`页已锁定，请等待倒计时结束（剩余约 ${remainRef.current}s）`);
      return;
    }
    const p = pages[idx];
    const doneIdx = p?.bumi?.teachIndexOnComplete ?? p?.bumi?.teachIndex;
    cueRobot(p?.bumi?.onComplete, doneIdx);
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

  // Latest helpers via refs — page director must not restart when these identities change.
  goRef.current = go;
  narrateRef.current = narrate;
  cueRobotRef.current = cueRobot;
  cueAsyncRef.current = cueAsync;
  stepWalkRef.current = stepWalk;
  playClipRef.current = playClip;
  requestWaypointRef.current = requestWaypoint;
  requestClickRef.current = requestClick;
  setLockStateRef.current = setLockState;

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
    pageLockedRef.current = false;
    remainRef.current = 0;
    setRemain(0);
    setPageLocked(false);
    setPendingWaypoint(null);
    setPendingClick(null);
    clickResolveRef.current = null;
    playedOverlayRef.current.clear();
    setStatus(pageTitle(page, idx));

    const seq = page.bumi?.sequence;
    const prevHold = idx > 0 ? pages[idx - 1]?.bumi?.holdPointScreen : false;
    const holdSkip =
      Boolean(page.bumi?.holdPointScreen && prevHold && !seq?.length);

    // Sequence owns cues; otherwise fire onEnter (skip if continuous holdPointScreen).
    if (!seq?.length && page.bumi?.onEnter && !holdSkip) {
      cueRobotRef.current(page.bumi.onEnter, page.bumi.teachIndex);
    }
    if (page.bumi?.step) stepWalkRef.current(page.bumi.step);

    // optional BGM / SFX on page（本机传统音量，不经 WSL）
    if (page.audio && audioRoute !== "robot") {
      const fx = new Audio(mediaUrl(base, page.audio));
      fx.loop = true;
      setPadVolume(fx, 0.7);
      audioFxRef.current = fx;
      void fx.play().catch(() => {});
    }

    skipLockRef.current = false;
    setLockSkippable(false);

    const directorDeps = {
      cueAsync: (action: BumiCue, teachIndex?: number) =>
        cueAsyncRef.current(action, teachIndex, signal),
      playOverlay: async (rel: string, sig: AbortSignal) => {
        // One-shot guard: same overlay path plays at most once per page visit
        if (playedOverlayRef.current.has(rel)) {
          void appLog("course", "overlay skip replay", { rel, idx });
          return;
        }
        playedOverlayRef.current.add(rel);
        await playClipRef.current(mediaUrl(base, rel), sig);
      },
      speakText: (text: string, sig: AbortSignal) => speakBrowser(text, sig),
      waitMs,
      onLockTick: (
        locked: boolean,
        remainSec: number,
        meta?: { skippable: boolean }
      ) => setLockStateRef.current(locked, remainSec, meta),
      shouldSkipLock: () => skipLockRef.current,
      requestWaypoint: (id: WaypointId, sig: AbortSignal) =>
        requestWaypointRef.current(id, sig),
      requestClick: (click: AwaitClickStep, sig: AbortSignal) =>
        requestClickRef.current(click, sig),
      stepWalk: (step: WalkStep) => stepWalkRef.current(step),
      setStatus,
      isPaused: () => pausedRef.current,
      defaultGapMs: 400,
    };

    (async () => {
      try {
        if (seq?.length && page.bumi?.sequenceBeforeAudio) {
          await runBumiSequence(seq, signal, directorDeps);
          if (signal.aborted) return;
        }

        await narrateRef.current(page, idx, signal);
        if (signal.aborted) return;

        if (seq?.length && !page.bumi?.sequenceBeforeAudio) {
          setStatus("小布米排练中…");
          await runBumiSequence(seq, signal, directorDeps);
          if (signal.aborted) return;
        }

        const waitSec = Math.floor((page.duration || 0) / 1000);
        // duration 0 on video: wait for teacher / video element ended handled separately
        if (waitSec > 0) {
          for (let s = waitSec; s > 0; s--) {
            if (signal.aborted) return;
            while (pausedRef.current && !signal.aborted) await waitMs(200, signal);
            if (!pageLockedRef.current) {
              remainRef.current = s;
              setRemain(s);
            }
            await waitMs(1000, signal);
          }
          if (!pageLockedRef.current) {
            remainRef.current = 0;
            setRemain(0);
          }
        }

        if (signal.aborted || !autoRef.current) return;
        // long activities / quiz / sequenced pages / video → teacher advances
        if (
          page.type === "互动题页" ||
          waitSec >= 60 ||
          (page.duration === 0 && (page.wait || page.image?.endsWith(".mp4"))) ||
          (Boolean(seq?.length) && page.wait) ||
          pageLockedRef.current
        ) {
          setStatus("老师点「下一步」或「做好了」继续");
          return;
        }
        if (idx < pages.length - 1) goRef.current(idx + 1);
        else setStatus("课程结束，挥挥手说再见");
      } catch {
        /* skip */
      }
    })();

    return () => {
      ac.abort();
      abortRef.current?.abort();
      window.speechSynthesis?.cancel();
      pageLockedRef.current = false;
      if (audioFxRef.current) {
        audioFxRef.current.pause();
        audioFxRef.current = null;
      }
      if (narrateAudioRef.current) {
        narrateAudioRef.current.pause();
        narrateAudioRef.current = null;
      }
    };
    // Intentionally omit go/narrate/playClip/… — use refs so setRemain countdown
    // cannot abort+replay the same page (课件重读循环).
  }, [started, idx, page, pages, pages.length, base, audioRoute]);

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
      if (e.key === "ArrowLeft") {
        e.preventDefault();
        if (isVideo) skipVideo(-VIDEO_SKIP_SEC);
        else go(idx - 1);
        bumpFsChrome();
      }
      if (e.key === "ArrowRight") {
        e.preventDefault();
        if (isVideo) skipVideo(VIDEO_SKIP_SEC);
        else go(idx + 1);
        bumpFsChrome();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [courseFullscreen, applyCourseFullscreen, isVideo, skipVideo, bumpFsChrome, go, idx]);

  useEffect(() => {
    if (fsWalkOpen && courseFullscreen) {
      setFsChromeVisible(true);
      if (fsChromeTimer.current) window.clearTimeout(fsChromeTimer.current);
    }
  }, [fsWalkOpen, courseFullscreen]);

  useEffect(() => {
    return () => {
      if (fsChromeTimer.current) window.clearTimeout(fsChromeTimer.current);
    };
  }, []);

  if (loading) {
    return (
      <div className="flex h-full min-h-0 overflow-hidden items-center justify-center bg-[#f7f8f3] text-[#1a4d45]">
        加载课程…
      </div>
    );
  }
  if (error || !course) {
    return (
      <div className="flex h-full min-h-0 overflow-hidden flex-col items-center justify-center gap-3 bg-[#f7f8f3] p-6 text-center text-[#1a4d45]">
        <p className="text-[#b54747]">{error || "课程不存在"}</p>
      </div>
    );
  }

  if (!started) {
    return (
      <div className="flex h-full min-h-0 overflow-hidden flex-col items-center justify-center bg-[#f7f8f3] p-6 text-center">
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
                  markJogUnsupported();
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
          {course.preclass && course.preclass.length > 0 ? (
            <button
              type="button"
              disabled={preclassBusy}
              onClick={() => {
                void (async () => {
                  if (preclassBusy) return;
                  setPreclassBusy(true);
                  setStatus("课前仪式进行中…");
                  const ac = new AbortController();
                  abortRef.current = ac;
                  try {
                    await resetRobotSession("preclass");
                    await runBumiSequence(course.preclass, ac.signal, {
                      cueAsync: (action, teachIndex) => cueAsync(action, teachIndex, ac.signal),
                      playOverlay: async (rel, sig) => {
                        await playClip(mediaUrl(base, rel), sig);
                      },
                      speakText: (text, sig) => speakBrowser(text, sig),
                      waitMs,
                      onLockTick: setLockState,
                      requestWaypoint,
                      requestClick,
                      stepWalk,
                      setStatus,
                      isPaused: () => pausedRef.current,
                      defaultGapMs: 500,
                    });
                    if (!ac.signal.aborted) setStatus("课前仪式完成，可开始上课");
                  } catch {
                    setStatus("课前仪式已中断");
                  } finally {
                    setPreclassBusy(false);
                    pageLockedRef.current = false;
                    setPageLocked(false);
                    setPendingWaypoint(null);
                    setPendingClick(null);
                  }
                })();
              }}
              className="mt-4 rounded-full border-2 border-[#1a4d45] bg-white px-8 py-3 text-lg font-black text-[#1a4d45] active:scale-95 disabled:opacity-50"
            >
              {preclassBusy ? "课前仪式中…" : "课前仪式"}
            </button>
          ) : null}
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

  const cueHintLabel = (cue?: BumiCue, teachIndex?: number) => {
    if (!cue) return "";
    if (cue === "playteach") {
      const n = teachIndex ?? 0;
      return `示教 #${n} ${TEACH_SLOT_LABEL[n] || ""}`.trim();
    }
    return CUE_LABEL[cue];
  };
  const cueHint = page.bumi?.sequence?.length
    ? `序列 ${page.bumi.sequence.length} 步${page.bumi.holdPointScreen ? " · 连续指屏" : ""}`
    : page.bumi?.onEnter
      ? `本页：${cueHintLabel(page.bumi.onEnter, page.bumi.teachIndex)}`
      : page.bumi?.onComplete
        ? `做好了：${cueHintLabel(page.bumi.onComplete, page.bumi.teachIndex)}`
        : page.type === "互动题页"
          ? "答对欢呼 · 答错挥手"
          : "";

  const doEmergency = () => {
    stopAll();
    void emergencyStop();
    void bumiCmd("default", { ver: 0, hor: 0 }).catch(() => {});
    setPausedSafe(true);
    setMoreOpen(false);
    setStatus("已急停");
  };

  const onGesturePointerDown = (e: PointerEvent<HTMLDivElement>) => {
    if (seekingRef.current) return;
    e.preventDefault();
    swipeOrigin.current = { x: e.clientX, y: e.clientY, id: e.pointerId };
    try {
      e.currentTarget.setPointerCapture(e.pointerId);
    } catch {
      /* ignore */
    }
  };

  const onGesturePointerUp = (e: PointerEvent<HTMLDivElement>) => {
    const origin = swipeOrigin.current;
    swipeOrigin.current = null;
    try {
      e.currentTarget.releasePointerCapture(e.pointerId);
    } catch {
      /* ignore */
    }
    if (!origin || origin.id !== e.pointerId) return;
    const dx = e.clientX - origin.x;
    const dy = e.clientY - origin.y;
    const w = typeof window !== "undefined" ? window.innerWidth || 1 : 1;
    const tap = Math.abs(dx) < SWIPE_MIN_PX && Math.abs(dy) < SWIPE_MIN_PX;
    const onLeftEdge = origin.x < w * EDGE_PAGE_RATIO;
    const onRightEdge = origin.x > w * (1 - EDGE_PAGE_RATIO);

    // Non-video: edge tap / swipe → page turn; center tap → show/toggle chrome.
    if (!isVideo) {
      if (tap) {
        if (courseFullscreen) {
          if (onLeftEdge && idx > 0) {
            go(idx - 1);
            return;
          }
          if (onRightEdge && idx < pages.length - 1) {
            go(idx + 1);
            return;
          }
          // Center: pop chrome; tap again while visible → hide (immersive).
          if (fsChromeVisible) hideFsChrome();
          else bumpFsChrome();
        }
        return;
      }
      if (Math.abs(dx) >= SWIPE_MIN_PX && Math.abs(dx) >= Math.abs(dy) * 1.15) {
        if (dx < 0) go(idx + 1);
        else go(idx - 1);
      }
      return;
    }

    // Video: center tap toggles chrome; horizontal swipe seeks.
    if (tap) {
      if (courseFullscreen) {
        if (fsChromeVisible) hideFsChrome();
        else bumpFsChrome();
      }
      return;
    }
    if (Math.abs(dx) < SWIPE_MIN_PX) return;
    if (Math.abs(dx) < Math.abs(dy) * 1.15) return;
    const steps = Math.max(1, Math.round(Math.abs(dx) / 80));
    const delta = (dx > 0 ? 1 : -1) * steps * SWIPE_SEC_PER_80PX;
    skipVideo(delta);
    if (courseFullscreen) bumpFsChrome();
  };

  const mediaPane = (
    <div
      className={`relative flex min-h-0 items-center justify-center overflow-hidden ${
        courseFullscreen
          ? "h-full w-full flex-1 rounded-none bg-[#e8f4ff]"
          : "min-h-0 flex-1 rounded-3xl bg-white shadow-sm"
      } ${classroomGateOpen || (pageLocked && lockSkippable) ? "z-[80]" : ""}`}
    >
      {courseFullscreen && (
        <img
          src={SPACE_BG}
          alt=""
          className="pointer-events-none absolute inset-0 h-full w-full object-cover"
          draggable={false}
        />
      )}
      {isVideo && mediaSrc ? (
        <video
          key={mediaSrc}
          ref={videoRef}
          src={mediaSrc}
          className={`pointer-events-none relative z-[1] h-full w-full ${
            courseFullscreen ? "object-cover" : "object-contain"
          }`}
          playsInline
          autoPlay
          onTimeUpdate={(e) => {
            if (!seekingRef.current) setVideoTime(e.currentTarget.currentTime);
          }}
          onLoadedMetadata={(e) => {
            const d = e.currentTarget.duration;
            setVideoDur(Number.isFinite(d) && d > 0 ? d : 0);
          }}
          onDurationChange={(e) => {
            const d = e.currentTarget.duration;
            setVideoDur(Number.isFinite(d) && d > 0 ? d : 0);
          }}
          onSeeked={(e) => {
            if (!seekingRef.current) setVideoTime(e.currentTarget.currentTime);
          }}
          onPlay={() => setVideoPlaying(true)}
          onPause={() => setVideoPlaying(false)}
          onEnded={() => setVideoPlaying(false)}
        />
      ) : mediaSrc ? (
        <img
          src={mediaSrc}
          alt=""
          className={`pointer-events-none relative z-[1] h-full w-full ${
            courseFullscreen ? "object-cover" : "object-contain"
          }`}
          draggable={false}
        />
      ) : (
        <div className="relative z-[1] text-8xl">🔭</div>
      )}
      {/* Captures Pad/Electron touch so seek works above <video>. Disabled while classroom gate CTA is up. */}
      {!classroomGateOpen && (
        <div
          className="absolute inset-0 z-[3] touch-none"
          aria-hidden
          onPointerDown={onGesturePointerDown}
          onPointerUp={onGesturePointerUp}
          onPointerCancel={() => {
            swipeOrigin.current = null;
          }}
        />
      )}
      {remain > 0 && (
        <div
          className={`pointer-events-none absolute top-3 right-3 z-[4] rounded-xl px-3 py-1 text-sm font-black text-white shadow ${
            pageLocked ? "bg-rose-600/95" : "bg-orange-500/90"
          }`}
        >
          {pageLocked ? "锁定 " : ""}
          {remain >= 60
            ? `${Math.floor(remain / 60)}:${String(remain % 60).padStart(2, "0")}`
            : `${remain}s`}
        </div>
      )}
      {pageLocked && lockSkippable && (
        <div className="absolute top-3 left-3 z-[9] flex max-w-[min(90%,20rem)] flex-col gap-1">
          <button
            type="button"
            className="rounded-full bg-amber-400 px-4 py-2 text-sm font-black text-[#1a4d45] shadow-lg active:scale-95"
            onClick={requestSkipLock}
          >
            提前结束锁定
          </button>
          <p className="rounded-lg bg-black/45 px-2 py-1 text-[11px] font-bold text-white">
            孩子都做完了再点 · 不必等满倒计时
          </p>
        </div>
      )}
      {pendingWaypoint && (
        <div className="absolute inset-0 z-[8] flex items-center justify-center bg-black/40 px-6">
          <div className="flex w-full max-w-md flex-col items-center gap-3 rounded-2xl bg-[#1a4d45] px-6 py-5 text-white shadow-xl">
            <p className="text-center text-sm font-bold">
              请遥控小布米到「{WAYPOINT_LABEL[pendingWaypoint]}」
            </p>
            <button
              type="button"
              className="rounded-full bg-white px-8 py-3 text-base font-black text-[#1a4d45] active:scale-95"
              onClick={confirmWaypoint}
            >
              {waypointConfirmLabel(pendingWaypoint)}
            </button>
          </div>
        </div>
      )}
      {pendingClick && !pendingWaypoint && (
        <div
          className={`absolute inset-0 z-[8] flex items-center justify-center px-6 ${
            pendingClick.kind === "dialog" ? "bg-black/45" : "bg-black/40"
          }`}
        >
          <div
            className={`flex w-full max-w-md flex-col items-center gap-3 rounded-2xl px-6 py-5 shadow-xl ${
              pendingClick.kind === "dialog"
                ? "bg-white text-[#1a4d45]"
                : "bg-[#1a4d45] text-white"
            }`}
          >
            <p className="text-center text-base font-black">{pendingClick.label}</p>
            <button
              type="button"
              className={`rounded-full px-8 py-3 text-base font-black active:scale-95 ${
                pendingClick.kind === "dialog"
                  ? "bg-[#1a4d45] text-white"
                  : "bg-white text-[#1a4d45]"
              }`}
              onClick={confirmClick}
            >
              {pendingClick.label}
            </button>
          </div>
        </div>
      )}
    </div>
  );

  const videoSeekRow = (dark: boolean) =>
    isVideo ? (
      <div className="mb-1 flex touch-none items-center gap-2">
        <button
          type="button"
          className={`flex h-11 min-w-11 shrink-0 items-center justify-center gap-0.5 rounded-full px-2 text-xs font-black ${
            dark ? "bg-white/15 text-white" : "bg-[#f7f8f3] text-[#1a4d45]"
          } disabled:opacity-40`}
          disabled={videoDur <= 0}
          aria-label={`快退${VIDEO_SKIP_SEC}秒`}
          title={`快退 ${VIDEO_SKIP_SEC} 秒`}
          onClick={() => {
            skipVideo(-VIDEO_SKIP_SEC);
            if (courseFullscreen) bumpFsChrome();
          }}
        >
          <RotateCcw size={16} />
          {VIDEO_SKIP_SEC}
        </button>
        <span className={`w-10 shrink-0 font-mono text-[10px] ${dark ? "text-white/80" : "text-[#6d7a74]"}`}>
          {formatClock(videoTime)}
        </span>
        <VideoSeekTrack
          time={videoTime}
          duration={videoDur}
          disabled={videoDur <= 0}
          dark={dark}
          onSeekStart={() => {
            seekingRef.current = true;
            videoWasPlayingRef.current = Boolean(videoRef.current && !videoRef.current.paused);
            if (courseFullscreen) bumpFsChrome();
          }}
          onSeek={(ratio) => {
            if (videoDur > 0) setVideoTime(ratio * videoDur);
            seekVideo(ratio);
          }}
          onSeekEnd={(ratio) => {
            seekVideo(ratio, { resume: videoWasPlayingRef.current });
            seekingRef.current = false;
            if (courseFullscreen) bumpFsChrome();
          }}
        />
        <span className={`w-10 shrink-0 text-right font-mono text-[10px] ${dark ? "text-white/80" : "text-[#6d7a74]"}`}>
          {formatClock(videoDur)}
        </span>
        <button
          type="button"
          className={`flex h-11 min-w-11 shrink-0 items-center justify-center gap-0.5 rounded-full px-2 text-xs font-black ${
            dark ? "bg-white/15 text-white" : "bg-[#f7f8f3] text-[#1a4d45]"
          } disabled:opacity-40`}
          disabled={videoDur <= 0}
          aria-label={`快进${VIDEO_SKIP_SEC}秒`}
          title={`快进 ${VIDEO_SKIP_SEC} 秒`}
          onClick={() => {
            skipVideo(VIDEO_SKIP_SEC);
            if (courseFullscreen) bumpFsChrome();
          }}
        >
          {VIDEO_SKIP_SEC}
          <RotateCw size={16} />
        </button>
      </div>
    ) : null;

  const cueButtons = (
    <div className="flex flex-wrap items-center justify-center gap-1.5">
      {TEACHER_CUES.map((c) => (
        <button
          key={c.id}
          type="button"
          title={CUE_LABEL[c.id]}
          className={`min-h-11 rounded-full px-3 py-2 text-sm font-bold ${
            courseFullscreen ? "bg-white text-[#1a4d45]" : "bg-[#d7efe4] text-[#1a4d45]"
          }`}
          onClick={() => {
            cueRobot(c.id);
            if (courseFullscreen) bumpFsChrome();
          }}
        >
          {c.icon} {CUE_LABEL[c.id]}
        </button>
      ))}
    </div>
  );

  const walkButtons = (
    <div className="flex flex-wrap items-center justify-center gap-1.5">
      {(
        [
          ["forward", "前进"],
          ["back", "后退"],
          ["left", "左转"],
          ["right", "右转"],
        ] as const
      ).map(([dir, label]) => (
        <button
          key={dir}
          type="button"
          className={`min-h-11 touch-none select-none rounded-xl px-2.5 py-2 text-sm font-black ${
            courseFullscreen ? "bg-white text-[#1a4d45]" : "bg-[#d7efe4] text-[#1a4d45]"
          }`}
          {...bindWalkPointer(dir)}
        >
          {label}
        </button>
      ))}
      <button
        type="button"
        className="min-h-11 rounded-xl bg-[#fdeaea] px-2.5 py-2 text-sm font-black text-[#b54747]"
        onClick={() => haltWalk("已停下")}
      >
        停下
      </button>
    </div>
  );

  const leftWing = moreOpen ? cueButtons : <div className="hidden min-w-[1px] sm:block sm:min-w-[8rem]" />;
  const rightWing = moreOpen ? walkButtons : <div className="hidden min-w-[1px] sm:block sm:min-w-[8rem]" />;

  const btnGhost = courseFullscreen
    ? "bg-white text-[#1a4d45]"
    : "bg-[#f7f8f3] text-[#1a4d45]";

  const centerTransport = (
    <div className="flex shrink-0 items-center justify-center gap-2 sm:gap-3">
      <button
        type="button"
        className={`flex h-12 w-12 items-center justify-center rounded-full disabled:opacity-40 ${btnGhost}`}
        disabled={idx === 0}
        aria-label="上一页"
        onClick={() => {
          setMoreOpen(false);
          go(idx - 1);
          if (courseFullscreen) bumpFsChrome();
        }}
      >
        <ChevronLeft />
      </button>
      <button
        type="button"
        className="flex h-14 w-14 items-center justify-center rounded-full bg-[#0d3d36] text-white shadow-lg"
        title={paused ? "从当前进度继续" : "暂停（保留进度）"}
        aria-label={paused ? "播放" : "暂停"}
        onClick={() => {
          togglePlayPause();
          if (courseFullscreen) bumpFsChrome();
        }}
      >
        {paused || (isVideo && !videoPlaying) ? <Play fill="currentColor" /> : <Pause fill="currentColor" />}
      </button>
      <button
        type="button"
        className={`flex h-12 w-12 items-center justify-center rounded-full disabled:opacity-40 ${btnGhost}`}
        disabled={idx >= pages.length - 1 || pageLocked}
        aria-label="下一页"
        title={pageLocked ? "锁定等待中" : "下一页"}
        onClick={() => {
          setMoreOpen(false);
          go(idx + 1);
          if (courseFullscreen) bumpFsChrome();
        }}
      >
        <ChevronRight />
      </button>
      {courseFullscreen ? (
        <button
          type="button"
          className="flex h-12 min-w-12 items-center justify-center gap-1 rounded-full bg-white px-3 text-sm font-black text-[#1a4d45] shadow"
          aria-label="退出全屏"
          title="退出全屏"
          onClick={() => void applyCourseFullscreen(false)}
        >
          <Minimize2 size={18} />
          退出
        </button>
      ) : (
        <>
          <button
            type="button"
            className={`flex h-12 w-12 items-center justify-center rounded-full ${
              moreOpen ? "bg-[#1a4d45] text-white" : btnGhost
            }`}
            aria-label="更多动作"
            aria-expanded={moreOpen}
            onClick={() => setMoreOpen((v) => !v)}
          >
            <MoreHorizontal />
          </button>
          <button
            type="button"
            className={`flex h-12 w-12 items-center justify-center rounded-full ${btnGhost}`}
            aria-label="课件全屏"
            title="课件全屏"
            onClick={() => {
              void applyCourseFullscreen(true);
            }}
          >
            <Maximize2 size={20} />
          </button>
        </>
      )}
    </div>
  );

  const chromeBody = (
    <>
      {videoSeekRow(courseFullscreen)}
      {!isVideo && !courseFullscreen ? (
        <div className="mb-1.5 flex items-center gap-2">
          <span className="w-10 shrink-0 font-mono text-[10px] text-[#6d7a74]">{idx + 1}</span>
          <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-[#1a4d45]/15">
            <div
              className="h-full rounded-full bg-[#1a4d45]"
              style={{ width: `${((idx + 1) / Math.max(1, pages.length)) * 100}%` }}
            />
          </div>
          <span className="w-10 shrink-0 text-right font-mono text-[10px] text-[#6d7a74]">{pages.length}</span>
        </div>
      ) : null}

      <div
        className={`flex flex-wrap items-center justify-center gap-2 sm:flex-nowrap sm:gap-3 ${
          courseFullscreen ? "mx-auto w-fit max-w-[100%] px-1 py-1" : ""
        }`}
      >
        {!courseFullscreen && leftWing}
        {centerTransport}
        {!courseFullscreen && rightWing}
      </div>

      {/* Fullscreen: cues always; walk behind toggle to keep bar short. */}
      {courseFullscreen && (
        <div className="mt-1.5 flex flex-col items-center gap-1.5 px-1">
          {cueButtons}
          <button
            type="button"
            className={`min-h-10 rounded-full px-4 text-sm font-black ${
              fsWalkOpen ? "bg-white text-[#1a4d45]" : "bg-white/20 text-white"
            }`}
            aria-expanded={fsWalkOpen}
            onClick={() => {
              setFsWalkOpen((v) => !v);
              bumpFsChrome();
            }}
          >
            {fsWalkOpen ? "收起行走" : "行走"}
          </button>
          {fsWalkOpen ? walkButtons : null}
        </div>
      )}

      {moreOpen && !courseFullscreen && (
        <div className="mt-1.5 flex flex-col items-center gap-1">
          <RouteBar value={audioRoute} onChange={chooseRoute} tone="light" />
          <p className="truncate text-center text-xs text-[#6d7a74]">
            {status}
            {paused ? " · 已暂停" : ""}
            {lastCueLabel ? ` · ${lastCueLabel}` : ""}
          </p>
        </div>
      )}
    </>
  );

  return (
    <div
      className={`relative flex h-full min-h-0 flex-col overflow-hidden ${
        courseFullscreen ? "bg-[#e8f4ff] text-white" : "bg-[#f7f8f3] text-[#1a4d45]"
      }`}
    >
      {!courseFullscreen && (
        <div className="flex shrink-0 items-center gap-3 px-4 pt-2 pl-16">
          <h2 className="truncate text-2xl font-black">{course.title}</h2>
          <span className="shrink-0 rounded-full bg-white px-3 py-1 text-sm font-black text-[#6d7a74]">
            {idx + 1}/{pages.length}
          </span>
        </div>
      )}

      <div
        className={
          courseFullscreen
            ? "relative flex min-h-0 flex-1"
            : "flex min-h-0 flex-1 flex-col gap-3 overflow-hidden px-4 py-2 md:flex-row md:px-6"
        }
      >
        {mediaPane}

        {!courseFullscreen && (
          <div className="flex min-h-0 w-full flex-col gap-2 overflow-hidden md:w-[38%]">
            <div className="min-h-0 flex-1 overflow-hidden rounded-3xl bg-white p-4 shadow-sm">
              <h2 className="mb-2 text-xl font-black text-[#1a4d45]">{pageTitle(page, idx)}</h2>
              <p className="line-clamp-4 text-base leading-relaxed text-[#1a4d45]">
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
              <div className="flex shrink-0 flex-col gap-2">
                {page.options.map((opt, i) => (
                  <button
                    key={opt}
                    type="button"
                    onClick={() => {
                      setPicked(i);
                      cutVoice();
                      const ac = new AbortController();
                      abortRef.current = ac;
                      const okAns = i === (page.correct ?? 0);
                      cueRobot(okAns ? page.bumiOnCorrect || "cheer" : page.bumiOnWrong || "swing");
                      const vp = voice?.pages?.find((x) => x.index === idx);
                      const clip = okAns ? vp?.success : vp?.fail;
                      if (clip?.file) {
                        void playClip(mediaUrl(base, clip.file), ac.signal);
                      } else {
                        const feedback = okAns ? page.successText : page.failText;
                        if (feedback) void speakBrowser(feedback, ac.signal);
                      }
                    }}
                    className={`rounded-2xl border-2 px-4 py-2 text-left text-sm font-bold ${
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

            {pageLocked && lockSkippable && (
              <button
                type="button"
                onClick={requestSkipLock}
                className="rounded-full bg-amber-400 py-3 font-black text-[#1a4d45]"
              >
                提前结束锁定（不必等满）
              </button>
            )}
            {((page.duration || 0) >= 60000 || page.duration === 0 || Boolean(page.bumi?.sequence?.length)) && (
              <button
                type="button"
                disabled={pageLocked}
                onClick={completeAndNext}
                className="rounded-full bg-[#1a4d45] py-3 font-black text-white disabled:opacity-40"
              >
                {pageLocked ? `锁定中 ${remain}s` : "下一环节"}
              </button>
            )}
          </div>
        )}
      </div>

      {courseFullscreen ? (
        <>
          {/* Emergency stop stays visible even when chrome is hidden. Exit lives in the bar. */}
          <div className="pointer-events-none absolute top-0 right-0 z-[70] flex items-start gap-2 p-3 pt-[max(0.75rem,env(safe-area-inset-top))] pr-[max(0.75rem,env(safe-area-inset-right))]">
            <button
              type="button"
              className="pointer-events-auto flex h-12 min-w-12 items-center justify-center gap-1 rounded-full bg-rose-600 px-3 text-sm font-black text-white shadow-lg"
              aria-label="急停"
              title="急停"
              onClick={doEmergency}
            >
              <Square size={14} fill="currentColor" />
              急停
            </button>
          </div>

          <div className="pointer-events-none absolute top-0 left-0 z-[70] p-3 pt-[max(0.75rem,env(safe-area-inset-top))] pl-[max(0.75rem,env(safe-area-inset-left))]">
            <span className="inline-flex min-h-10 items-center rounded-full bg-[#1a4d45]/90 px-3 text-sm font-black text-white shadow-lg">
              {idx + 1}/{pages.length}
            </span>
          </div>

          {/* Soft edge hints when chrome hidden. */}
          {!isVideo && !fsChromeVisible && (
            <>
              <div className="pointer-events-none absolute inset-y-0 left-0 z-[40] w-[min(12vw,4.5rem)] bg-gradient-to-r from-[#1a4d45]/20 to-transparent" />
              <div className="pointer-events-none absolute inset-y-0 right-0 z-[40] w-[min(12vw,4.5rem)] bg-gradient-to-l from-[#1a4d45]/20 to-transparent" />
            </>
          )}

          {/* Fallback hot zones — disabled while classroom gate / skippable lock CTA is up. */}
          {!fsChromeVisible && !classroomGateOpen && !(pageLocked && lockSkippable) && (
            <>
              <button
                type="button"
                aria-label="显示控制条"
                className="absolute inset-x-[15%] top-[20%] bottom-[20%] z-[45] bg-transparent"
                onClick={() => bumpFsChrome()}
              />
              <button
                type="button"
                aria-label="显示控制条"
                className="absolute inset-x-0 bottom-0 z-[60] h-20 bg-transparent"
                onClick={() => bumpFsChrome()}
              />
            </>
          )}
          {/* Tiny top-edge reveal when gates are open so chrome is still reachable. */}
          {!fsChromeVisible && (classroomGateOpen || (pageLocked && lockSkippable)) && (
            <button
              type="button"
              aria-label="显示控制条"
              className="absolute inset-x-[30%] top-0 z-[45] h-10 bg-transparent"
              onClick={() => bumpFsChrome()}
            />
          )}

          <div
            className={`absolute inset-x-0 bottom-0 z-50 px-3 pt-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] transition-opacity duration-300 ${
              fsChromeVisible
                ? "pointer-events-auto opacity-100"
                : "pointer-events-none opacity-0"
            }`}
          >
            <div className="mx-auto max-w-5xl rounded-3xl bg-[#1a4d45]/95 px-3 py-2.5 text-white shadow-2xl backdrop-blur-sm">
              {chromeBody}
            </div>
          </div>
        </>
      ) : (
        <div className="shrink-0 bg-[#f7f8f3] px-3 pt-1 pb-[max(0.35rem,env(safe-area-inset-bottom))] text-[#1a4d45]">
          {chromeBody}
        </div>
      )}
    </div>
  );
}
