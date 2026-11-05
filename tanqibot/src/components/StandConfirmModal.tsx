"use client";

import { useEffect, useState } from "react";

const STAND_CHECKS = [
  "机器人面朝上平躺在平坦地面",
  "脚底和周围 2 米内没有杂物、没有人",
  "地面不打滑",
  "随时可以按「紧急停止」",
];

export function StandConfirmModal({
  open,
  busy,
  onClose,
  onConfirm,
  title = "起身前安全确认",
  subtitle = "未确认场地时不要起身。未站稳前，迎宾保持锁定。",
  checks = STAND_CHECKS,
  confirmLabel = "确认起身",
  busyLabel = "起身中…",
  checkboxLabel = "我已现场确认以上条件，允许发送一次起身指令",
}: {
  open: boolean;
  busy: boolean;
  onClose: () => void;
  onConfirm: () => void;
  title?: string;
  subtitle?: string;
  checks?: string[];
  confirmLabel?: string;
  busyLabel?: string;
  checkboxLabel?: string;
}) {
  const [ok, setOk] = useState(false);

  useEffect(() => {
    if (!open) setOk(false);
  }, [open]);

  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-[#1a4d45]/30 p-4">
      <div className="w-full max-w-lg rounded-[28px] bg-white p-6 text-[#1a4d45]">
        <h2 className="text-2xl font-black">{title}</h2>
        <p className="mt-2 text-sm text-[#6d7a74]">{subtitle}</p>
        <ul className="mt-4 space-y-3 text-base">
          {checks.map((c) => (
            <li key={c} className="flex gap-2">
              <span>●</span>
              {c}
            </li>
          ))}
        </ul>
        <label className="mt-6 flex items-start gap-3 text-base font-medium">
          <input
            type="checkbox"
            className="mt-1 h-6 w-6"
            checked={ok}
            onChange={(e) => setOk(e.target.checked)}
          />
          {checkboxLabel}
        </label>
        <div className="mt-6 flex gap-3">
          <button
            type="button"
            className="min-h-14 flex-1 rounded-2xl border border-[#1a4d45]/15 font-semibold"
            onClick={() => {
              setOk(false);
              onClose();
            }}
            disabled={busy}
          >
            取消
          </button>
          <button
            type="button"
            className="min-h-14 flex-1 rounded-2xl bg-[#1a4d45] font-black text-white disabled:opacity-40"
            disabled={!ok || busy}
            onClick={onConfirm}
          >
            {busy ? busyLabel : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
