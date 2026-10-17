"use client";

import { useState } from "react";
import { ClassroomDevices } from "@/components/ClassroomDevices";
import { StandConfirmModal } from "@/components/StandConfirmModal";
import { useRobot } from "@/components/RobotProvider";
import { poseLabel } from "@/lib/pose";

function fmt(n: number | undefined, d = 1) {
  return Number.isFinite(n) ? Number(n).toFixed(d) : "--";
}

export function ConfigDashboard() {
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
  const [showLogs, setShowLogs] = useState(false);
  const mode = state?.mode ?? -1;
  const accel = state?.accel || [0, 0, 0];
  const connected = Boolean(state?.connected || (mode >= 0 && (state?.frames ?? 0) > 0));
  const live = serverUp && connected;
  const battery = state?.battery;
  const batteryWarn = (battery ?? 100) < 20;
  const poseOk = pose === "standing" && standingHoldMs >= 1500;

  return (
    <div className="mx-auto max-w-6xl space-y-4">
      {!live && (
        <section className="rounded-[28px] border-2 border-cyan-300/50 bg-cyan-400/10 p-5 shadow-[0_0_40px_rgba(0,229,255,0.15)]">
          <p className="text-sm font-semibold text-cyan-200">尚未连接小布米</p>
          <p className="mt-1 text-xl font-black">先连 VONETS，再点下方大按钮启动 BumiServer</p>
          <button
            type="button"
            disabled={connecting}
            onClick={() => void connect()}
            className="mt-4 flex min-h-16 w-full items-center justify-center rounded-[22px] bg-cyan-400 text-xl font-black text-[#042028] disabled:opacity-60"
          >
            {connecting ? "正在连接小布米…" : "连接小布米"}
          </button>
          {connectError && <p className="mt-3 text-sm font-medium text-rose-300">{connectError}</p>}
        </section>
      )}

      <div className="grid gap-4 lg:grid-cols-[1.15fr_0.85fr]">
        <section className="relative overflow-hidden rounded-[28px] border border-cyan-400/20 bg-[#08202a]/80 p-5 shadow-[inset_0_0_60px_rgba(0,229,255,0.06)]">
          <div className="mb-4 flex items-start justify-between gap-3">
            <div>
              <p className="text-sm text-slate-400">机器人状态</p>
              <p className="text-xl font-black">实时查看姿态与课堂设备</p>
            </div>
            <span className="rounded-full border border-cyan-400/25 px-3 py-1 text-sm font-semibold text-cyan-200">
              BM-01
            </span>
          </div>

          <div className="grid items-center gap-5 md:grid-cols-[180px_1fr]">
            <RobotGlyph live={live} />
            <div className="space-y-3">
              <StatusRow
                label="当前姿态"
                value={poseLabel(pose)}
                badge={poseOk ? "稳定" : pose === "standing" ? "稳住中" : live ? "需起身" : "未知"}
                ok={poseOk}
                warn={pose === "lying" || mode === 26}
              />
              <StatusRow
                label="剩余电量"
                value={battery == null ? "--" : `${battery}%`}
                badge={battery == null ? "—" : batteryWarn ? "偏低" : "正常"}
                ok={!batteryWarn && battery != null}
                warn={batteryWarn}
              />
              <StatusRow
                label="通信信号"
                value={live ? "DDS 已通" : serverUp ? "服务在 · 无状态" : "未连接"}
                badge={live ? "在线" : "待连接"}
                ok={live}
                warn={!live}
              />
            </div>
          </div>

          <p className="mt-4 text-xs leading-5 text-slate-400">
            Mode {mode} {state?.mode_name || ""} · IMU {fmt(accel[0])} / {fmt(accel[1])} / {fmt(accel[2])}
            {pose === "standing" ? ` · 站立 ${(standingHoldMs / 1000).toFixed(1)}s` : ""}
            {lockReason ? ` · ${lockReason}` : modulesOpen ? " · 可进课程/舞台" : ""}
          </p>
        </section>

        <section className="rounded-[28px] border border-cyan-400/20 bg-[#08202a]/80 p-5">
          <p className="text-sm text-slate-400">快速控制</p>
          <p className="text-xl font-black">点大按钮即可，适合 PAD</p>
          <div className="mt-4">
            <ActionTile
              title={live ? "已连接 · 重新连接" : connecting ? "连接中…" : "连接小布米"}
              hint="WiFi 须在 VONETS · 启动 BumiServer"
              onClick={() => void connect()}
              disabled={connecting}
              accent
            />
          </div>
          <div className="mt-3 grid grid-cols-2 gap-3">
            <ActionTile
              title="起身"
              hint="确认场地后站立"
              onClick={() => setStandOpen(true)}
              disabled={!!busy || mode === 26}
            />
            <ActionTile
              title="准备"
              hint="SWITCH → 准备模式"
              onClick={() => void send("switch", { ver: 0, hor: 0 })}
              disabled={!!busy}
            />
            <ActionTile
              title="使能"
              hint="仅失能时使用"
              onClick={() => void send("start", { ver: 0, hor: 0 })}
              disabled={!!busy}
            />
            <ActionTile
              title="挥手测试"
              hint="确认 DDS 可动"
              onClick={() => void send("swing", { ver: 0.3, hor: 0 })}
              disabled={!!busy || !live}
            />
          </div>
          <button
            type="button"
            onClick={() => void emergencyStop()}
            className="mt-4 flex min-h-16 w-full items-center justify-center rounded-[22px] bg-[#ff3d6e] text-lg font-black text-white"
          >
            紧急停止
          </button>
          {connectError && <p className="mt-3 text-sm font-medium text-rose-300">{connectError}</p>}
          {lastMsg && <p className="mt-2 text-sm text-cyan-100/80">{lastMsg}</p>}
          {busy && <p className="mt-1 text-sm text-amber-200">{busy}进行中，请勿连点</p>}
        </section>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <section className="rounded-[28px] border border-cyan-400/20 bg-[#08202a]/80 p-5">
          <p className="text-sm text-slate-400">课件目录</p>
          <h2 className="text-lg font-black">Pad：C:\course</h2>
          <p className="mt-2 text-sm leading-6 text-slate-300">
            <span className="font-semibold text-cyan-200">安装到 Pad 后</span>从{" "}
            <span className="font-semibold text-cyan-200">C:\course\第一册</span> 读课；本机开发仍用内置
            public/tqcourse，不必依赖 C 盘。
          </p>
        </section>

        <section className="rounded-[28px] border border-cyan-400/20 bg-[#08202a]/80 p-5">
          <p className="text-sm text-slate-400">WiFi · 小布米网段</p>
          <h2 className="text-lg font-black">只连 VONETS 热点</h2>
          <p className="mt-2 text-sm leading-6 text-slate-300">
            PAD 的 WLAN 选 <span className="font-semibold text-cyan-200">VONETS_2.4G_*</span>
            ，密码一般是 12345678。上网请插 4G 网卡，不要把 WiFi 切到校园网，否则控不了小布米。
          </p>
          <ul className="mt-3 space-y-1 text-sm text-slate-300">
            <li>机器人 192.168.55.102</li>
            <li>网桥 192.168.55.254</li>
            <li>本机应在 192.168.55.x（不要设成 .102）</li>
          </ul>
          <button
            type="button"
            onClick={() => setShowLogs((v) => !v)}
            className="mt-4 min-h-12 rounded-2xl border border-cyan-400/25 px-4 text-sm font-semibold text-cyan-100"
          >
            {showLogs ? "收起连接日志" : "查看连接日志"}
          </button>
          {showLogs && connectLogs.length > 0 && (
            <pre className="mt-3 max-h-40 overflow-auto rounded-2xl bg-black/40 p-3 text-[11px] leading-5 text-cyan-100/80">
              {connectLogs.join("\n")}
            </pre>
          )}
        </section>
        <ClassroomDevices />
      </div>

      <StandConfirmModal
        open={standOpen}
        busy={busy === "起身"}
        onClose={() => setStandOpen(false)}
        onConfirm={async () => {
          setStandOpen(false);
          await standUp();
        }}
      />
    </div>
  );
}

function StatusRow({
  label,
  value,
  badge,
  ok,
  warn,
}: {
  label: string;
  value: string;
  badge: string;
  ok?: boolean;
  warn?: boolean;
}) {
  return (
    <div className="flex items-center justify-between gap-3 rounded-2xl border border-cyan-400/10 bg-black/20 px-4 py-3">
      <div>
        <div className="text-xs text-slate-400">{label}</div>
        <div className="text-lg font-black">{value}</div>
      </div>
      <span
        className={`text-sm font-semibold ${
          ok ? "text-emerald-300" : warn ? "text-rose-300" : "text-slate-400"
        }`}
      >
        {badge}
      </span>
    </div>
  );
}

function ActionTile({
  title,
  hint,
  onClick,
  disabled,
  accent,
}: {
  title: string;
  hint: string;
  onClick: () => void;
  disabled?: boolean;
  accent?: boolean;
}) {
  return (
    <button
      type="button"
      disabled={disabled}
      onClick={onClick}
      className={`min-h-24 rounded-[22px] border px-3 py-3 text-left disabled:opacity-40 ${
        accent
          ? "border-cyan-300/50 bg-cyan-400/12 shadow-[0_0_24px_rgba(0,229,255,0.12)]"
          : "border-cyan-400/15 bg-black/20"
      }`}
    >
      <div className="text-lg font-black">{title}</div>
      <div className="mt-1 text-xs text-slate-400">{hint}</div>
    </button>
  );
}

function RobotGlyph({ live }: { live: boolean }) {
  return (
    <div className="relative mx-auto h-40 w-40">
      <div
        className={`absolute inset-4 rounded-full blur-2xl ${live ? "bg-cyan-400/25" : "bg-slate-500/10"}`}
      />
      <svg viewBox="0 0 160 160" className="relative h-full w-full">
        <ellipse cx="80" cy="142" rx="38" ry="8" fill="rgba(0,229,255,0.12)" />
        <rect
          x="48"
          y="58"
          width="64"
          height="58"
          rx="16"
          fill="none"
          stroke={live ? "#00e5ff" : "#4b6b73"}
          strokeWidth="3"
        />
        <rect
          x="58"
          y="22"
          width="44"
          height="36"
          rx="14"
          fill="none"
          stroke={live ? "#00e5ff" : "#4b6b73"}
          strokeWidth="3"
        />
        <circle cx="70" cy="38" r="4" fill={live ? "#7cffb2" : "#64748b"} />
        <circle cx="90" cy="38" r="4" fill={live ? "#7cffb2" : "#64748b"} />
        <circle cx="80" cy="84" r="7" fill="none" stroke={live ? "#00e5ff" : "#4b6b73"} strokeWidth="2" />
        <path d="M48 72 H34 M112 72 H126" stroke={live ? "#00e5ff" : "#4b6b73"} strokeWidth="3" strokeLinecap="round" />
        <path d="M62 116 L56 138 M98 116 L104 138" stroke={live ? "#00e5ff" : "#4b6b73"} strokeWidth="3" strokeLinecap="round" />
      </svg>
    </div>
  );
}
