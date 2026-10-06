"use client";

import { ModuleGuard } from "@/components/ModuleGuard";
import { WelcomePlayer } from "@/components/WelcomePlayer";

export default function StagePage() {
  return (
    <ModuleGuard>
      <div className="mx-auto max-w-4xl">
        <p className="text-sm text-slate-400">探奇舞台剧</p>
        <h1 className="text-3xl font-black">门口欢迎</h1>
        <p className="mt-2 text-sm text-slate-300">
          循环播放欢迎音频，每圈开头挥一次手。请先在配置页确认小布米已站稳。
        </p>
        <div className="mt-5">
          <WelcomePlayer />
        </div>
      </div>
    </ModuleGuard>
  );
}
