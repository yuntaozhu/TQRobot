"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useRobot } from "@/components/RobotProvider";

const TABS = [
  { href: "/", label: "配置", hint: "设备", match: (p: string) => p === "/" },
  { href: "/courses/", label: "课程", hint: "上课", match: (p: string) => p.startsWith("/courses") },
  { href: "/dream/", label: "造梦", hint: "打印", match: (p: string) => p.startsWith("/dream") },
  { href: "/stage/", label: "舞台", hint: "迎宾", match: (p: string) => p.startsWith("/stage") },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname() || "/";
  const { serverUp, state, emergencyStop, connecting, connect } = useRobot();
  const mode = state?.mode ?? -1;
  const connected = Boolean(state?.connected || (mode >= 0 && (state?.frames ?? 0) > 0));
  const live = serverUp && connected;

  return (
    <div className="flex min-h-dvh flex-col">
      <header className="sticky top-0 z-40 flex items-center gap-3 border-b border-cyan-400/15 bg-[#061018]/90 px-4 py-3 backdrop-blur-md">
        <div className="min-w-0 flex-1">
          <p className="text-[11px] font-semibold tracking-[0.28em] text-cyan-300/80">TANQIBOT</p>
          <h1 className="truncate text-lg font-black">探奇课堂</h1>
        </div>
        {live ? (
          <div className="rounded-full bg-cyan-400/15 px-3 py-1.5 text-sm font-semibold text-cyan-200">
            小布米在线
          </div>
        ) : (
          <button
            type="button"
            disabled={connecting}
            onClick={() => void connect()}
            className={`min-h-12 rounded-2xl px-5 text-base font-black ${
              connecting
                ? "bg-amber-400/20 text-amber-100"
                : "bg-cyan-400 text-[#042028] shadow-[0_0_24px_rgba(0,229,255,0.35)]"
            }`}
          >
            {connecting ? "连接中…" : "连接小布米"}
          </button>
        )}
        <button
          type="button"
          onClick={() => void emergencyStop()}
          className="min-h-12 rounded-2xl bg-[#ff3d6e] px-5 text-base font-black text-white shadow-[0_0_24px_rgba(255,61,110,0.35)]"
        >
          紧急停止
        </button>
      </header>

      <main className="min-h-0 flex-1 overflow-y-auto px-4 py-4 pb-28">{children}</main>

      <nav className="fixed right-0 bottom-0 left-0 z-40 grid grid-cols-4 border-t border-cyan-400/15 bg-[#07141c]/95 pb-[max(8px,env(safe-area-inset-bottom))] backdrop-blur-md">
        {TABS.map((tab) => {
          const active = tab.match(pathname);
          return (
            <Link
              key={tab.href}
              href={tab.href}
              className={`flex min-h-20 flex-col items-center justify-center gap-0.5 px-1 py-2 text-center ${
                active ? "text-cyan-200" : "text-slate-400"
              }`}
            >
              <span
                className={`h-1 w-8 rounded-full ${active ? "bg-cyan-300 shadow-[0_0_12px_#00e5ff]" : "bg-transparent"}`}
              />
              <span className="text-base font-black">{tab.label}</span>
              <span className="text-[11px] opacity-70">{tab.hint}</span>
            </Link>
          );
        })}
      </nav>
    </div>
  );
}
