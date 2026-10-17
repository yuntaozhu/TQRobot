import type { CourseMeta } from "@/data/courseTypes";

/** Static catalog — expand as more lessons are packaged under public/tqcourse */
export const TQ_BOOKS = [
  { id: "1", label: "第1册", open: true },
  { id: "3", label: "第3册", open: false },
  { id: "5", label: "第5册", open: false },
  { id: "7", label: "第7册", open: false },
] as const;

/** Packaged lessons available in this build */
export const TQ_LESSONS: CourseMeta[] = [
  {
    book: "1",
    lesson: "09",
    slug: "telescope",
    title: "第9课 望远镜",
    href: "/courses/book/1/09/",
    cover: "/tqcourse/1/09/resource/%E4%BD%9C%E5%93%81%E5%9B%BE.png",
    ready: true,
  },
];

export function lessonsForBook(book: string): CourseMeta[] {
  return TQ_LESSONS.filter((l) => l.book === book);
}

export function courseBasePath(book: string, lesson: string): string {
  return `/tqcourse/${book}/${lesson}`;
}
