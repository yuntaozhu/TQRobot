"use client";

import type { WalkStep } from "@/data/courseTypes";
import { WALK_LABEL, useBumiWalk } from "@/hooks/use-bumi-walk";

interface WalkPadProps {
  disabled?: boolean;
  speed?: number;
  onLabel?: (label: string) => void;
  compact?: boolean;
  /** Extra class on outer wrapper */
  className?: string;
}

export function WalkPad({ disabled, speed, onLabel, compact, className }: WalkPadProps) {
  const { bindWalkPointer, haltWalk } = useBumiWalk({ speed, onLabel });

  const btn =
    "touch-none select-none rounded-2xl bg-white text-sm font-black text-[#1a4d45] shadow-sm " +
    "disabled:opacity-40 active:bg-[#d7efe4] " +
    (compact ? "min-h-12 min-w-12 px-2" : "min-h-14 min-w-14 px-3 text-base");

  const hold = (dir: WalkStep) => ({
    ...bindWalkPointer(dir),
    disabled: Boolean(disabled),
    type: "button" as const,
    className: btn,
    "aria-label": `${WALK_LABEL[dir]}（按住）`,
    title: `按住${WALK_LABEL[dir]}，松手停止`,
  });

  return (
    <div className={className}>
      {!compact && (
        <p className="mb-2 text-xs font-bold leading-5 text-[#6d7a74]">
          请按住约 1～2 秒 · 松手即停 · 前进无效时到设置确认 hy0
        </p>
      )}
      <div className={`mx-auto grid max-w-[240px] grid-cols-3 gap-2 ${compact ? "" : ""}`}>
        <span />
        <button {...hold("forward")}>前进</button>
        <span />
        <button {...hold("left")}>左转</button>
        <button
          type="button"
          disabled={disabled}
          className={`${btn} bg-[#fdeaea] text-[#b54747]`}
          onClick={() => haltWalk("已停下")}
          aria-label="停下"
        >
          停下
        </button>
        <button {...hold("right")}>右转</button>
        <span />
        <button {...hold("back")}>后退</button>
        <span />
      </div>
    </div>
  );
}
