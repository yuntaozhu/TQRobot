"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Printer } from "lucide-react";
import { StandConfirmModal } from "@/components/StandConfirmModal";
import { WalkPad } from "@/components/walk-pad";
import { useRobot } from "@/components/RobotProvider";
import { useShellUi } from "@/components/shell-ui-context";
import { loadClassroom } from "@/lib/classroom";
import { poseLabel } from "@/lib/pose";

const STOW_CHECKS = [
  "地面平坦、不打滑，周围约 3 米无杂物无人",
  "收纳会让小布米躺下，请站在安全距离外",
  "完成后扶稳坐地，再长按电池键关机",
];

export function ConfigDashboard() {
  const { serverUp, state, pose, standingHoldMs, busy, send, standUp } = useRobot();
  const { setSettingsOpen } = useShellUi();
  const [standOpen, setStandOpen] = useState(false);
  const [stowOpen, setStowOpen] = useState(false);
  const [printerPort, setPrinterPort] = useState("");
  const [walkHint, setWalkHint] = useState("");
  const mode = state?.mode ?? -1;
  const connected = Boolean(state?.connected || (mode >= 0 && (state?.frames ?? 0) > 0));
  const live = serverUp && connected;
  const battery = state?.battery;
  const standing = pose === "standing" && standingHoldMs >= 1500;
  const walkDisabled = !live || !!busy || mode === 26;

  useEffect(() => {
    let stop = false;
    void loadClassroom().then((cfg) => {
      if (!stop) setPrinterPort(cfg?.printer.port || "");
    });
    return () => {
      stop = true;
    };
  }, []);

  return (
    <div className="mx-auto flex h-full min-h-0 w-full max-w-6xl flex-col overflow-hidden">
      <h2 className="shrink-0 text-3xl font-black text-[#1a4d45]">准备上课</h2>
      {!live && (
        <p className="mt-1 shrink-0 text-sm font-bold text-[#6d7a74]">先点右上角「未连接」，连上小布米。</p>
      )}
      {live && (
        <p className="mt-1 shrink-0 text-sm font-bold text-[#6d7a74]">
          位置不对时用下方十字键微调，不必再开松延手机遥控。
        </p>
      )}

      <div className="mt-3 grid min-h-0 flex-1 items-center gap-4 overflow-y-auto lg:grid-cols-[1.1fr_0.9fr]">
        <img
          src="/images/bumi.png"
          alt="小布米"
          className="mx-auto h-full max-h-[42vh] min-h-0 w-full object-contain lg:max-h-full"
        />

        <div className="pb-2">
          <div className="flex flex-wrap items-center gap-3">
            <h3 className="text-3xl font-black">小布米</h3>
            <span className="rounded-full bg-white px-3 py-1 text-sm font-black">
              {battery == null ? "--" : `${battery}%`}
            </span>
            <span className="rounded-full bg-[#d7efe4] px-3 py-1 text-sm font-black">
              {live ? poseLabel(pose) : "未连接"}
            </span>
          </div>

          <div className="mt-5 grid grid-cols-3 gap-3">
            <ActionButton title="起身" disabled={!!busy || mode === 26} onClick={() => setStandOpen(true)} />
            <ActionButton
              title="收纳"
              disabled={!!busy || !live}
              onClick={() => setStowOpen(true)}
            />
            <ActionButton
              title="挥手"
              disabled={!!busy || !live}
              onClick={() => void send("swing", { ver: 0.3, hor: 0 })}
            />
          </div>

          <div className="mt-4 rounded-3xl bg-[#eef6f2] p-4">
            <p className="text-sm font-black text-[#1a4d45]">挪位置</p>
            <WalkPad className="mt-2" disabled={walkDisabled} onLabel={setWalkHint} />
            {walkHint ? <p className="mt-2 text-center text-xs font-bold text-[#1a4d45]">{walkHint}</p> : null}
            {live && !standing ? (
              <p className="mt-2 text-center text-xs font-bold text-[#6d7a74]">建议先起身站稳再走。</p>
            ) : null}
          </div>

          <button
            type="button"
            onClick={() => setSettingsOpen(true)}
            className="mt-4 flex min-h-14 w-full items-center justify-between rounded-3xl bg-white px-5 text-left font-black"
          >
            <span className="flex items-center gap-2">
              <Printer size={18} />
              打印机
            </span>
            <span className="text-sm font-bold text-[#6d7a74]">{printerPort ? "已连接 >" : "去设置 >"}</span>
          </button>

          <div className="mt-4 grid grid-cols-2 gap-3">
            <Link
              href="/courses/"
              className="flex min-h-16 items-center justify-center rounded-full bg-[#1a4d45] text-xl font-black text-white"
            >
              去选课
            </Link>
            <Link
              href="/ceremony/"
              className="flex min-h-16 items-center justify-center rounded-full bg-[#d7efe4] text-xl font-black text-[#1a4d45]"
            >
              科技节
            </Link>
          </div>
          {standing ? null : live ? (
            <p className="mt-3 text-sm font-bold text-[#6d7a74]">站稳后再去上课和迎宾，动作会更稳。</p>
          ) : null}
        </div>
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

      <StandConfirmModal
        open={stowOpen}
        busy={busy === "收纳"}
        title="收纳前安全确认"
        subtitle="收纳会让小布米躺下。完成后请扶稳坐地，再长按电池关机。"
        checks={STOW_CHECKS}
        confirmLabel="确认收纳"
        busyLabel="收纳中…"
        checkboxLabel="我已确认场地空旷，允许发送收纳（躺下）指令"
        onClose={() => setStowOpen(false)}
        onConfirm={async () => {
          setStowOpen(false);
          await send("standtofall", { ver: 0, hor: 0 });
        }}
      />
    </div>
  );
}

function ActionButton({
  title,
  onClick,
  disabled,
}: {
  title: string;
  onClick: () => void;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      disabled={disabled}
      onClick={onClick}
      className="min-h-16 rounded-3xl bg-white text-lg font-black text-[#1a4d45] shadow-sm disabled:opacity-40"
    >
      {title}
    </button>
  );
}
