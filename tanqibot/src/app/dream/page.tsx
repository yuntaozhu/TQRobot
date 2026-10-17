"use client";

import { DreamPrinter } from "@/components/DreamPrinter";

export default function DreamPage() {
  return (
    <div className="mx-auto flex h-full min-h-0 w-full max-w-6xl flex-col overflow-hidden">
      <h1 className="shrink-0 text-3xl font-black text-[#1a4d45]">画画时间</h1>
      <div className="mt-3 min-h-0 flex-1">
        <DreamPrinter />
      </div>
    </div>
  );
}
