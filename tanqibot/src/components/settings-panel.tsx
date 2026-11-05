"use client";

import { useEffect, useState } from "react";
import { ClassroomDevices } from "@/components/ClassroomDevices";
import { useRobot } from "@/components/RobotProvider";
import { loadClassroom, saveClassroom } from "@/lib/classroom";

type CmdPack = "z0x" | "hy0" | "x0z";

const PACK_OPTIONS: { id: CmdPack; label: string; hint: string }[] = [
  { id: "hy0", label: "hy0 推荐", hint: "[转向, 前进, 0]" },
  { id: "z0x", label: "z0x 转向", hint: "[转向, 0, 前进]" },
  { id: "x0z", label: "x0z SDK", hint: "[前进, 0, 转向]" },
];

function isCmdPack(v: unknown): v is CmdPack {
  return v === "z0x" || v === "hy0" || v === "x0z";
}

export function SettingsPanel({ onClose }: { onClose: () => void }) {
  const { connecting, connect, send, busy, connectLogs, connectError, lastMsg } = useRobot();
  const [showLogs, setShowLogs] = useState(false);
  const [courseRoot, setCourseRoot] = useState("C:\\course");
  const [cmdPack, setCmdPack] = useState<CmdPack>("hy0");
  const [packBusy, setPackBusy] = useState(false);

  useEffect(() => {
    let stop = false;
    void window.tanqi?.courseInfo?.().then((info) => {
      if (!stop && info?.root) setCourseRoot(info.root);
    });
    void loadClassroom().then((cfg) => {
      if (stop) return;
      if (isCmdPack(cfg.bumiCmdPack)) setCmdPack(cfg.bumiCmdPack);
    });
    return () => {
      stop = true;
    };
  }, []);

  async function applyPack(next: CmdPack) {
    if (next === cmdPack || packBusy || connecting) return;
    setPackBusy(true);
    try {
      await saveClassroom({ bumiCmdPack: next });
      setCmdPack(next);
      await connect({ restart: true });
    } catch (e) {
      /* connect/save errors surface via connectError / lastMsg */
      console.error(e);
    } finally {
      setPackBusy(false);
    }
  }

  return (
    <div className="fixed inset-0 z-[60] flex justify-end bg-[#1a4d45]/30">
      <button type="button" className="min-w-0 flex-1" aria-label="关闭设置" onClick={onClose} />
      <aside className="h-full w-full max-w-md overflow-y-auto bg-[#f7f8f3] p-5 shadow-2xl">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-2xl font-black text-[#1a4d45]">设置</h2>
          <button
            type="button"
            onClick={onClose}
            className="min-h-12 rounded-full bg-white px-4 text-sm font-black text-[#1a4d45]"
          >
            关闭
          </button>
        </div>

        <section className="rounded-3xl bg-white p-4">
          <p className="text-sm font-bold text-[#6d7a74]">小布米</p>
          <div className="mt-3 grid grid-cols-2 gap-2">
            <button
              type="button"
              disabled={connecting}
              onClick={() => void connect()}
              className="min-h-12 rounded-2xl bg-[#1a4d45] text-sm font-black text-white disabled:opacity-40"
            >
              {connecting ? "连接中…" : "重新连接"}
            </button>
            <button
              type="button"
              disabled={!!busy}
              onClick={() => void send("start", { ver: 0, hor: 0 })}
              className="min-h-12 rounded-2xl bg-[#d7efe4] text-sm font-black text-[#1a4d45] disabled:opacity-40"
            >
              使能
            </button>
          </div>

          <p className="mt-4 text-sm font-bold text-[#6d7a74]">行走轴模式</p>
          <p className="mt-1 text-xs leading-5 text-[#6d7a74]">
            前进无效或方向错乱时切换。课堂机优先试 hy0。切换会重启 BumiServer。当前：{cmdPack}
          </p>
          <div className="mt-3 grid grid-cols-1 gap-2">
            {PACK_OPTIONS.map((opt) => (
              <button
                key={opt.id}
                type="button"
                disabled={packBusy || connecting}
                onClick={() => void applyPack(opt.id)}
                className={`min-h-12 rounded-2xl px-3 text-left text-sm font-black disabled:opacity-40 ${
                  cmdPack === opt.id ? "bg-[#1a4d45] text-white" : "bg-[#e8f4ff] text-[#1a4d45]"
                }`}
              >
                {opt.label}
                <span className={`ml-2 text-xs font-bold ${cmdPack === opt.id ? "text-white/70" : "text-[#6d7a74]"}`}>
                  {opt.hint}
                </span>
              </button>
            ))}
          </div>

          <p className="mt-4 text-sm font-bold text-[#6d7a74]">下课收纳</p>
          <p className="mt-1 text-xs leading-5 text-[#6d7a74]">
            首页「收纳」= 躺下。也可在此：躺下 → 失能 → 扶稳坐地 → 长按电池关机。
          </p>
          <div className="mt-3 grid grid-cols-2 gap-2">
            <button
              type="button"
              disabled={!!busy}
              onClick={() => void send("standtofall", { ver: 0, hor: 0 })}
              className="min-h-12 rounded-2xl bg-[#fff3e0] text-sm font-black text-[#8a4b12] disabled:opacity-40"
            >
              躺下/收纳
            </button>
            <button
              type="button"
              disabled={!!busy}
              onClick={() => void send("start", { ver: 0, hor: 0 })}
              className="min-h-12 rounded-2xl bg-[#fde8e8] text-sm font-black text-[#b54747] disabled:opacity-40"
              title="已使能时再点会失能；须先扶稳"
            >
              失能
            </button>
          </div>
          {connectError && <p className="mt-2 text-sm text-[#b54747]">{connectError}</p>}
          {lastMsg && <p className="mt-2 text-sm text-[#1a4d45]">{lastMsg}</p>}
        </section>

        <div className="mt-4">
          <ClassroomDevices />
        </div>

        <section className="mt-4 rounded-3xl bg-white p-4 text-sm leading-6 text-[#1a4d45]">
          <p className="font-black">课件目录</p>
          <p className="mt-1 text-[#6d7a74]">
            安装到 Pad 后从 {courseRoot} 读课。本机开发用内置课件。
          </p>
          <p className="mt-3 font-black">WiFi</p>
          <p className="mt-1 text-[#6d7a74]">
            平板无线网络选 VONETS_2.4G_*，密码一般是 12345678。不要切到校园网。机器人 192.168.55.102，本机应在
            192.168.55.x。
          </p>
          <button
            type="button"
            onClick={() => setShowLogs((v) => !v)}
            className="mt-3 min-h-11 rounded-2xl border border-[#1a4d45]/15 px-4 text-sm font-bold"
          >
            {showLogs ? "收起连接日志" : "查看连接日志"}
          </button>
          {showLogs && (
            <pre className="mt-3 max-h-40 overflow-auto rounded-2xl bg-[#f7f8f3] p-3 text-[11px] leading-5 text-[#1a4d45]">
              {connectLogs.length ? connectLogs.join("\n") : "暂无日志"}
            </pre>
          )}
        </section>
      </aside>
    </div>
  );
}
