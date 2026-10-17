"use client";

import { WelcomePlayer } from "@/components/WelcomePlayer";

export default function StagePage() {
  return (
    <div className="mx-auto max-w-6xl">
      <h1 className="text-4xl font-black text-[#1a4d45]">迎宾</h1>
      <div className="mt-5">
        <WelcomePlayer />
      </div>
    </div>
  );
}
