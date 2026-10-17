"use client";

import Link from "next/link";
import { ChevronLeft } from "lucide-react";
import { useCourseUi } from "@/components/course-ui-context";

export function CourseBackLink() {
  const { courseFullscreen } = useCourseUi();
  if (courseFullscreen) return null;
  return (
    <Link
      href="/courses/"
      aria-label="返回选课"
      className="absolute top-3 left-4 z-30 flex h-11 w-11 items-center justify-center rounded-full bg-white text-[#1a4d45] shadow-sm"
    >
      <ChevronLeft />
    </Link>
  );
}
