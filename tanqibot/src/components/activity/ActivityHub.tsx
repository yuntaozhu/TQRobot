"use client";

import type { StationCard, StationsCatalog } from "@/lib/ceremony";

interface ActivityHubProps {
  catalog: StationsCatalog;
  battery?: number | null;
  live: boolean;
  onSelect: (station: StationCard) => void;
}

export function ActivityHub({ catalog, battery, live, onSelect }: ActivityHubProps) {
  return (
    <div className="mx-auto flex h-full min-h-0 w-full max-w-5xl flex-col overflow-hidden px-1">
      <div className="shrink-0 pt-2">
        <h1 className="text-4xl font-black tracking-tight text-[#1a4d45]">{catalog.title}</h1>
        <p className="mt-3 flex items-center gap-2 text-base font-bold text-[#1a4d45]">
          <span className={`inline-block h-3 w-3 rounded-full ${live ? "bg-[#2f9e6e]" : "bg-[#c9d0cb]"}`} />
          {live
            ? `小布米准备好了${battery != null ? ` · 电量 ${battery}%` : ""}`
            : "小布米未连接 · 先点右上角连接"}
        </p>
        <div className="mt-5 border-t border-[#1a4d45]/15 pt-4">
          <p className="text-lg font-black text-[#1a4d45]">{catalog.summary || "请选择节目"}</p>
        </div>
      </div>

      <div className="mt-6 grid min-h-0 flex-1 gap-4 overflow-y-auto pb-4 sm:grid-cols-2 lg:grid-cols-3">
        {catalog.stations.map((station) => (
          <button
            key={station.id}
            type="button"
            onClick={() => onSelect(station)}
            className="group relative flex min-h-[220px] flex-col overflow-hidden rounded-[28px] border border-[#1a4d45]/10 bg-white p-5 text-left shadow-sm transition hover:-translate-y-0.5 hover:shadow-md active:scale-[0.99]"
          >
            <StationArt icon={station.icon} />
            <div className="mt-auto">
              <p className="text-2xl font-black text-[#1a4d45]">{station.title}</p>
              <p className="mt-1 text-sm font-bold text-[#6d7a74]">
                {station.duration_label || ""}
                {station.blurb ? ` · ${station.blurb}` : ""}
              </p>
            </div>
            <span className="absolute bottom-5 right-5 flex h-11 w-11 items-center justify-center rounded-full bg-[#1a4d45] text-xl font-black text-white">
              →
            </span>
          </button>
        ))}
      </div>
    </div>
  );
}

function StationArt({ icon }: { icon?: string }) {
  if (icon === "drone") {
    return (
      <div className="mb-4 flex h-28 items-center justify-center rounded-2xl bg-[#eef6f2]">
        <svg viewBox="0 0 120 80" className="h-20 w-28 text-[#1a4d45]" fill="none" stroke="currentColor" strokeWidth="2.5">
          <circle cx="60" cy="36" r="10" />
          <path d="M30 36h20M70 36h20M60 46v12" />
          <path d="M40 28l-8-10M80 28l8-10" strokeDasharray="4 3" />
          <path d="M20 66c20-10 60-10 80 0" opacity="0.35" />
        </svg>
      </div>
    );
  }
  if (icon === "lego") {
    return (
      <div className="mb-4 flex h-28 items-center justify-center rounded-2xl bg-[#eef6f2]">
        <svg viewBox="0 0 120 80" className="h-20 w-28 text-[#1a4d45]" fill="none" stroke="currentColor" strokeWidth="2.5">
          <rect x="28" y="34" width="64" height="28" rx="4" />
          <circle cx="44" cy="48" r="7" />
          <circle cx="76" cy="48" r="7" />
          <path d="M40 34v-8h12v8M68 34v-8h12v8" />
          <path d="M20 70h80" opacity="0.35" />
        </svg>
      </div>
    );
  }
  return (
    <div className="mb-4 flex h-28 items-center justify-center rounded-2xl bg-[#eef6f2]">
      <svg viewBox="0 0 120 80" className="h-20 w-28 text-[#1a4d45]" fill="none" stroke="currentColor" strokeWidth="2.5">
        <path d="M18 70V18c18 8 18 8 42 0v52" />
        <path d="M102 70V18c-18 8-18 8-42 0v52" />
        <circle cx="60" cy="48" r="8" />
        <path d="M60 56v10" />
        <path d="M36 12l8 8M84 12l-8 8" opacity="0.5" />
      </svg>
    </div>
  );
}
