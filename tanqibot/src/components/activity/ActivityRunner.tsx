"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { WalkPad } from "@/components/walk-pad";
import { useRobot } from "@/components/RobotProvider";
import {
  CEREMONY_BUMI_VOICE_KEY,
  crystalCountForStep,
  cueCooldownLeftMs,
  cueGateReason,
  exitCeremonyMode23,
  muteBumiVoiceNow,
  readPrefOn,
  resetCeremonyCooldowns,
  runCeremonyCue,
  stopCeremonyPerformance,
  writePrefOn,
  type CeremonyConfig,
  type CeremonyCue,
} from "@/lib/ceremony";

interface ActivityRunnerProps {
  cfg: CeremonyConfig;
  onExit: () => void;
  onGotoNextStation?: () => void;
}

export function ActivityRunner({ cfg, onExit, onGotoNextStation }: ActivityRunnerProps) {
  const { serverUp, state, busy, lastMsg, emergencyStop } = useRobot();
  const [stepIndex, setStepIndex] = useState(0);
  const [scriptOpen, setScriptOpen] = useState(true);
  const [cueBusy, setCueBusy] = useState("");
  const [cueMsg, setCueMsg] = useState("");
  const [playAudio, setPlayAudio] = useState(true);
  const [bumiVoiceOn, setBumiVoiceOn] = useState(() =>
    readPrefOn(CEREMONY_BUMI_VOICE_KEY, true)
  );
  const [tick, setTick] = useState(0);

  const mode = state?.mode ?? -1;
  const connected = Boolean(
    state?.connected || (mode >= 0 && (state?.frames ?? 0) > 0)
  );
  const live = serverUp && connected;
  const steps = cfg.steps || [];
  const step = steps[stepIndex];
  const total = steps.length || 1;
  const stopCue = cfg.cues.find((c) => c.id === "stop" || c.emergency);
  const primary = cfg.cues.find((c) => c.id === step?.primary_cue);

  const extraCues = useMemo(() => {
    const ids = step?.extra_cues || [];
    return ids
      .map((id) => cfg.cues.find((c) => c.id === id))
      .filter((c): c is CeremonyCue => Boolean(c))
      .filter((c) => c.id !== primary?.id && !c.emergency);
  }, [cfg.cues, primary?.id, step?.extra_cues]);

  const snap = useMemo(
    () => ({
      connected: live,
      mode,
      cmd_readers: state?.cmd_readers,
      health: state?.health,
      battery: state?.battery,
    }),
    [live, mode, state?.battery, state?.cmd_readers, state?.health]
  );

  const gateReason = useMemo(
    () => cueGateReason(cfg.link_gate, snap),
    [cfg.link_gate, snap]
  );

  const mode23Stuck = mode === 23;
  const crystalsEnabled = Boolean(cfg.crystals?.enabled);
  const crystalTotal = cfg.crystals?.total ?? 5;
  const crystalGot = crystalCountForStep(steps, stepIndex);

  // 默认全程显示方向键；仅 JSON 显式 show_jog:false 或 jog.enabled:false 时隐藏
  const showJog = cfg.jog?.enabled !== false && step?.show_jog !== false;

  const walkDisabled =
    !live || !!busy || !!cueBusy || mode === 26 || Boolean(gateReason);

  // 冷却倒计时刷新
  useEffect(() => {
    const t = window.setInterval(() => setTick((n) => n + 1), 400);
    return () => window.clearInterval(t);
  }, []);

  // 切步时：默认展开话术（JSON script_open，缺省 true）
  useEffect(() => {
    setScriptOpen(step?.script_open !== false);
  }, [step?.id, step?.script_open]);

  const fire = useCallback(
    async (cue: CeremonyCue) => {
      if (cueBusy || busy) return;
      if (!cue.emergency) {
        if (mode23Stuck) {
          setCueMsg("当前 Mode23 粘滞：请点红条或底部「退出示教」");
          return;
        }
        const reason = cueGateReason(cfg.link_gate, snap);
        if (reason) {
          setCueMsg(reason);
          return;
        }
      }
      setCueBusy(cue.id);
      setCueMsg(`发送：${cue.label}…`);
      try {
        const r = await runCeremonyCue(cue, {
          playAudio,
          playVoice: bumiVoiceOn,
        });
        setCueMsg(r.msg || cue.label);
      } finally {
        setCueBusy("");
      }
    },
    [bumiVoiceOn, busy, cfg.link_gate, cueBusy, mode23Stuck, playAudio, snap]
  );

  const doExit23 = useCallback(async () => {
    setCueBusy("exit23");
    setCueMsg("正在退出示教播放…");
    try {
      const r = await exitCeremonyMode23();
      setCueMsg(r.msg);
      if (!r.ok && stopCue) await fire(stopCue);
    } finally {
      setCueBusy("");
    }
  }, [fire, stopCue]);

  const changeStep = (next: number) => {
    if (mode23Stuck) {
      setCueMsg("Mode23 粘滞中：请先点红条或「退出示教」，再切步");
      return;
    }
    stopCeremonyPerformance();
    resetCeremonyCooldowns();
    setStepIndex(next);
    setCueMsg("");
  };

  const goPrev = () => {
    if (stepIndex <= 0) return;
    changeStep(stepIndex - 1);
  };

  const goNext = () => {
    if (mode23Stuck) {
      setCueMsg("Mode23 粘滞中：请先点红条或「退出示教」，再下一步");
      return;
    }
    if (stepIndex >= total - 1) {
      stopCeremonyPerformance();
      if (onGotoNextStation && cfg.next_station) {
        onGotoNextStation();
        return;
      }
      setCueMsg("已是最后一步");
      return;
    }
    changeStep(stepIndex + 1);
  };

  const primaryCoolLeft = primary ? cueCooldownLeftMs(primary) : 0;
  void tick; // 驱动冷却刷新

  const primaryDisabled =
    Boolean(cueBusy || busy) ||
    Boolean(!primary?.emergency && gateReason) ||
    Boolean(primary && !primary.emergency && mode23Stuck) ||
    primaryCoolLeft > 0;

  return (
    <div className="mx-auto flex h-full min-h-0 w-full max-w-5xl flex-col overflow-hidden">
      <header className="flex shrink-0 items-center gap-2">
        <button
          type="button"
          onClick={() => {
            stopCeremonyPerformance();
            onExit();
          }}
          className="rounded-full px-3 py-2 text-base font-black text-[#1a4d45]"
        >
          ← 退出节目
        </button>
        <div className="min-w-0 flex-1 text-center">
          <h1 className="truncate text-xl font-black text-[#1a4d45]">{cfg.title}</h1>
          <p className="text-sm font-bold text-[#6d7a74]">
            第 {Math.min(stepIndex + 1, total)} / {total} 步
          </p>
        </div>
        <button
          type="button"
          onClick={() => {
            const next = !bumiVoiceOn;
            setBumiVoiceOn(next);
            writePrefOn(CEREMONY_BUMI_VOICE_KEY, next);
            if (!next) {
              muteBumiVoiceNow();
              setCueMsg("小布米语音已关闭（舞曲不受影响）");
            } else {
              setCueMsg("小布米语音已打开");
            }
          }}
          className={`shrink-0 rounded-full px-3 py-2 text-xs font-black ${
            bumiVoiceOn
              ? "bg-[#d7efe4] text-[#1a4d45]"
              : "bg-[#fdeaea] text-[#b54747]"
          }`}
        >
          {bumiVoiceOn ? "语音开" : "语音关"}
        </button>
        <div className="flex items-center gap-2 text-xs font-black text-[#1a4d45]">
          <span className={`h-2.5 w-2.5 rounded-full ${live ? "bg-[#2f9e6e]" : "bg-[#c9d0cb]"}`} />
          {state?.battery != null ? `${state.battery}%` : "--"}
        </div>
      </header>

      <div className="mt-3 flex shrink-0 items-center justify-center gap-2 px-2">
        {steps.map((s, i) => (
          <button
            key={s.id}
            type="button"
            aria-label={`第 ${i + 1} 步`}
            onClick={() => changeStep(i)}
            className={`h-3 w-3 rounded-full border-2 ${
              i < stepIndex
                ? "border-[#1a4d45] bg-[#1a4d45]"
                : i === stepIndex
                  ? "border-[#1a4d45] bg-white"
                  : "border-[#c9d0cb] bg-transparent"
            }`}
          />
        ))}
      </div>

      {crystalsEnabled && (
        <div className="mt-3 flex shrink-0 items-center justify-between rounded-2xl bg-white px-4 py-2 shadow-sm">
          <span className="text-sm font-black text-[#1a4d45]">
            {cfg.crystals?.label || "闯关水晶"}
          </span>
          <div className="flex gap-2">
            {Array.from({ length: crystalTotal }).map((_, i) => (
              <span
                key={i}
                className={`inline-block h-5 w-5 rotate-45 border-2 ${
                  i < crystalGot
                    ? "border-[#1a4d45] bg-[#d7efe4]"
                    : "border-[#c9d0cb] bg-transparent"
                }`}
              />
            ))}
          </div>
        </div>
      )}

      {gateReason && (
        <p className="mt-2 shrink-0 rounded-2xl bg-[#fff4e5] px-4 py-2 text-sm font-bold text-[#9a5b00]">
          {gateReason}
        </p>
      )}

      {mode23Stuck && (
        <button
          type="button"
          onClick={() => void doExit23()}
          disabled={Boolean(cueBusy)}
          className="mt-2 shrink-0 rounded-2xl bg-[#ffe8e8] px-4 py-3 text-left text-sm font-black leading-6 text-[#b42318] disabled:opacity-50"
        >
          Mode23 粘滞 · 点本条立即退出示教
          <span className="mt-1 block text-xs font-bold text-[#b42318]/80">
            若仍卡住会自动轻推；勿点左上角「退出节目」
          </span>
        </button>
      )}

      <div className="mt-3 min-h-0 flex-1 overflow-y-auto pb-2">
        {step && (
          <section className="rounded-[28px] bg-white p-5 shadow-sm">
            {showJog ? (
              <div className="grid gap-4 md:grid-cols-[1.1fr_0.9fr]">
                <StepCopy
                  step={step}
                  scriptOpen={scriptOpen}
                  onToggleScript={() => setScriptOpen((v) => !v)}
                />
                <div>
                  <WalkPad
                    disabled={walkDisabled}
                    compact
                    onLabel={(label) => setCueMsg(label)}
                  />
                  <p className="mt-2 text-center text-xs font-bold text-[#6d7a74]">
                    {cfg.jog?.hint || "按住走，松手停"}
                  </p>
                </div>
              </div>
            ) : (
              <StepCopy
                step={step}
                scriptOpen={scriptOpen}
                onToggleScript={() => setScriptOpen((v) => !v)}
                centered={cfg.kind === "prompt"}
              />
            )}

            {primary && (
              <button
                type="button"
                disabled={primaryDisabled}
                onClick={() => void fire(primary)}
                className="mt-5 flex min-h-[88px] w-full flex-col items-center justify-center rounded-[28px] bg-[#1a4d45] px-4 text-white shadow-sm disabled:opacity-40"
              >
                <span className="text-2xl font-black">
                  {primaryCoolLeft > 0
                    ? `${primary.label}（${Math.ceil(primaryCoolLeft / 1000)}s）`
                    : primary.label}
                </span>
                {primary.hint && (
                  <span className="mt-1 text-center text-xs font-bold text-white/80">
                    {mode23Stuck && !primary.emergency
                      ? "先停止再点"
                      : primary.hint}
                  </span>
                )}
              </button>
            )}

            {extraCues.length > 0 && (
              <div className="mt-3 grid grid-cols-2 gap-2">
                {extraCues.map((cue) => {
                  const left = cueCooldownLeftMs(cue);
                  const disabled =
                    Boolean(cueBusy || busy) ||
                    Boolean(gateReason) ||
                    mode23Stuck ||
                    left > 0;
                  return (
                    <button
                      key={cue.id}
                      type="button"
                      disabled={disabled}
                      onClick={() => void fire(cue)}
                      className="min-h-14 rounded-2xl border-2 border-[#1a4d45] bg-[#f7f8f3] px-3 text-base font-black text-[#1a4d45] disabled:opacity-40"
                    >
                      {left > 0 ? `${cue.label}（${Math.ceil(left / 1000)}s）` : cue.label}
                    </button>
                  );
                })}
              </div>
            )}

            {cfg.kind === "control" && (
              <label className="mt-3 flex items-center gap-2 text-xs font-bold text-[#6d7a74]">
                <input
                  type="checkbox"
                  checked={playAudio}
                  onChange={(e) => setPlayAudio(e.target.checked)}
                />
                尝试播本地舞曲（BGM）
              </label>
            )}

            <p className="mt-3 text-sm font-bold leading-6 text-[#1a4d45]">
              {cueMsg || lastMsg || "待命：点主按钮 = 播语音 + 做动作（可连做跟语音）。"}
            </p>
          </section>
        )}
      </div>

      <footer className="grid shrink-0 grid-cols-3 gap-2 pb-1 pt-2">
        <button
          type="button"
          onClick={goPrev}
          disabled={stepIndex <= 0}
          className="min-h-14 rounded-2xl border-2 border-[#1a4d45] bg-white text-base font-black text-[#1a4d45] disabled:opacity-35"
        >
          ← 上一步
        </button>
        <button
          type="button"
          onClick={() => {
            void (async () => {
              if (mode23Stuck || mode === 23) {
                await doExit23();
                return;
              }
              stopCeremonyPerformance();
              if (stopCue) void fire(stopCue);
              else void emergencyStop();
            })();
          }}
          className="min-h-14 rounded-2xl bg-[#e85757] text-base font-black text-white"
        >
          {mode23Stuck ? "■ 退出示教" : "■ 停止"}
        </button>
        <button
          type="button"
          onClick={goNext}
          disabled={mode23Stuck}
          className="min-h-14 rounded-2xl border-2 border-[#1a4d45] bg-white text-base font-black text-[#1a4d45] disabled:opacity-35"
        >
          {stepIndex >= total - 1 && cfg.next_station ? "下一板块 →" : "下一步 →"}
        </button>
      </footer>

      <button
        type="button"
        onClick={() => {
          resetCeremonyCooldowns();
          setCueMsg("已重置口令冷却");
        }}
        className="mt-1 shrink-0 pb-1 text-center text-sm font-black text-[#1a4d45]/70"
      >
        重置口令冷却
      </button>
    </div>
  );
}

interface StepCopyProps {
  step: {
    title: string;
    hint: string;
    script?: string;
    next_hint?: string;
    teacher_listen?: string;
  };
  scriptOpen: boolean;
  onToggleScript: () => void;
  centered?: boolean;
}

function StepCopy({ step, scriptOpen, onToggleScript, centered }: StepCopyProps) {
  return (
    <div className={centered ? "text-center" : ""}>
      {step.teacher_listen && (
        <p className="text-sm font-bold text-[#6d7a74]">{step.teacher_listen}</p>
      )}
      <h2 className="text-3xl font-black text-[#1a4d45]">{step.title}</h2>
      <p
        className={`mt-3 text-lg font-black leading-8 text-[#1a4d45] ${
          centered ? "mx-auto max-w-xl" : ""
        }`}
      >
        {centered && step.script ? step.script.split("\n")[0] : step.hint}
      </p>
      {centered && step.next_hint && (
        <p className="mt-4 text-sm font-bold text-[#6d7a74]">{step.next_hint}</p>
      )}
      {!centered && (
        <>
          <button
            type="button"
            onClick={onToggleScript}
            className="mt-3 text-sm font-black text-[#1a4d45]/70"
          >
            完整话术 {scriptOpen ? "∧" : "∨"}
          </button>
          {scriptOpen && step.script && (
            <p className="mt-2 whitespace-pre-wrap rounded-2xl bg-[#f7f8f3] p-3 text-base font-black leading-7 text-[#1a4d45]">
              {step.script}
            </p>
          )}
          {step.next_hint && (
            <p className="mt-3 text-sm font-bold text-[#6d7a74]">{step.next_hint}</p>
          )}
        </>
      )}
    </div>
  );
}
