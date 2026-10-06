"use client";

import { useState } from "react";

const CHECKS = [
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
}: {
  open: boolean;
  busy: boolean;
  onClose: () => void;
  onConfirm: () => void;
}) {
  const [ok, setOk] = useState(false);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/55 p-4">
      <div className="w-full max-w-lg rounded-3xl bg-white p-6 shadow-2xl">
        <h2 className="text-xl font-bold text-red-700">起身前安全确认</h2>
        <p className="mt-2 text-sm text-stone-600">
          起身是高风险动作。未确认场地时不要执行。未站稳前，舞台剧和课程保持锁定。
        </p>
        <ul className="mt-4 space-y-2 text-sm text-stone-800">
          {CHECKS.map((c) => (
            <li key={c} className="flex gap-2">
              <span className="text-orange-500">●</span>
              {c}
            </li>
          ))}
        </ul>
        <label className="mt-5 flex items-start gap-2 text-sm font-medium">
          <input
            type="checkbox"
            className="mt-1 h-4 w-4"
            checked={ok}
            onChange={(e) => setOk(e.target.checked)}
          />
          我已现场确认以上条件，允许发送一次起身指令
        </label>
        <div className="mt-6 flex gap-3">
          <button
            type="button"
            className="flex-1 rounded-2xl bg-stone-200 py-3 font-semibold"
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
            className="flex-1 rounded-2xl bg-red-600 py-3 font-semibold text-white disabled:opacity-40"
            disabled={!ok || busy}
            onClick={onConfirm}
          >
            {busy ? "起身中…" : "确认起身"}
          </button>
        </div>
      </div>
    </div>
  );
}
