"use client";

import Link from "next/link";
import { useRobot } from "@/components/RobotProvider";
import { COURSE_REQUIRE_STANDING } from "@/lib/flags";

export function ModuleCards() {
  const { modulesOpen, lockReason } = useRobot();

  const stageLocked = !modulesOpen;
  const courseLocked = COURSE_REQUIRE_STANDING && !modulesOpen;

  return (
    <div className="grid gap-4 md:grid-cols-2">
      {stageLocked ? (
        <div className="rounded-3xl border border-stone-200 bg-stone-100 p-5 opacity-70">
          <div className="text-lg font-bold">探奇舞台剧</div>
          <p className="mt-1 text-sm text-stone-600">门口欢迎：循环播放「幼儿园欢迎你」，并同步挥手。</p>
          <p className="mt-3 text-xs font-medium text-red-600">未站稳锁定 · {lockReason}</p>
        </div>
      ) : (
        <Link href="/stage/" className="block">
          <div className="rounded-3xl border border-orange-200 bg-white p-5 shadow-sm transition hover:border-orange-400 hover:shadow-md">
            <div className="text-lg font-bold">探奇舞台剧</div>
            <p className="mt-1 text-sm text-stone-600">门口欢迎：循环播放「幼儿园欢迎你」，并同步挥手。</p>
          </div>
        </Link>
      )}

      {courseLocked ? (
        <div className="rounded-3xl border border-stone-200 bg-stone-100 p-5 opacity-70">
          <div className="text-lg font-bold">探奇课程</div>
          <p className="mt-1 text-sm text-stone-600">坦克机器人等互动课。须先站稳。</p>
          <p className="mt-3 text-xs font-medium text-red-600">未站稳锁定 · {lockReason}</p>
        </div>
      ) : (
        <Link href="/courses/" className="block">
          <div className="rounded-3xl border border-orange-200 bg-white p-5 shadow-sm transition hover:border-orange-400 hover:shadow-md">
            <div className="text-lg font-bold">探奇课程</div>
            <p className="mt-1 text-sm text-stone-600">坦克机器人等互动课。可先预览课件。</p>
            {!modulesOpen && (
              <p className="mt-3 text-xs font-medium text-amber-700">
                调试预览中：未连小布米也可打开。正式上课把 COURSE_REQUIRE_STANDING 改为 true。
              </p>
            )}
          </div>
        </Link>
      )}
    </div>
  );
}
