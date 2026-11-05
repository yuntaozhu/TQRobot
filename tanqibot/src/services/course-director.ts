import {
  WAYPOINT_LABEL,
  type AwaitClickStep,
  type BumiCue,
  type BumiSequenceStep,
  type WalkStep,
  type WaypointId,
} from "@/data/courseTypes";

export interface CourseDirectorDeps {
  cueAsync: (action: BumiCue, teachIndex?: number) => Promise<void>;
  playOverlay: (relPath: string, signal: AbortSignal) => Promise<void>;
  speakText: (text: string, signal: AbortSignal) => Promise<void>;
  waitMs: (ms: number, signal: AbortSignal) => Promise<void>;
  /** Called each second while lockPage wait runs; remainSec=0 clears lock. */
  onLockTick: (
    locked: boolean,
    remainSec: number,
    meta?: { skippable: boolean }
  ) => void;
  /** Teacher requested early end of current lockPage wait. */
  shouldSkipLock?: () => boolean;
  /** Wait until teacher confirms robot arrived at waypoint. */
  requestWaypoint: (id: WaypointId, signal: AbortSignal) => Promise<void>;
  /** Wait until teacher taps an on-screen classroom button. */
  requestClick: (click: AwaitClickStep, signal: AbortSignal) => Promise<void>;
  stepWalk: (step: WalkStep) => void;
  setStatus: (msg: string) => void;
  isPaused: () => boolean;
  defaultGapMs?: number;
}

function lockIsSkippable(step: BumiSequenceStep): boolean {
  if (!step.lockPage || !step.waitMs) return false;
  if (typeof step.lockSkippable === "boolean") return step.lockSkippable;
  return step.waitMs >= 60_000;
}

async function waitWhilePaused(deps: CourseDirectorDeps, signal: AbortSignal): Promise<void> {
  while (deps.isPaused() && !signal.aborted) {
    await deps.waitMs(200, signal);
  }
}

async function runOneStep(
  step: BumiSequenceStep,
  signal: AbortSignal,
  deps: CourseDirectorDeps
): Promise<void> {
  if (signal.aborted) return;
  await waitWhilePaused(deps, signal);
  if (signal.aborted) return;

  if (step.label) deps.setStatus(step.label);

  if (step.go) {
    deps.setStatus(`请遥控至「${WAYPOINT_LABEL[step.go]}」，就位后点确认`);
    await deps.requestWaypoint(step.go, signal);
    if (signal.aborted) return;
  }

  if (step.awaitClick) {
    deps.setStatus(step.awaitClick.label);
    await deps.requestClick(step.awaitClick, signal);
    if (signal.aborted) return;
  }

  if (step.step) {
    deps.stepWalk(step.step);
    await deps.waitMs(1600, signal);
  }

  if (step.cue) {
    await deps.cueAsync(step.cue, step.teachIndex);
    if (signal.aborted) return;
  }

  if (step.speak) {
    try {
      await deps.playOverlay(step.speak, signal);
    } catch {
      if (step.speakText) await deps.speakText(step.speakText, signal);
    }
  } else if (step.speakText) {
    await deps.speakText(step.speakText, signal);
  }
  if (signal.aborted) return;

  if (step.waitMs && step.waitMs > 0) {
    const lock = Boolean(step.lockPage);
    const skippable = lockIsSkippable(step);
    const totalSec = Math.max(1, Math.ceil(step.waitMs / 1000));
    if (lock) deps.onLockTick(true, totalSec, { skippable });
    for (let s = totalSec; s > 0; s--) {
      if (signal.aborted) {
        deps.onLockTick(false, 0);
        return;
      }
      if (lock && skippable && deps.shouldSkipLock?.()) {
        deps.setStatus("老师提前结束锁定等待");
        deps.onLockTick(false, 0);
        break;
      }
      await waitWhilePaused(deps, signal);
      if (lock && skippable && deps.shouldSkipLock?.()) {
        deps.setStatus("老师提前结束锁定等待");
        deps.onLockTick(false, 0);
        break;
      }
      if (lock) deps.onLockTick(true, s, { skippable });
      deps.setStatus(lock ? `锁定等待 ${s}s` : `等待 ${s}s`);
      await deps.waitMs(1000, signal);
    }
    deps.onLockTick(false, 0);
  }

  const gap = step.gapMs ?? deps.defaultGapMs ?? 0;
  if (gap > 0) await deps.waitMs(gap, signal);
}

/** Run bumi.sequence steps in order. Supports repeat. */
export async function runBumiSequence(
  steps: BumiSequenceStep[] | undefined,
  signal: AbortSignal,
  deps: CourseDirectorDeps
): Promise<void> {
  if (!steps?.length || signal.aborted) return;
  for (const step of steps) {
    if (signal.aborted) return;
    const times = Math.max(1, step.repeat ?? 1);
    for (let i = 0; i < times; i++) {
      if (signal.aborted) return;
      await runOneStep(step, signal, deps);
    }
  }
}

export function waypointConfirmLabel(id: WaypointId): string {
  return `已到「${WAYPOINT_LABEL[id]}」`;
}
