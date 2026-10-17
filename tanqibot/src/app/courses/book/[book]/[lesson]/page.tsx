import Link from "next/link";
import { TqCoursePlayer } from "@/components/TqCoursePlayer";
import { COURSE_REQUIRE_STANDING } from "@/lib/flags";
import { ModuleGuard } from "@/components/ModuleGuard";
import { TQ_LESSONS } from "@/data/tqCatalog";

export function generateStaticParams() {
  return TQ_LESSONS.map((l) => ({ book: l.book, lesson: l.lesson }));
}

function Player({ book, lesson }: { book: string; lesson: string }) {
  return (
    <div className="relative">
      <Link
        href="/courses/"
        className="absolute top-3 left-3 z-30 rounded-full bg-black/50 px-3 py-1 text-sm font-bold text-white backdrop-blur"
      >
        ← 课程
      </Link>
      {/* 内置路由 /courses/book/1/09：本机开发走 public/tqcourse；Pad 若同名文件夹也可被 play 页覆盖 */}
      <TqCoursePlayer book={book} lesson={lesson} preferDisk={false} />
    </div>
  );
}

export default async function BookLessonPage({
  params,
}: {
  params: Promise<{ book: string; lesson: string }>;
}) {
  const { book, lesson } = await params;
  if (COURSE_REQUIRE_STANDING) {
    return (
      <ModuleGuard>
        <Player book={book} lesson={lesson} />
      </ModuleGuard>
    );
  }
  return <Player book={book} lesson={lesson} />;
}
