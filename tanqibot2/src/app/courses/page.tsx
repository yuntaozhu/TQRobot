"use client";

import Link from "next/link";
import { useRobot } from "@/components/RobotProvider";
import { COURSE_REQUIRE_STANDING } from "@/lib/flags";
import { ModuleGuard } from "@/components/ModuleGuard";

function CoursesBody() {
  const { modulesOpen } = useRobot();
  return (
    <main className="mx-auto max-w-3xl px-5 py-8">
      <Link href="/" className="text-sm font-semibold text-orange-700">
        ← 返回控制页
      </Link>
      <h1 className="mt-4 text-3xl font-black">探奇课程</h1>
      {!COURSE_REQUIRE_STANDING && !modulesOpen && (
        <p className="mt-3 rounded-2xl bg-amber-50 px-4 py-3 text-sm text-amber-900">
          当前是课件调试预览：不连 BumiServer、小布米未站稳也可以看课。语音和小布米动作在未连接时会跳过。正式上课时再打开站稳门禁。
        </p>
      )}
      <p className="mt-2 text-sm text-stone-600">点进课程后，老师可随时暂停或跳步。</p>
      <Link
        href="/courses/tank/"
        className="mt-6 block rounded-3xl border border-emerald-200 bg-white p-6 shadow-sm hover:border-emerald-400 hover:shadow-md"
      >
        <div className="text-3xl">🛡️</div>
        <h2 className="mt-2 text-xl font-black text-emerald-900">坦克机器人</h2>
        <p className="mt-1 text-sm text-stone-600">
          对齐「神奇的飞机发射器」课堂节奏：语音讲解、零件图、搭建等待，开场挥手、点赞欢呼、结束再见。
        </p>
      </Link>
    </main>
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
