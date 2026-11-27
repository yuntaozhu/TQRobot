"use client";

import { useEffect, useState } from "react";
import {
  CEREMONY_SOUND_KEY,
  playSoundCheck,
  readPrefOn,
  stopCeremonyAudio,
  writePrefOn,
  type CeremonySoundCheck,
} from "@/lib/ceremony";

interface ActivitySoundCheckProps {
  title: string;
  sound: CeremonySoundCheck;
  onBack: () => void;
  onReady: () => void;
  onFail: () => void;
}

export function ActivitySoundCheck({
  title,
  sound,
  onBack,
  onReady,
  onFail,
}: ActivitySoundCheckProps) {
  const [soundOn, setSoundOn] = useState(() => readPrefOn(CEREMONY_SOUND_KEY, true));
  const [msg, setMsg] = useState("");
  const [playing, setPlaying] = useState(false);
  const [failed, setFailed] = useState(false);

  const play = async () => {
    if (!soundOn) {
      setMsg("声音已关闭 · 点右上角打开后再试听");
      return;
    }
    setPlaying(true);
    try {
      const r = await playSoundCheck({ audio: sound.audio, line: sound.line });
      setMsg(r.msg);
    } finally {
      setPlaying(false);
    }
  };

  useEffect(() => {
    if (!soundOn) {
      stopCeremonyAudio();
      setMsg("声音已关闭");
      return;
    }
    void play();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const toggleSound = () => {
    const next = !soundOn;
    setSoundOn(next);
    writePrefOn(CEREMONY_SOUND_KEY, next);
    if (!next) {
      stopCeremonyAudio();
      setPlaying(false);
      setMsg("声音已关闭");
      return;
    }
    setMsg("声音已打开");
    void play();
  };

  return (
    <div className="mx-auto flex h-full min-h-0 w-full max-w-xl flex-col overflow-hidden">
      <div className="flex shrink-0 items-center gap-3">
        <button
          type="button"
          onClick={() => {
            stopCeremonyAudio();
            onBack();
          }}
          className="rounded-full px-3 py-2 text-base font-black text-[#1a4d45]"
        >
          ← 返回
        </button>
        <h1 className="flex-1 text-center text-xl font-black text-[#1a4d45]">{title}</h1>
        <button
          type="button"
          onClick={toggleSound}
          className={`rounded-full px-3 py-2 text-sm font-black ${
            soundOn
              ? "bg-[#d7efe4] text-[#1a4d45]"
              : "bg-[#fdeaea] text-[#b54747]"
          }`}
        >
          {soundOn ? "声音开" : "声音关"}
        </button>
      </div>

      <div className="flex min-h-0 flex-1 flex-col items-center justify-center px-4 text-center">
        <div className="flex h-28 w-28 items-center justify-center rounded-[28px] bg-[#eef6f2] text-5xl text-[#1a4d45]">
          ♪
        </div>
        <h2 className="mt-8 text-3xl font-black leading-snug text-[#1a4d45]">
          {sound.title || "听到小布米的声音了吗？"}
        </h2>
        <p className="mt-3 text-base font-bold text-[#6d7a74]">
          {sound.subtitle || "音箱里会播放试音。"}
        </p>
        {msg && <p className="mt-3 text-sm font-bold text-[#1a4d45]">{msg}</p>}

        <button
          type="button"
          disabled={playing || !soundOn}
          onClick={() => void play()}
          className="mt-6 rounded-full border border-[#1a4d45]/20 bg-white px-5 py-2 text-sm font-black text-[#1a4d45] disabled:opacity-50"
        >
          {playing ? "播放中…" : "再听一次"}
        </button>

        <button
          type="button"
          onClick={() => {
            stopCeremonyAudio();
            onReady();
          }}
          className="mt-8 min-h-14 w-full max-w-md rounded-full bg-[#1a4d45] text-lg font-black text-white"
        >
          听到了，准备开演
        </button>
        <button
          type="button"
          onClick={() => {
            setFailed(true);
            onFail();
          }}
          className="mt-3 min-h-14 w-full max-w-md rounded-full border-2 border-[#1a4d45] bg-white text-lg font-black text-[#1a4d45]"
        >
          没听到
        </button>
        {failed && (
          <div className="mt-4 w-full max-w-md rounded-2xl bg-[#fff4e5] px-4 py-3 text-left text-sm font-bold leading-6 text-[#9a5b00]">
            请检查平板音量、外放/音箱，以及是否勿扰。可「再听一次」，或暂时跳过：
            <button
              type="button"
              onClick={() => {
                stopCeremonyAudio();
                onReady();
              }}
              className="mt-2 block w-full rounded-full bg-[#1a4d45] py-2 text-white"
            >
              仍然开演
            </button>
          </div>
        )}
      </div>

      <p className="shrink-0 pb-4 text-center text-sm font-bold text-[#6d7a74]">
        {sound.dnd_hint || "演出前，记得打开平板的勿扰模式。"}
      </p>
    </div>
  );
}
