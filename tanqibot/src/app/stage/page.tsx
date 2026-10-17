"use client";

import { WelcomePlayer } from "@/components/WelcomePlayer";

export default function StagePage() {
  return (
    <div className="mx-auto flex h-full min-h-0 w-full max-w-6xl flex-col overflow-hidden">
      <h1 className="shrink-0 text-3xl font-black text-[#1a4d45]">迎宾</h1>
      <div className="mt-3 min-h-0 flex-1">
        <WelcomePlayer />
      </div>
    </div>
  );
}
