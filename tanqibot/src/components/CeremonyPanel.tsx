"use client";

import { useCallback, useEffect, useState } from "react";
import { ActivityHub } from "@/components/activity/ActivityHub";
import { ActivityRunner } from "@/components/activity/ActivityRunner";
import { ActivitySoundCheck } from "@/components/activity/ActivitySoundCheck";
import { useRobot } from "@/components/RobotProvider";
import {
  loadCeremonyConfig,
  loadStationsCatalog,
  type CeremonyConfig,
  type StationCard,
  type StationsCatalog,
} from "@/lib/ceremony";

type View = "hub" | "soundcheck" | "runner";

export function CeremonyPanel() {
  const { serverUp, state, connecting, connect } = useRobot();
  const [catalog, setCatalog] = useState<StationsCatalog | null>(null);
  const [loadErr, setLoadErr] = useState("");
  const [view, setView] = useState<View>("hub");
  const [station, setStation] = useState<StationCard | null>(null);
  const [cfg, setCfg] = useState<CeremonyConfig | null>(null);
  const mode = state?.mode ?? -1;
  const connected = Boolean(
    state?.connected || (mode >= 0 && (state?.frames ?? 0) > 0)
  );
  const live = serverUp && connected;

  useEffect(() => {
    let stop = false;
    void loadStationsCatalog()
      .then((c) => {
        if (!stop) {
          setCatalog(c);
          setLoadErr("");
        }
      })
      .catch((e) => {
        if (!stop) setLoadErr(e instanceof Error ? e.message : String(e));
      });
    return () => {
      stop = true;
    };
  }, []);

  const openStation = useCallback(async (card: StationCard) => {
    setStation(card);
    try {
      const loaded = await loadCeremonyConfig(card.config);
      setCfg(loaded);
      if (loaded.sound_check?.enabled) {
        setView("soundcheck");
      } else {
        setView("runner");
      }
    } catch (e) {
      setLoadErr(e instanceof Error ? e.message : String(e));
      setView("hub");
    }
  }, []);

  const backHub = () => {
    setView("hub");
    setStation(null);
    setCfg(null);
  };

  const gotoNextStation = async () => {
    if (!catalog || !cfg?.next_station) {
      backHub();
      return;
    }
    const next = catalog.stations.find((s) => s.id === cfg.next_station);
    if (!next) {
      backHub();
      return;
    }
    await openStation(next);
  };

  if (loadErr && !catalog) {
    return (
      <div className="mx-auto max-w-xl p-6">
        <p className="rounded-2xl bg-[#fdeaea] px-4 py-3 text-sm font-bold text-[#b54747]">
          {loadErr}
        </p>
      </div>
    );
  }

  if (!catalog) {
    return (
      <div className="flex h-full items-center justify-center text-base font-bold text-[#6d7a74]">
        加载节目…
      </div>
    );
  }

  if (view === "soundcheck" && cfg && station) {
    return (
      <ActivitySoundCheck
        title={cfg.title}
        sound={cfg.sound_check || {}}
        onBack={backHub}
        onReady={() => setView("runner")}
        onFail={() => {
          /* tips shown inside sound-check */
        }}
      />
    );
  }

  if (view === "runner" && cfg) {
    return (
      <ActivityRunner
        cfg={cfg}
        onExit={backHub}
        onGotoNextStation={() => void gotoNextStation()}
      />
    );
  }

  return (
    <div className="flex h-full min-h-0 flex-col">
      {loadErr && (
        <p className="mb-2 shrink-0 rounded-2xl bg-[#fdeaea] px-4 py-2 text-sm font-bold text-[#b54747]">
          {loadErr}
        </p>
      )}
      {!live && (
        <button
          type="button"
          disabled={connecting}
          onClick={() => void connect()}
          className="mb-2 shrink-0 self-start rounded-full bg-[#1a4d45] px-5 py-2 text-sm font-black text-white disabled:opacity-60"
        >
          {connecting ? "连接中…" : "连接小布米"}
        </button>
      )}
      <ActivityHub
        catalog={catalog}
        battery={state?.battery}
        live={live}
        onSelect={(card) => void openStation(card)}
      />
    </div>
  );
}
