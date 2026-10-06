"use client";

import { DreamPrinter } from "@/components/DreamPrinter";

export default function DreamPage() {
  return (
    <div className="mx-auto max-w-4xl">
      <p className="text-sm text-slate-400">造梦打印机</p>
      <h1 className="text-3xl font-black">想画就说出来</h1>
      <p className="mt-2 text-sm text-slate-300">
        和小探宝说话或打字，说「画出来」就出线稿。打印走本机蓝牙，不弹系统打印框。
      </p>
      <div className="mt-5">
        <DreamPrinter />
      </div>
    </div>
  );
}
