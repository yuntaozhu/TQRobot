"use client";

import { useEffect, useRef, useState } from "react";
import { useRobot } from "@/components/RobotProvider";

const AUDIO_SRC = "/audio/welcome.mp3";
const SWING_GAP_MS = 4000;

export function WelcomePlayer({ requireStanding = true }: { requireStanding?: boolean }) {
  const { modulesOpen, send, emergencyStop, lockReason } = useRobot();
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const lastSwing = useRef(0);
  const loopArmed = useRef(false);
  const sendRef = useRef(send);
  sendRef.current = send;
  const [playing, setPlaying] = useState(false);
  const allowed = !requireStanding || modulesOpen;

  useEffect(() => {
    const el = audioRef.current;
    if (!el) return;
    const cueSwing = () => {
      const now = Date.now();
      if (now - lastSwing.current < SWING_GAP_MS) return;
      lastSwing.current = now;
      void sendRef.current("swing", { ver: 0.3, hor: 0 }).catch(() => {});
    };
    const onTime = () => {
      if (el.currentTime > 0.8) loopArmed.current = true;
      if (loopArmed.current && el.currentTime < 0.2) {
        loopArmed.current = false;
        cueSwing();
      }
    };
    const onPlay = () => {
      setPlaying(true);
      cueSwing();
    };
    const onPause = () => setPlaying(false);
    el.addEventListener("timeupdate", onTime);
    el.addEventListener("play", onPlay);
    el.addEventListener("pause", onPause);
    return () => {
      el.removeEventListener("timeupdate", onTime);
      el.removeEventListener("play", onPlay);
      el.removeEventListener("pause", onPause);
    };
  }, []);

  useEffect(() => {
    if (allowed) return;
    const el = audioRef.current;
    if (el && !el.paused) {
      el.pause();
      el.currentTime = 0;
      setPlaying(false);
      void emergencyStop();
    }
  }, [allowed, emergencyStop]);

  const stopAll = async () => {
    const el = audioRef.current;
    if (el) {
      el.pause();
      el.currentTime = 0;
    }
    setPlaying(false);
    await emergencyStop();
  };

  return (
    <div className="rounded-[28px] border border-cyan-400/20 bg-[#08202a]/80 p-5">
      <h3 className="text-xl font-black">门口欢迎音频</h3>
      <p className="mt-2 text-sm leading-6 text-slate-300">
        播放《昆御府幼儿园欢迎你》。循环时每圈开头挥一次手（间隔至少 4 秒）。
      </p>
      <audio ref={audioRef} src={AUDIO_SRC} loop preload="auto" className="mt-4 w-full" controls={false} />
      {!allowed && (
        <p className="mt-3 text-sm font-medium text-rose-300">站稳后才能播放并挥手。{lockReason}</p>
      )}
      <div className="mt-5 grid grid-cols-1 gap-3 sm:grid-cols-2">
        <button
          type="button"
          disabled={!allowed}
          className="min-h-16 rounded-2xl bg-cyan-400 text-lg font-black text-[#042028] disabled:opacity-40"
          onClick={() => void audioRef.current?.play()}
        >
          {playing ? "播放中" : "开始欢迎"}
        </button>
        <button
          type="button"
          className="min-h-16 rounded-2xl bg-[#ff3d6e] text-lg font-black text-white"
          onClick={() => void stopAll()}
        >
          停止音频并停机
        </button>
      </div>
    </div>
  );
}
