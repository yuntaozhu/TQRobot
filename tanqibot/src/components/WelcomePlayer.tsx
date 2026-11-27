"use client";

import { useEffect, useRef, useState } from "react";
import { useRobot } from "@/components/RobotProvider";
import {
  CEREMONY_SOUND_KEY,
  readPrefOn,
  writePrefOn,
} from "@/lib/ceremony";

const SWING_GAP_MS = 4000;
const CUSTOM_KEY = "tq.welcomeCustom";
const PRESET_SRC = "/audio/welcome-preset.mp3";
const DEFAULT_HINT = "预置欢迎语循环播放，每圈开头挥一次手。";

function b64ToObjectUrl(b64: string, mime = "audio/mpeg"): string {
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return URL.createObjectURL(new Blob([bytes], { type: mime }));
}

export function WelcomePlayer({ requireStanding = true }: { requireStanding?: boolean }) {
  const { modulesOpen, send, emergencyStop, lockReason } = useRobot();
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const objectUrlRef = useRef<string | null>(null);
  const lastSwing = useRef(0);
  const loopArmed = useRef(false);
  const sendRef = useRef(send);
  sendRef.current = send;
  const playingRef = useRef(false);
  const [playing, setPlaying] = useState(false);
  const [busy, setBusy] = useState(false);
  const [hint, setHint] = useState("");
  const [mode, setMode] = useState<"welcome" | "intro" | "bye">("welcome");
  const [siteChecked, setSiteChecked] = useState(false);
  const [soundOn, setSoundOn] = useState(() => readPrefOn(CEREMONY_SOUND_KEY, true));
  const [customText, setCustomText] = useState("小朋友们好，欢迎来到探奇课堂。");
  const allowed = !requireStanding || modulesOpen;
  const script =
    mode === "intro"
      ? "我是小布米，今天带大家一起探奇。"
      : mode === "bye"
        ? "今天的探奇结束啦，小朋友们再见。"
        : "小朋友们好！欢迎来到探奇课堂。";

  useEffect(() => {
    try {
      const saved = localStorage.getItem(CUSTOM_KEY);
      if (saved) setCustomText(saved);
    } catch {
      /* ignore */
    }
  }, []);

  useEffect(() => {
    return () => {
      if (objectUrlRef.current) {
        URL.revokeObjectURL(objectUrlRef.current);
        objectUrlRef.current = null;
      }
    };
  }, []);

  useEffect(() => {
    if (allowed) return;
    const el = audioRef.current;
    if (el && !el.paused) {
      el.pause();
      el.currentTime = 0;
    }
    playingRef.current = false;
    setPlaying(false);
    void emergencyStop();
  }, [allowed, emergencyStop]);

  const cueSwing = () => {
    if (!allowed) return;
    const now = Date.now();
    if (now - lastSwing.current < SWING_GAP_MS) return;
    lastSwing.current = now;
    void sendRef.current("swing", { ver: 0.3, hor: 0 }).catch(() => {});
  };

  const revokeObjectUrl = () => {
    if (objectUrlRef.current) {
      URL.revokeObjectURL(objectUrlRef.current);
      objectUrlRef.current = null;
    }
  };

  const stopAll = async () => {
    playingRef.current = false;
    const el = audioRef.current;
    if (el) {
      el.pause();
      el.currentTime = 0;
      el.onended = null;
      el.ontimeupdate = null;
      el.onplay = null;
      el.onpause = null;
    }
    setPlaying(false);
    setBusy(false);
    await emergencyStop();
  };

  const bindLoopSwing = (el: HTMLAudioElement) => {
    loopArmed.current = false;
    el.ontimeupdate = () => {
      if (el.currentTime > 0.8) loopArmed.current = true;
      if (loopArmed.current && el.currentTime < 0.2) {
        loopArmed.current = false;
        cueSwing();
      }
    };
    el.onplay = () => {
      setPlaying(true);
      cueSwing();
    };
    el.onpause = () => {
      if (!playingRef.current) setPlaying(false);
    };
  };

  const playPreset = async (once = false) => {
    if (!soundOn) {
      setHint("声音已关闭 · 点右上角「声音开」后再播");
      return;
    }
    const el = audioRef.current;
    if (!el) return;
    revokeObjectUrl();
    el.loop = !once;
    el.src = PRESET_SRC;
    if (once) {
      el.ontimeupdate = null;
      el.onplay = () => setPlaying(true);
      el.onended = () => {
        playingRef.current = false;
        setPlaying(false);
      };
    } else {
      bindLoopSwing(el);
    }
    playingRef.current = true;
    setHint(once ? "正在试听欢迎语。" : DEFAULT_HINT);
    try {
      await el.play();
      setPlaying(true);
    } catch (e) {
      setHint(e instanceof Error ? e.message : "预置欢迎语无法播放");
      playingRef.current = false;
      setPlaying(false);
    }
  };

  const playCustomTts = async (text?: string, once = false) => {
    if (!soundOn) {
      setHint("声音已关闭 · 点右上角「声音开」后再播");
      return;
    }
    const clean = (text ?? customText).trim();
    if (!clean) return;
    try {
      localStorage.setItem(CUSTOM_KEY, clean);
    } catch {
      /* ignore */
    }
    setBusy(true);
    setHint("正在用上课同款音色合成…");
    try {
      const ipc = window.tanqi;
      if (!ipc?.synthesizeWelcome) {
        setHint("请在桌面端打开，或改用默认预置欢迎语。");
        return;
      }
      const r = await ipc.synthesizeWelcome({ text: clean });
      if (!r.ok || !r.mp3Base64) {
        setHint(r.error || "合成失败");
        return;
      }
      revokeObjectUrl();
      const url = b64ToObjectUrl(r.mp3Base64);
      objectUrlRef.current = url;
      const el = audioRef.current;
      if (!el) {
        setHint("音频组件未就绪");
        return;
      }
      el.loop = !once;
      el.src = url;
      if (once) {
        el.ontimeupdate = null;
        el.onplay = () => setPlaying(true);
        el.onended = () => {
          playingRef.current = false;
          setPlaying(false);
        };
      } else {
        bindLoopSwing(el);
      }
      playingRef.current = true;
      setHint(r.cached ? "已缓存 · 天才童声" : "已合成 · 天才童声");
      await el.play();
      setPlaying(true);
    } catch (e) {
      setHint(e instanceof Error ? e.message : "合成失败");
      playingRef.current = false;
      setPlaying(false);
    } finally {
      setBusy(false);
    }
  };

  const modes: { id: "welcome" | "intro" | "bye"; label: string }[] = [
    { id: "welcome", label: "欢迎" },
    { id: "intro", label: "介绍" },
    { id: "bye", label: "再见" },
  ];

  return (
    <div className="grid h-full min-h-0 gap-4 overflow-hidden text-[#1a4d45] lg:grid-cols-[220px_1fr]">
      <div>
        <div className="flex flex-col gap-3">
          {modes.map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => {
                void stopAll();
                setMode(item.id);
              }}
              className={`min-h-16 rounded-3xl px-4 text-left text-lg font-black ${
                mode === item.id ? "bg-[#d7efe4]" : "bg-white"
              }`}
            >
              {item.label}
            </button>
          ))}
        </div>
        <label className="mt-4 flex items-center gap-2 text-sm font-bold">
          <input
            type="checkbox"
            className="h-5 w-5"
            checked={siteChecked}
            onChange={(e) => setSiteChecked(e.target.checked)}
          />
          场地已检查
        </label>
      </div>

      <div className="relative flex h-full min-h-0 flex-col overflow-hidden">
        <button
          type="button"
          onClick={() => {
            const next = !soundOn;
            setSoundOn(next);
            writePrefOn(CEREMONY_SOUND_KEY, next);
            if (!next) {
              void stopAll();
              setHint("声音已关闭");
            } else {
              setHint("声音已打开 · 可点「听一听」或「开始迎宾」");
            }
          }}
          className={`absolute top-2 left-2 z-10 rounded-full px-3 py-2 text-sm font-black shadow-sm ${
            soundOn
              ? "bg-[#d7efe4] text-[#1a4d45]"
              : "bg-[#fdeaea] text-[#b54747]"
          }`}
        >
          {soundOn ? "声音开" : "声音关"}
        </button>
        <img src="/images/bumi.png" alt="小布米" className="mx-auto min-h-0 w-auto flex-1 object-contain" />
        <div className="absolute top-6 right-0 max-w-xs rounded-3xl bg-white px-4 py-3 text-base font-bold shadow-sm">
          {script}
        </div>
        <audio ref={audioRef} preload="auto" className="hidden" controls={false} />
        {hint && <p className="mt-2 text-center text-sm text-[#6d7a74]">{hint}</p>}
        {!allowed && (
          <p className="mt-2 text-center text-sm font-bold text-[#b54747]">
            听一听可以先播。开始迎宾需要小布米站稳。{lockReason}
          </p>
        )}
        <div className="mt-4 flex flex-wrap justify-end gap-3">
          {playing && (
            <button
              type="button"
              className="min-h-14 rounded-full bg-white px-5 font-black"
              onClick={() => void stopAll()}
            >
              停止迎宾
            </button>
          )}
          <button
            type="button"
            disabled={busy}
            className="min-h-14 rounded-full bg-white px-5 font-black disabled:opacity-40"
            onClick={() => {
              if (mode === "welcome") void playPreset(true);
              else void playCustomTts(script, true);
            }}
          >
            听一听
          </button>
          <button
            type="button"
            disabled={busy || !siteChecked || !allowed}
            className="min-h-16 rounded-full bg-[#1a4d45] px-8 text-lg font-black text-white disabled:opacity-40"
            onClick={() => {
              if (mode === "welcome") void playPreset(false);
              else void playCustomTts(script, false);
            }}
          >
            {busy ? "合成中…" : playing ? "迎宾中" : "开始迎宾"}
          </button>
        </div>
      </div>
    </div>
  );
}
