"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { TqCoursePlayer } from "@/components/TqCoursePlayer";
import { COURSE_REQUIRE_STANDING } from "@/lib/flags";
import { ModuleGuard } from "@/components/ModuleGuard";

function PlayInner() {
  const sp = useSearchParams();
  const book = sp.get("book") || "";
  const lesson = sp.get("lesson") || "";
  if (!book || !lesson) {
    return (
      <div className="flex min-h-[50vh] flex-col items-center justify-center gap-3 text-slate-300">
        <p>缺少课程参数</p>
        <Link href="/courses/" className="text-cyan-300 underline">
          返回课程列表
        </Link>
      </div>
    );
  }
  return (
    <div className="relative">
      <Link
        href="/courses/"
        className="absolute top-3 left-3 z-30 rounded-full bg-black/50 px-3 py-1 text-sm font-bold text-white backdrop-blur"
      >
        ← 课程
      </Link>
      <TqCoursePlayer book={book} lesson={lesson} />
    </div>
  );
}

function GuardedPlay() {
  if (COURSE_REQUIRE_STANDING) {
    return (
      <ModuleGuard>
        <PlayInner />
      </ModuleGuard>
    );
  }
  return <PlayInner />;
}

export default function CoursePlayPage() {
  return (
    <Suspense fallback={<div className="p-8 text-center text-slate-300">加载课程…</div>}>
      <GuardedPlay />
    </Suspense>
  );
}
