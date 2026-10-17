"use client";

import Link from "next/link";
import { useRobot } from "@/components/RobotProvider";

export function ModuleGuard({ children }: { children: React.ReactNode }) {
  const { modulesOpen, lockReason } = useRobot();

  if (!modulesOpen) {
    return (
      <div className="mx-auto max-w-lg rounded-[28px] bg-white p-8 text-center text-[#1a4d45]">
        <p className="text-xl font-black">还不能进这一幕</p>
        <p className="mt-2 text-sm leading-6 text-[#6d7a74]">{lockReason || "请先在设备页连上小布米并站稳。"}</p>
        <Link
          href="/"
          className="mt-6 inline-flex min-h-12 items-center rounded-full bg-[#1a4d45] px-6 font-black text-white"
        >
          回设备页准备
        </Link>
      </div>
    );
  }
  return <>{children}</>;
}
