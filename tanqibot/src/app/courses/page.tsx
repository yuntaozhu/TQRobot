"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useRobot } from "@/components/RobotProvider";
import { COURSE_REQUIRE_STANDING } from "@/lib/flags";
import { ModuleGuard } from "@/components/ModuleGuard";
import { TQ_BOOKS, lessonsForBook } from "@/data/tqCatalog";

type DiskBook = {
  id: string;
  label: string;
  open: boolean;
  lessons: Array<{
    book: string;
    lesson: string;
    title: string;
    cover?: string;
    href: string;
    ready: boolean;
    needsPack?: boolean;
  }>;
};

function CoursesBody() {
  const { modulesOpen } = useRobot();
  const [diskBooks, setDiskBooks] = useState<DiskBook[] | null>(null);
  const [preferDisk, setPreferDisk] = useState(false);
  const [courseRoot, setCourseRoot] = useState("C:\\course");
  const [diskError, setDiskError] = useState("");

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const info = await window.tanqi?.courseInfo?.();
        if (cancelled || !info) return;
        if (info.root) setCourseRoot(info.root);
        setPreferDisk(Boolean(info.preferDisk));
        const books = info.catalog?.books || [];
        setDiskBooks(books);
        if (info.preferDisk && info.catalog?.error) setDiskError(info.catalog.error);
      } catch (e) {
        if (!cancelled) setDiskError(e instanceof Error ? e.message : "无法读取本地课程");
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const useDisk = preferDisk && Boolean(diskBooks && diskBooks.some((b) => b.lessons.length > 0));

  return (
    <div className="mx-auto max-w-4xl">
      <p className="text-sm text-slate-400">探奇课程</p>
      <h1 className="text-3xl font-black">按册选课</h1>
      <p className="mt-2 text-sm text-slate-300">
        {preferDisk ? (
          <>
            Pad 课件目录：<span className="font-semibold text-cyan-200">{courseRoot}</span>
            （如 {courseRoot}\第一册）
          </>
        ) : (
          <>
            本机开发模式：使用内置 <span className="font-semibold text-cyan-200">public/tqcourse</span>
            ；Pad 安装包会读 {courseRoot}
          </>
        )}
      </p>
      {!COURSE_REQUIRE_STANDING && !modulesOpen && (
        <p className="mt-4 rounded-2xl border border-amber-300/30 bg-amber-400/10 px-4 py-3 text-sm text-amber-100">
          当前可预览课件。语音和小布米动作在未连接时会跳过。
        </p>
      )}
      {diskError && preferDisk && (
        <p className="mt-3 rounded-2xl border border-rose-400/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-100">
          {diskError}
        </p>
      )}

      <div className="mt-6 space-y-8">
        {useDisk
          ? diskBooks!.map((book) => (
              <section key={book.id}>
                <div className="mb-3 flex items-baseline gap-3">
                  <h2 className="text-2xl font-black text-cyan-100">{book.label}</h2>
                  <span className="text-xs text-slate-500">{book.lessons.length} 课</span>
                </div>
                {book.lessons.length === 0 ? (
                  <p className="text-sm text-slate-500">本册暂无课时。</p>
                ) : (
                  <div className="grid gap-4 sm:grid-cols-2">
                    {book.lessons.map((lesson) =>
                      lesson.ready ? (
                        <Link
                          key={lesson.href}
                          href={lesson.href}
                          className="block rounded-[28px] border border-cyan-400/25 bg-[#08202a]/80 p-6 shadow-[0_0_30px_rgba(0,229,255,0.08)]"
                        >
                          <div className="text-4xl">📚</div>
                          <h3 className="mt-2 text-xl font-black">{lesson.title}</h3>
                          <p className="mt-2 text-sm leading-6 text-slate-300">{lesson.lesson}</p>
                          <span className="mt-4 inline-flex min-h-12 items-center rounded-2xl bg-cyan-400 px-5 font-black text-[#042028]">
                            打开课程
                          </span>
                        </Link>
                      ) : (
                        <div
                          key={lesson.href}
                          className="rounded-[28px] border border-white/10 bg-black/20 p-6 opacity-70"
                        >
                          <div className="text-4xl">📚</div>
                          <h3 className="mt-2 text-xl font-black">{lesson.title}</h3>
                          <p className="mt-2 text-sm text-slate-400">尚未生成 courserobot.json</p>
                        </div>
                      )
                    )}
                  </div>
                )}
              </section>
            ))
          : TQ_BOOKS.map((book) => {
              const lessons = lessonsForBook(book.id);
              return (
                <section key={book.id}>
                  <div className="mb-3 flex items-baseline gap-3">
                    <h2 className="text-2xl font-black text-cyan-100">{book.label}</h2>
                    {!book.open && (
                      <span className="rounded-full border border-white/15 px-3 py-0.5 text-xs text-slate-400">
                        即将开放
                      </span>
                    )}
                  </div>
                  {!book.open ? (
                    <p className="text-sm text-slate-500">开发模式仅列出已内置课包。</p>
                  ) : lessons.length === 0 ? (
                    <p className="text-sm text-slate-500">暂无已打包课时。</p>
                  ) : (
                    <div className="grid gap-4 sm:grid-cols-2">
                      {lessons.map((lesson) => (
                        <Link
                          key={lesson.href}
                          href={lesson.href}
                          className="block rounded-[28px] border border-cyan-400/25 bg-[#08202a]/80 p-6"
                        >
                          <div className="text-4xl">🔭</div>
                          <h3 className="mt-2 text-xl font-black">{lesson.title}</h3>
                          <span className="mt-4 inline-flex min-h-12 items-center rounded-2xl bg-cyan-400 px-5 font-black text-[#042028]">
                            打开课程
                          </span>
                        </Link>
                      ))}
                    </div>
                  )}
                </section>
              );
            })}

        <section>
          <h2 className="mb-3 text-2xl font-black text-cyan-100">示范课</h2>
          <Link
            href="/courses/tank/"
            className="block rounded-[28px] border border-emerald-400/25 bg-[#082a20]/80 p-6"
          >
            <div className="text-4xl">🛡️</div>
            <h3 className="mt-2 text-xl font-black">坦克机器人</h3>
            <p className="mt-2 text-sm leading-6 text-slate-300">内置示范课，开发联调用。</p>
            <span className="mt-4 inline-flex min-h-12 items-center rounded-2xl bg-emerald-400 px-5 font-black text-[#042028]">
              打开课程
            </span>
          </Link>
        </section>
      </div>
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
