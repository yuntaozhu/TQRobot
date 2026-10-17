"use client";

import { DreamPrinter } from "@/components/DreamPrinter";

export default function DreamPage() {
  return (
    <div className="mx-auto max-w-6xl">
      <h1 className="text-4xl font-black text-[#1a4d45]">画画时间</h1>
      <div className="mt-5">
        <DreamPrinter />
      </div>
    </div>
  );
}
