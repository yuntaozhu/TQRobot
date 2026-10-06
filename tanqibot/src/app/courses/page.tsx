"use client";

import Link from "next/link";
import { useRobot } from "@/components/RobotProvider";
import { COURSE_REQUIRE_STANDING } from "@/lib/flags";
import { ModuleGuard } from "@/components/ModuleGuard";

function CoursesBody() {
  const { modulesOpen } = useRobot();
  return (
    <div className="mx-auto max-w-4xl">
      <p className="text-sm text-slate-400">探奇课程</p>
      <h1 className="text-3xl font-black">点进一门课就开始</h1>
      <p className="mt-2 text-sm text-slate-300">老师可随时暂停或跳步。大卡片适合手指点。</p>
      {!COURSE_REQUIRE_STANDING && !modulesOpen && (
        <p className="mt-4 rounded-2xl border border-amber-300/30 bg-amber-400/10 px-4 py-3 text-sm text-amber-100">
          当前可预览课件。语音和小布米动作在未连接时会跳过。
        </p>
      )}
      <Link
        href="/courses/tank/"
        className="mt-6 block rounded-[28px] border border-cyan-400/25 bg-[#08202a]/80 p-6 shadow-[0_0_30px_rgba(0,229,255,0.08)]"
      >
        <div className="text-4xl">🛡️</div>
        <h2 className="mt-2 text-2xl font-black">坦克机器人</h2>
        <p className="mt-2 text-sm leading-6 text-slate-300">
          语音讲解、零件图、搭建等待。开场挥手、点赞欢呼、结束再见。
        </p>
        <span className="mt-4 inline-flex min-h-12 items-center rounded-2xl bg-cyan-400 px-5 font-black text-[#042028]">
          打开课程
        </span>
      </Link>
    </div>
  );
}

export default function CoursesPage() {
  if (COURSE_REQUIRE_STANDING) {
    return (
      <ModuleGuard>
        <CoursesBody />
      </ModuleGuard>
    );
  }
  return <CoursesBody />;
}
