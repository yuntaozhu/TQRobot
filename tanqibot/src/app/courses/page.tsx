"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { useRobot } from "@/components/RobotProvider";
import { COURSE_REQUIRE_STANDING } from "@/lib/flags";
import { ModuleGuard } from "@/components/ModuleGuard";
import { TQ_BOOKS, lessonsForBook } from "@/data/tqCatalog";

interface CatalogLesson {
  book: string;
  lesson: string;
  title: string;
  cover?: string;
  href: string;
  ready: boolean;
}

interface CatalogBook {
  id: string;
  label: string;
  open: boolean;
  lessons: CatalogLesson[];
}

function lessonCover(baseUrl: string, lesson: { book: string; lesson: string; cover?: string }): string {
  if (!lesson.cover) return "";
  if (lesson.cover.startsWith("/")) return lesson.cover;
  if (!baseUrl) return "";
  const rel = lesson.cover
    .split("/")
    .filter(Boolean)
    .map((part) => encodeURIComponent(part))
    .join("/");
  return `${baseUrl}/${encodeURIComponent(lesson.book)}/${encodeURIComponent(lesson.lesson)}/${rel}`;
}

function CoursesBody() {
  const { modulesOpen } = useRobot();
  const [diskBooks, setDiskBooks] = useState<CatalogBook[] | null>(null);
  const [preferDisk, setPreferDisk] = useState(false);
  const [courseBaseUrl, setCourseBaseUrl] = useState("");
  const [diskError, setDiskError] = useState("");
  const [bookId, setBookId] = useState("1");
  const [selectedHref, setSelectedHref] = useState("");

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const info = await window.tanqi?.courseInfo?.();
        if (cancelled || !info) return;
        if (info.baseUrl) setCourseBaseUrl(info.baseUrl.replace(/\/$/, ""));
        setPreferDisk(Boolean(info.preferDisk));
        const books = (info.catalog?.books || []) as CatalogBook[];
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

  const books: CatalogBook[] = useMemo(() => {
    if (useDisk && diskBooks) return diskBooks;
    return TQ_BOOKS.map((book) => ({
      id: book.id,
      label: book.label,
      open: book.open,
      lessons: lessonsForBook(book.id).map((lesson) => ({
        book: lesson.book,
        lesson: lesson.lesson,
        title: lesson.title,
        cover: lesson.cover,
        href: lesson.href,
        ready: true,
      })),
    }));
  }, [useDisk, diskBooks]);

  const current = books.find((b) => b.id === bookId) || books[0];
  const lessons = current?.lessons || [];
  const selected = lessons.find((l) => l.href === selectedHref && l.ready) || lessons.find((l) => l.ready);

  return (
    <div className="mx-auto flex h-full min-h-0 w-full max-w-6xl flex-col overflow-hidden text-[#1a4d45]">
      <h1 className="shrink-0 text-3xl font-black">选一节课</h1>
      {!COURSE_REQUIRE_STANDING && !modulesOpen && (
        <p className="mt-3 text-sm font-bold text-[#6d7a74]">当前可预览课件。未连接时，语音和动作会跳过。</p>
      )}
      {diskError && preferDisk && (
        <p className="mt-3 rounded-2xl bg-white px-4 py-3 text-sm text-[#b54747]">{diskError}</p>
      )}

      <div className="mt-5 flex gap-2 overflow-x-auto pb-2">
        {books.map((book) => (
          <button
            key={book.id}
            type="button"
            onClick={() => {
              setBookId(book.id);
              setSelectedHref("");
            }}
            className={`min-h-11 shrink-0 rounded-full px-4 text-sm font-black ${
              current?.id === book.id ? "bg-[#1a4d45] text-white" : "bg-white text-[#6d7a74]"
            }`}
          >
            {book.label}
          </button>
        ))}
      </div>

      <div className="mt-3 flex min-h-0 flex-1 gap-4 overflow-x-auto overflow-y-hidden pb-2">
        {lessons.length === 0 ? (
          <p className="text-sm text-[#6d7a74]">{current?.open === false ? "这一册即将开放。" : "这一册还没有课。"}</p>
        ) : (
          lessons.map((lesson) => {
            const active = selected?.href === lesson.href;
            const cover = lessonCover(courseBaseUrl, lesson);
            return (
              <button
                key={lesson.href}
                type="button"
                disabled={!lesson.ready}
                onClick={() => setSelectedHref(lesson.href)}
                className={`flex h-full w-64 shrink-0 flex-col overflow-hidden rounded-[28px] bg-white text-left shadow-sm disabled:opacity-60 ${
                  active ? "ring-4 ring-[#1a4d45]" : ""
                }`}
              >
                <div className="relative min-h-0 flex-1 bg-[#f7f8f3]">
                  {cover ? (
                    <img src={cover} alt="" className="h-full w-full object-cover" />
                  ) : (
                    <div className="flex h-full items-center justify-center text-5xl">🔭</div>
                  )}
                </div>
                <div className="shrink-0 p-3">
                  <p className="text-xs font-bold text-[#6d7a74]">第{lesson.lesson}课</p>
                  <h3 className="mt-1 text-lg font-black">{lesson.title}</h3>
                </div>
              </button>
            );
          })
        )}
      </div>

      <div className="mt-2 flex shrink-0 items-center justify-end gap-3">
        {selected ? (
          <Link href={selected.href} className="min-h-12 px-3 text-sm font-black leading-[3rem] text-[#6d7a74]">
            预览
          </Link>
        ) : (
          <span className="min-h-12 px-3 text-sm font-black leading-[3rem] text-[#6d7a74]/50">预览</span>
        )}
        {selected ? (
          <Link
            href={selected.href}
            className="inline-flex min-h-14 items-center rounded-full bg-[#1a4d45] px-8 text-lg font-black text-white"
          >
            开始上课
          </Link>
        ) : (
          <span className="inline-flex min-h-14 items-center rounded-full bg-[#1a4d45]/30 px-8 text-lg font-black text-white">
            开始上课
          </span>
        )}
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
