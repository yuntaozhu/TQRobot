"use client";

import Link from "next/link";
import { useRobot } from "@/components/RobotProvider";

export function ModuleGuard({ children }: { children: React.ReactNode }) {
  const { modulesOpen, lockReason } = useRobot();

  if (!modulesOpen) {
    return (
      <div className="mx-auto max-w-lg rounded-[28px] border border-rose-400/25 bg-[#2a0814]/70 p-8 text-center">
        <p className="text-xl font-black text-rose-200">还不能进这一幕</p>
        <p className="mt-2 text-sm leading-6 text-slate-300">{lockReason || "请先在配置页连上小布米并站稳。"}</p>
        <Link
          href="/"
          className="mt-6 inline-flex min-h-12 items-center rounded-2xl bg-cyan-400 px-6 font-black text-[#042028]"
        >
          去配置页起身
        </Link>
      </div>
    );
  }
  return <>{children}</>;
}
