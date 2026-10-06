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
        className="absolute top-3 left-3 z-30 rounded-full bg-[#061018]/90 px-4 py-2 text-sm font-semibold text-cyan-100 shadow"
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
