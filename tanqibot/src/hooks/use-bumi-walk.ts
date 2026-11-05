"use client";

import { useCallback, useRef, type PointerEvent } from "react";
import type { WalkStep } from "@/data/courseTypes";
import { bumiCmd, bumiJog } from "@/lib/bumi";

const DEFAULT_SPEED = 0.4;
const WALK_MS = 1500;
const WALK_FALLBACK_MS = 450;

export const WALK_LABEL: Record<WalkStep, string> = {
  forward: "向前",
  back: "向后",
  left: "左转",
  right: "右转",
};

interface UseBumiWalkOptions {
  speed?: number;
  onLabel?: (label: string) => void;
  /** When true, refuse to walk. */
  isLinkDown?: () => boolean;
  onLinkDown?: (msg: string) => void;
  onLinkUp?: () => void;
}

export function useBumiWalk(opts: UseBumiWalkOptions = {}) {
  const speed = opts.speed ?? DEFAULT_SPEED;
  const walkTimer = useRef<number | null>(null);
  const walkGen = useRef(0);
  const walkHeld = useRef(false);
  const jogOk = useRef<boolean | null>(null);
  const optsRef = useRef(opts);
  optsRef.current = opts;

  const motion = useCallback(
    (dir: WalkStep) => {
      const s = speed;
      if (dir === "forward") return { ver: s, hor: 0 };
      if (dir === "back") return { ver: -s, hor: 0 };
      if (dir === "left") return { ver: 0, hor: s };
      return { ver: 0, hor: -s };
    },
    [speed]
  );

  const clearWalkTimer = useCallback(() => {
    if (walkTimer.current) {
      window.clearInterval(walkTimer.current);
      walkTimer.current = null;
    }
  }, []);

  const haltWalk = useCallback(
    (label = "停下") => {
      walkGen.current += 1;
      walkHeld.current = false;
      clearWalkTimer();
      optsRef.current.onLabel?.(label);
      if (jogOk.current === false) {
        void bumiCmd("default", { ver: 0, hor: 0 }).catch(() => {});
        return;
      }
      void bumiJog({ stop: true })
        .then((r) => {
          if (r.unsupported) {
            jogOk.current = false;
            void bumiCmd("default", { ver: 0, hor: 0 }).catch(() => {});
          }
        })
        .catch(() => {
          void bumiCmd("default", { ver: 0, hor: 0 }).catch(() => {});
        });
    },
    [clearWalkTimer]
  );

  const beginWalk = useCallback(
    (dir: WalkStep) => {
      if (optsRef.current.isLinkDown?.()) {
        optsRef.current.onLabel?.("链路断开，无法行走");
        return;
      }
      const gen = ++walkGen.current;
      clearWalkTimer();
      const m = motion(dir);
      const name = WALK_LABEL[dir];
      optsRef.current.onLabel?.(`${name} · 按住`);

      const fallback = () => {
        if (walkGen.current !== gen) return;
        jogOk.current = false;
        optsRef.current.onLabel?.(`${name} · 兼容模式`);
        let busy = false;
        const pulse = () => {
          if (walkGen.current !== gen || !walkHeld.current || busy) return;
          busy = true;
          void bumiCmd("walk", { ver: m.ver, hor: m.hor })
            .catch((e) => {
              if (walkGen.current === gen) {
                const msg = e instanceof Error ? e.message : "走路失败";
                optsRef.current.onLabel?.(msg);
                if ((e as { dds_unmatched?: boolean })?.dds_unmatched) {
                  optsRef.current.onLinkDown?.(msg);
                  walkGen.current += 1;
                  clearWalkTimer();
                }
              }
            })
            .finally(() => {
              busy = false;
            });
        };
        pulse();
        walkTimer.current = window.setInterval(pulse, WALK_FALLBACK_MS);
      };

      if (jogOk.current === false) {
        fallback();
        return;
      }
      void bumiJog({ ver: m.ver, hor: m.hor })
        .then((r) => {
          if (walkGen.current !== gen) {
            if (!r.unsupported) void bumiJog({ stop: true }).catch(() => {});
            return;
          }
          if (r.unsupported) {
            fallback();
            return;
          }
          if (r.dds_unmatched) {
            optsRef.current.onLinkDown?.(r.error || "链路断开");
            return;
          }
          if (!r.ok) optsRef.current.onLabel?.(r.error || "走路失败");
          else {
            jogOk.current = true;
            optsRef.current.onLinkUp?.();
          }
        })
        .catch(() => {
          if (walkGen.current === gen) fallback();
        });
    },
    [clearWalkTimer, motion]
  );

  const stepWalk = useCallback(
    (dir: WalkStep | "stop") => {
      if (dir === "stop") {
        haltWalk();
        return;
      }
      beginWalk(dir);
      const gen = walkGen.current;
      window.setTimeout(() => {
        if (walkGen.current === gen && !walkHeld.current) haltWalk(WALK_LABEL[dir]);
      }, WALK_MS);
    },
    [beginWalk, haltWalk]
  );

  const releaseWalk = useCallback(() => {
    // pointerup + lostpointercapture both fire on release; only halt once
    if (!walkHeld.current) return;
    walkHeld.current = false;
    haltWalk();
  }, [haltWalk]);

  const bindWalkPointer = useCallback(
    (dir: WalkStep) => ({
      onContextMenu: (e: { preventDefault: () => void }) => e.preventDefault(),
      onPointerDown: (e: PointerEvent<HTMLButtonElement>) => {
        e.preventDefault();
        walkHeld.current = true;
        try {
          e.currentTarget.setPointerCapture(e.pointerId);
        } catch {
          /* ignore */
        }
        beginWalk(dir);
      },
      onPointerUp: releaseWalk,
      onPointerCancel: releaseWalk,
      onLostPointerCapture: releaseWalk,
    }),
    [beginWalk, releaseWalk]
  );

  const markJogUnsupported = useCallback(() => {
    jogOk.current = false;
  }, []);

  const resetJogProbe = useCallback(() => {
    jogOk.current = null;
  }, []);

  return {
    beginWalk,
    haltWalk,
    stepWalk,
    bindWalkPointer,
    walkHeld,
    walkGen,
    markJogUnsupported,
    resetJogProbe,
  };
}
