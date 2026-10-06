"use client";

import Link from "next/link";
import { ModuleGuard } from "@/components/ModuleGuard";
import { WelcomePlayer } from "@/components/WelcomePlayer";

export default function StagePage() {
  return (
    <ModuleGuard>
      <main className="mx-auto max-w-3xl px-5 py-8">
        <Link href="/" className="text-sm font-semibold text-orange-700">
          ← 返回控制页
        </Link>
        <h1 className="mt-4 text-3xl font-black">探奇舞台剧 · 门口欢迎</h1>
        <p className="mt-2 text-stone-600">
          小布米已站稳。循环播放「昆御府幼儿园欢迎你」，挥手与每一圈音频开头对齐。
        </p>
        <div className="mt-6">
          <WelcomePlayer />
        </div>
      </main>
    </ModuleGuard>
  );
}
