"use client";

import { useCallback, useEffect, useState } from "react";
import {
  listPrinterPorts,
  loadClassroom,
  printerTest,
  saveClassroom,
} from "@/lib/classroom";
import type { ClassroomConfig, ClassroomPatch, PrinterPort } from "@/lib/electron";

export function ClassroomDevices() {
  const [cfg, setCfg] = useState<ClassroomConfig | null>(null);
  const [ports, setPorts] = useState<PrinterPort[]>([]);
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState("");
  const [advanced, setAdvanced] = useState(false);

  const refresh = useCallback(async () => {
    const next = await loadClassroom();
    setCfg(next);
    try {
      setPorts(await listPrinterPorts());
    } catch (e) {
      setPorts([]);
      setMsg(e instanceof Error ? e.message : String(e));
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  async function patch(partial: ClassroomPatch) {
    const next = await saveClassroom(partial);
    setCfg(next);
    return next;
  }

  async function onTest() {
    setBusy("test");
    setMsg("");
    try {
      const r = await printerTest();
      setMsg(`测试页已发到 ${r.port || cfg?.printer.port}（${r.bytes} 字节）。应打出「探奇小布米 造梦打印」。`);
    } catch (e) {
      setMsg(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy("");
    }
  }

  if (!cfg) {
    return (
      <section className="rounded-3xl bg-white p-4">
        <h2 className="text-lg font-black text-[#1a4d45]">蓝牙打印机</h2>
        <p className="mt-2 text-sm text-[#6d7a74]">正在读取本机配置…</p>
      </section>
    );
  }

  const printerReady = Boolean(cfg.printer.port);

  return (
    <section className="rounded-3xl bg-white p-4 text-[#1a4d45]">
      <p className="text-sm font-bold text-[#6d7a74]">蓝牙打印机</p>
      <h2 className="text-lg font-black">{printerReady ? cfg.printer.port : "未选择"}</h2>
      <p className="mt-1 text-sm text-[#6d7a74]">先在系统里配对蓝牙打印机，再选端口。</p>

      <label className="mt-4 block text-xs font-bold text-[#6d7a74]">串口</label>
      <div className="mt-1 flex gap-2">
        <select
          className="min-h-12 min-w-0 flex-1 rounded-2xl px-3 text-base"
          value={cfg.printer.port}
          onChange={(e) => void patch({ printer: { port: e.target.value } })}
        >
          <option value="">请选择 COM</option>
          {cfg.printer.port && !ports.some((p) => p.path === cfg.printer.port) && (
            <option value={cfg.printer.port}>{cfg.printer.port}（已保存）</option>
          )}
          {ports.map((p) => (
            <option key={p.path} value={p.path}>
              {p.label}
            </option>
          ))}
        </select>
        <button
          type="button"
          onClick={() => void refresh()}
          className="min-h-12 rounded-2xl border border-[#1a4d45]/15 px-4 text-sm font-semibold"
        >
          刷新
        </button>
      </div>

      <button
        type="button"
        disabled={!!busy || !printerReady}
        onClick={() => void onTest()}
        className="mt-3 min-h-12 w-full rounded-2xl bg-[#1a4d45] text-base font-black text-white disabled:opacity-40"
      >
        {busy === "test" ? "正在发送…" : "打印测试页"}
      </button>

      <button
        type="button"
        onClick={() => setAdvanced((v) => !v)}
        className="mt-3 text-sm font-semibold text-[#1a4d45]"
      >
        {advanced ? "收起高级设置" : "波特率 / 语言等高级设置"}
      </button>

      {advanced && (
        <div className="mt-3 space-y-3">
          <div className="grid grid-cols-2 gap-2">
            <label className="text-xs font-bold text-[#6d7a74]">
              波特率
              <select
                className="mt-1 min-h-11 w-full rounded-2xl px-2 text-sm"
                value={cfg.printer.baud}
                onChange={(e) => void patch({ printer: { baud: Number(e.target.value) } })}
              >
                <option value={9600}>9600</option>
                <option value={115200}>115200</option>
              </select>
            </label>
            <label className="text-xs font-bold text-[#6d7a74]">
              浓度
              <input
                type="number"
                min={1}
                max={15}
                className="mt-1 min-h-11 w-full rounded-2xl px-2 text-sm"
                value={cfg.printer.density}
                onChange={(e) => void patch({ printer: { density: Number(e.target.value) || 8 } })}
              />
            </label>
          </div>
          <label className="block text-xs font-bold text-[#6d7a74]">
            打印语言
            <select
              className="mt-1 min-h-11 w-full rounded-2xl px-2 text-sm"
              value={cfg.printer.language === "tspl" ? "tspl" : "escpos"}
              onChange={(e) => void patch({ printer: { language: e.target.value === "tspl" ? "tspl" : "escpos" } })}
            >
              <option value="escpos">ESC/POS 热敏小票（蓝牙推荐）</option>
              <option value="tspl">TSPL 标签指令</option>
            </select>
          </label>
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              className="h-5 w-5"
              checked={cfg.printer.continuous !== false}
              onChange={(e) => void patch({ printer: { continuous: e.target.checked } })}
            />
            连续纸（仅 TSPL 找缝时用）
          </label>
        </div>
      )}

      {msg && <p className="mt-3 text-sm">{msg}</p>}
    </section>
  );
}
