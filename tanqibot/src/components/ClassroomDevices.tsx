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
      <section className="rounded-[28px] border border-cyan-400/20 bg-[#08202a]/80 p-5">
        <h2 className="text-lg font-black">蓝牙打印机</h2>
        <p className="mt-2 text-sm text-slate-400">正在读取本机配置…</p>
      </section>
    );
  }

  const printerReady = Boolean(cfg.printer.port);

  return (
    <section className="rounded-[28px] border border-cyan-400/20 bg-[#08202a]/80 p-5">
      <p className="text-sm text-slate-400">蓝牙 · GP-1326D</p>
      <h2 className="text-lg font-black">{printerReady ? cfg.printer.port : "未选择 COM"}</h2>
      <p className="mt-1 text-sm text-slate-300">
        Windows 蓝牙配对（PIN 0000 或 1234），再选 COM。WiFi 不要切到打印机热点。
      </p>

      <label className="mt-4 block text-xs text-slate-400">串口</label>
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
          className="min-h-12 rounded-2xl border border-cyan-400/25 px-4 text-sm font-semibold"
        >
          刷新
        </button>
      </div>

      <button
        type="button"
        disabled={!!busy || !printerReady}
        onClick={() => void onTest()}
        className="mt-3 min-h-12 w-full rounded-2xl bg-cyan-400 text-base font-black text-[#042028] disabled:opacity-40"
      >
        {busy === "test" ? "正在发送…" : "打印测试页"}
      </button>

      <button
        type="button"
        onClick={() => setAdvanced((v) => !v)}
        className="mt-3 text-sm font-semibold text-cyan-200/80"
      >
        {advanced ? "收起高级设置" : "波特率 / 语言等高级设置"}
      </button>

      {advanced && (
        <div className="mt-3 space-y-3">
          <div className="grid grid-cols-2 gap-2">
            <label className="text-xs text-slate-400">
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
            <label className="text-xs text-slate-400">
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
          <label className="block text-xs text-slate-400">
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
          <label className="flex items-center gap-2 text-sm text-slate-200">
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

      {msg && <p className="mt-3 text-sm text-cyan-100">{msg}</p>}
    </section>
  );
}
