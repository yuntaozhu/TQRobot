"use client";

import { useState } from "react";
import { ModuleCards } from "@/components/ModuleCards";
import { StandConfirmModal } from "@/components/StandConfirmModal";
import { WelcomePlayer } from "@/components/WelcomePlayer";
import { useRobot } from "@/components/RobotProvider";
import { poseLabel } from "@/lib/pose";

function fmt(n: number | undefined, d = 1) {
  return Number.isFinite(n) ? Number(n).toFixed(d) : "--";
}

export default function ControlPage() {
  const {
    serverUp,
    connecting,
    connectError,
    state,
    pose,
    standingHoldMs,
    modulesOpen,
    lockReason,
    busy,
    lastMsg,
    connectLogs,
    connect,
    send,
    standUp,
    emergencyStop,
  } = useRobot();
  const [standOpen, setStandOpen] = useState(false);
  const mode = state?.mode ?? -1;
  const accel = state?.accel || [0, 0, 0];
  const connected = Boolean(state?.connected || (mode >= 0 && (state?.frames ?? 0) > 0));

  return (
    <main className="mx-auto max-w-5xl px-5 py-6">
      <header className="mb-6 flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-sm font-semibold tracking-wide text-orange-600">TANQIBOT2 · 旧固件</p>
          <h1 className="text-3xl font-black">连接并控制小布米</h1>
          <p className="mt-1 text-sm text-stone-600">
            本版按旧运控板发 2 轴 ControlCmd（axes=[转向, 前进]）。新 SDK 固件请用原来的 tanqiBot。
            先连上、再起身。完全站稳后才能进入舞台剧和课程。
          </p>
        </div>
        <button
          type="button"
          onClick={() => void emergencyStop()}
          className="rounded-2xl bg-red-600 px-6 py-3 text-lg font-bold text-white shadow"
        >
          紧急停止
        </button>
      </header>

      <section className="mb-5 rounded-3xl border border-orange-200 bg-white p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="text-sm text-stone-500">BumiServer</div>
            <div className="text-xl font-bold">
              {serverUp ? (connected ? "机器人在线" : "BumiServer 在线 · 未收到机器人") : "未连接"}
            </div>
            <div className="text-sm text-stone-500">http://127.0.0.1:9550</div>
          </div>
          <button
            type="button"
            onClick={() => void connect()}
            disabled={connecting}
            className="rounded-2xl bg-stone-900 px-5 py-3 font-semibold text-white disabled:opacity-50"
          >
            {connecting ? "等待机器人…" : "连接小布米"}
          </button>
        </div>
        {connectError && <p className="mt-3 text-sm font-medium text-red-600">{connectError}</p>}
        {connectLogs.length > 0 && (
          <pre className="mt-3 max-h-40 overflow-auto rounded-xl bg-stone-900 p-3 text-[11px] leading-5 text-stone-100">
            {connectLogs.join("\n")}
          </pre>
        )}
      </section>

      <section className="mb-5 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Mode" value={`${mode} ${state?.mode_name || ""}`} warn={mode === 26} />
        <Stat label="电量" value={`${state?.battery ?? "--"}%`} warn={(state?.battery ?? 100) < 20} />
        <Stat
          label="姿态"
          value={poseLabel(pose)}
          ok={modulesOpen}
          warn={pose === "lying" || mode === 27}
        />
        <Stat
          label="门禁"
          value={modulesOpen ? "已站稳 · 可进模块" : "锁定"}
          ok={modulesOpen}
          warn={!modulesOpen}
        />
      </section>

      <p className="mb-5 text-sm text-stone-600">
        IMU {fmt(accel[0])} / {fmt(accel[1])} / {fmt(accel[2])}
        {pose === "standing" ? ` · 站立已保持 ${(standingHoldMs / 1000).toFixed(1)}s` : ""}
        {lockReason ? ` · ${lockReason}` : ""}
      </p>

      <section className="mb-6 rounded-3xl border border-stone-200 bg-white p-5">
        <h2 className="text-lg font-bold">系统与起身</h2>
        <div className="mt-4 grid grid-cols-2 gap-3 md:grid-cols-4">
          <Ctrl label="使能" hint="仅失能时使用" onClick={() => void send("start", { ver: 0, hor: 0 })} disabled={!!busy} />
          <Ctrl label="准备" hint="SWITCH → Mode 1" onClick={() => void send("switch", { ver: 0, hor: 0 })} disabled={!!busy} />
          <Ctrl label="停止" hint="DEFAULT" onClick={() => void emergencyStop()} disabled={false} />
          <Ctrl
            label="起身"
            hint="需确认 · FALLTOSTAND"
            danger
            onClick={() => setStandOpen(true)}
            disabled={!!busy || mode === 26}
          />
        </div>
        {lastMsg && <p className="mt-3 text-sm text-stone-700">{lastMsg}</p>}
        {busy && <p className="mt-1 text-sm text-orange-700">{busy}进行中，请勿连点</p>}
      </section>

      <section className="mb-6">
        <h2 className="mb-3 text-lg font-bold">功能模块</h2>
        <ModuleCards />
      </section>

      <section className="mb-8">
        <WelcomePlayer />
      </section>

      <StandConfirmModal
        open={standOpen}
        busy={busy === "起身"}
        onClose={() => setStandOpen(false)}
        onConfirm={async () => {
          setStandOpen(false);
          await standUp();
        }}
      />
    </main>
  );
}

function Stat({
  label,
  value,
  ok,
  warn,
}: {
  label: string;
  value: string;
  ok?: boolean;
  warn?: boolean;
}) {
  return (
    <div
      className={`rounded-2xl border bg-white p-4 ${
        ok ? "border-green-300" : warn ? "border-red-300" : "border-stone-200"
      }`}
    >
      <div className="text-xs text-stone-500">{label}</div>
      <div className={`mt-1 text-lg font-bold ${ok ? "text-green-700" : warn ? "text-red-700" : ""}`}>
        {value}
      </div>
    </div>
  );
}

function Ctrl({
  label,
  hint,
  onClick,
  disabled,
  danger,
}: {
  label: string;
  hint: string;
  onClick: () => void;
  disabled: boolean;
  danger?: boolean;
}) {
  return (
    <button
      type="button"
      disabled={disabled}
      onClick={onClick}
      className={`rounded-2xl px-3 py-4 text-left disabled:opacity-40 ${
        danger ? "bg-red-50 text-red-800 ring-1 ring-red-200" : "bg-stone-100"
      }`}
    >
      <div className="font-bold">{label}</div>
      <div className="text-xs text-stone-500">{hint}</div>
    </button>
  );
}
