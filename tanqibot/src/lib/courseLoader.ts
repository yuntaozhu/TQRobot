import type { CourseRobot, CourseVoice } from "@/data/courseTypes";
import { courseBasePath } from "@/data/tqCatalog";

export type CourseSource = {
  /** URL prefix for media + json, e.g. http://127.0.0.1:54321/第一册/第1册第09课望远镜 */
  base: string;
  rootLabel: string;
};

let diskSource: { root: string; baseUrl: string; preferDisk: boolean } | null = null;

/** Pad 打包运行 → preferDisk；本机 next/electron:dev → 内置课 */
export async function resolveCourseRuntime(): Promise<{
  root: string;
  baseUrl: string;
  preferDisk: boolean;
} | null> {
  if (typeof window === "undefined") return null;
  const ipc = window.tanqi;
  if (!ipc?.courseInfo) return null;
  const info = await ipc.courseInfo();
  if (!info.ok) return null;
  diskSource = {
    root: info.root || "C:\\course",
    baseUrl: (info.baseUrl || "").replace(/\/$/, ""),
    preferDisk: Boolean(info.preferDisk),
  };
  return diskSource;
}

export async function resolveDiskCourseSource(): Promise<{ root: string; baseUrl: string } | null> {
  const rt = await resolveCourseRuntime();
  if (!rt?.baseUrl) return null;
  return { root: rt.root, baseUrl: rt.baseUrl };
}

export function diskLessonBase(book: string, lesson: string): string {
  if (!diskSource?.baseUrl) return "";
  return `${diskSource.baseUrl}/${encodeURIComponent(book)}/${encodeURIComponent(lesson)}`;
}

export async function loadCoursePackage(
  book: string,
  lesson: string,
  opts?: { preferDisk?: boolean }
): Promise<{
  base: string;
  course: CourseRobot;
  voice: CourseVoice | null;
  fromDisk: boolean;
}> {
  const preferDisk = opts?.preferDisk !== false;
  if (preferDisk) {
    const disk = await resolveDiskCourseSource();
    if (disk?.baseUrl) {
      const base = `${disk.baseUrl}/${encodeURIComponent(book)}/${encodeURIComponent(lesson)}`;
      try {
        const pkg = await fetchPackage(base);
        return { ...pkg, base, fromDisk: true };
      } catch {
        /* fall through to bundled */
      }
    }
  }

  const base = courseBasePath(book, lesson);
  const pkg = await fetchPackage(base);
  return { ...pkg, base, fromDisk: false };
}

async function fetchPackage(base: string): Promise<{ course: CourseRobot; voice: CourseVoice | null }> {
  let courseRes = await fetch(`${base}/courserobot.json`, { cache: "no-store" });
  if (!courseRes.ok) {
    courseRes = await fetch(`${base}/course.json`, { cache: "no-store" });
  }
  if (!courseRes.ok) throw new Error(`缺少 courserobot.json (${courseRes.status}) · ${base}`);
  const course = (await courseRes.json()) as CourseRobot;

  if (!course.preclass?.length) {
    try {
      const preRes = await fetch(`${base}/preclass.json`, { cache: "no-store" });
      if (preRes.ok) {
        const pre = (await preRes.json()) as { sequence?: CourseRobot["preclass"]; steps?: CourseRobot["preclass"] };
        const seq = pre.sequence || pre.steps;
        if (seq?.length) course.preclass = seq;
      }
    } catch {
      /* optional */
    }
  }

  let voice: CourseVoice | null = null;
  try {
    const voiceRes = await fetch(`${base}/coursevoice.json`, { cache: "no-store" });
    if (voiceRes.ok) voice = (await voiceRes.json()) as CourseVoice;
  } catch {
    voice = null;
  }
  return { course, voice };
}

export function mediaUrl(base: string, rel?: string | null): string {
  if (!rel) return "";
  const clean = rel.replace(/^\.?\/?/, "");
  const parts = clean.split("/").map((p) => encodeURIComponent(p));
  return `${base}/${parts.join("/")}`;
}
