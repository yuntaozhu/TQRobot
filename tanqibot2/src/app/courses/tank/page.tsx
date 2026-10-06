"use client";

import Link from "next/link";
import { ModuleGuard } from "@/components/ModuleGuard";
import { TankRobotCourse } from "@/components/TankRobotCourse";
import { COURSE_REQUIRE_STANDING } from "@/lib/flags";

function TankBody() {
  return (
    <div className="relative">
      <Link
        href="/courses/"
        className="absolute top-3 left-3 z-30 rounded-full bg-white/90 px-3 py-1 text-sm font-semibold text-emerald-800 shadow"
      >
        ← 课程列表
      </Link>
      <TankRobotCourse />
    </div>
  );
}

export default function TankCoursePage() {
  if (COURSE_REQUIRE_STANDING) {
    return (
      <ModuleGuard>
        <TankBody />
      </ModuleGuard>
    );
  }
  return <TankBody />;
}
