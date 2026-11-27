"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect } from "react";
import { BookOpen, Hand, Hexagon, Lightbulb, PartyPopper, Settings, Square } from "lucide-react";
import { useCourseUi } from "@/components/course-ui-context";
import { useRobot } from "@/components/RobotProvider";
import { SettingsPanel } from "@/components/settings-panel";
import { useShellUi } from "@/components/shell-ui-context";

const TABS = [
  { href: "/", label: "设备", icon: Hexagon, match: (p: string) => p === "/" },
  { href: "/courses/", label: "上课", icon: BookOpen, match: (p: string) => p.startsWith("/courses") },
  {
    href: "/ceremony/",
    label: "科技节",
    icon: PartyPopper,
    match: (p: string) => p.startsWith("/ceremony"),
  },
  { href: "/dream/", label: "画画", icon: Lightbulb, match: (p: string) => p.startsWith("/dream") },
  { href: "/stage/", label: "迎宾", icon: Hand, match: (p: string) => p.startsWith("/stage") },
];

function isCoursePlayerPath(pathname: string): boolean {
  if (pathname.startsWith("/courses/play")) return true;
  if (pathname.startsWith("/courses/book/")) return true;
  return false;
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname() || "/";
  const { serverUp, state, emergencyStop, connecting, connect } = useRobot();
  const { courseFullscreen, setCourseFullscreen } = useCourseUi();
  const { settingsOpen, setSettingsOpen } = useShellUi();
  const mode = state?.mode ?? -1;
  const connected = Boolean(state?.connected || (mode >= 0 && (state?.frames ?? 0) > 0));
  const live = serverUp && connected;
  const coursePlayer = isCoursePlayerPath(pathname);
  const hideChrome = coursePlayer && courseFullscreen;
  const lockScreen = !pathname.startsWith("/courses/tank");

  useEffect(() => {
    if (!coursePlayer) {
      setCourseFullscreen(false);
      void window.tanqi?.setWindowFullscreen?.({ fullscreen: false }).catch(() => {});
    }
  }, [coursePlayer, setCourseFullscreen]);

  return (
    <div
      className={`flex h-dvh flex-col overflow-hidden text-[#1a4d45] ${
        hideChrome ? "bg-[#e8f4ff]" : "bg-[#f7f8f3]"
      }`}
    >
      {!hideChrome && (
        <header className="z-40 flex shrink-0 items-center gap-3 bg-[#f7f8f3] px-4 py-3">
          <img src="/images/logo.png" alt="" className="h-12 w-12 rounded-2xl object-contain" />
          <h1 className="min-w-0 flex-1 truncate text-xl font-black">探奇课堂</h1>
          {live ? (
            <span className="text-sm font-bold text-[#1a4d45]">● 已连接</span>
          ) : (
            <button
              type="button"
              disabled={connecting}
              onClick={() => void connect()}
              className="min-h-11 rounded-full px-3 text-sm font-bold text-[#6d7a74] disabled:opacity-60"
            >
              {connecting ? "连接中…" : "● 未连接"}
            </button>
          )}
          <button
            type="button"
            onClick={() => void emergencyStop()}
            className="flex min-h-12 items-center gap-2 rounded-full bg-[#fdeaea] px-4 text-base font-black text-[#b54747]"
          >
            <Square size={14} fill="currentColor" />
            紧急停止
          </button>
          <button
            type="button"
            aria-label="设置"
            onClick={() => setSettingsOpen(true)}
            className="flex h-12 w-12 items-center justify-center rounded-full bg-white shadow-sm"
          >
            <Settings size={20} />
          </button>
        </header>
      )}

      <main
        className={`flex min-h-0 flex-1 flex-col ${
          lockScreen
            ? "overflow-hidden [&>*]:flex [&>*]:min-h-0 [&>*]:flex-1 [&>*]:flex-col [&>*]:overflow-hidden"
            : "overflow-y-auto"
        } ${coursePlayer ? "px-0 py-0" : "px-4 py-2"}`}
      >
        {children}
      </main>

      {!coursePlayer && (
        <nav className="z-40 flex shrink-0 justify-center px-3 pt-1 pb-[max(0.5rem,env(safe-area-inset-bottom))]">
          <div className="flex items-center gap-1 rounded-full border border-[#1a4d45]/10 bg-white px-2 py-2 shadow-lg">
          {TABS.map((tab) => {
            const active = tab.match(pathname);
            const Icon = tab.icon;
            return (
              <Link
                key={tab.href}
                href={tab.href}
                className={`flex min-h-12 min-w-16 flex-col items-center justify-center rounded-full px-4 text-xs font-black ${
                  active ? "bg-[#1a4d45] text-white" : "text-[#6d7a74]"
                }`}
              >
                <Icon size={18} />
                {tab.label}
              </Link>
            );
          })}
          </div>
        </nav>
      )}

      {settingsOpen && !hideChrome && <SettingsPanel onClose={() => setSettingsOpen(false)} />}
    </div>
  );
}
