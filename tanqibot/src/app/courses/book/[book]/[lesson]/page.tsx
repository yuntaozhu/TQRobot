import { CourseBackLink } from "@/components/course-back-link";
import { TqCoursePlayer } from "@/components/TqCoursePlayer";
import { COURSE_REQUIRE_STANDING } from "@/lib/flags";
import { ModuleGuard } from "@/components/ModuleGuard";
import { TQ_LESSONS } from "@/data/tqCatalog";

export function generateStaticParams() {
  return TQ_LESSONS.map((l) => ({ book: l.book, lesson: l.lesson }));
}

function Player({ book, lesson }: { book: string; lesson: string }) {
  return (
    <div className="relative min-h-0 flex-1">
      <CourseBackLink />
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
