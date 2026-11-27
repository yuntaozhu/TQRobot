import {
  bumiCmd,
  bumiJog,
  bumiRobotSpeakStop,
  bumiState,
  sleep,
  type BumiActionId,
} from "@/lib/bumi";

/** 试音页 / 迎宾：平板外放总开关（默认开） */
export const CEREMONY_SOUND_KEY = "tq.ceremony.soundOn";
/** 开幕式主控：小布米话术开关（默认开；关不影响舞曲 BGM） */
export const CEREMONY_BUMI_VOICE_KEY = "tq.ceremony.bumiVoiceOn";

export function readPrefOn(key: string, fallback = true): boolean {
  if (typeof window === "undefined") return fallback;
  try {
    const v = localStorage.getItem(key);
    if (v === null) return fallback;
    return v !== "0" && v !== "false";
  } catch {
    return fallback;
  }
}

export function writePrefOn(key: string, on: boolean): void {
  if (typeof window === "undefined") return;
  try {
    localStorage.setItem(key, on ? "1" : "0");
  } catch {
    /* ignore */
  }
}

export interface CeremonyLinkGate {
  require_connected?: boolean;
  require_health_ok?: boolean;
  require_cmd_readers?: number;
  block_modes?: number[];
}

export interface CeremonyActionRepeat {
  enabled?: boolean;
  interval_ms?: number;
  max_times?: number;
  until_voice_ends?: boolean;
}

/** 示教/舞段禁止跟语音连做（易粘 Mode23） */
const NO_ACTION_REPEAT = new Set<BumiActionId>([
  "playteach",
  "dance",
  "dance1",
  "dance2",
]);

export interface CeremonyCue {
  id: string;
  label: string;
  group: "main" | "dance" | "safety" | string;
  action: BumiActionId;
  fallback_action?: BumiActionId;
  index?: number;
  ver?: number;
  hor?: number;
  cooldown_ms?: number;
  emergency?: boolean;
  audio?: string;
  audio_label?: string;
  voice?: string;
  voice_text?: string;
  voice_label?: string;
  action_repeat?: CeremonyActionRepeat;
  hint?: string;
}

function cueAllowsActionRepeat(cue: CeremonyCue): boolean {
  if (!cue.action_repeat?.enabled) return false;
  if (NO_ACTION_REPEAT.has(cue.action)) return false;
  if (cue.fallback_action && NO_ACTION_REPEAT.has(cue.fallback_action)) {
    return false;
  }
  return true;
}

export interface CeremonyStep {
  id: string;
  title: string;
  hint: string;
  script?: string;
  next_hint?: string;
  teacher_listen?: string;
  show_jog?: boolean;
  primary_cue: string;
  extra_cues?: string[];
  script_open?: boolean;
  award_crystal?: boolean;
}

export interface CeremonySoundCheck {
  enabled?: boolean;
  title?: string;
  subtitle?: string;
  audio?: string;
  line?: string;
  dnd_hint?: string;
}

export interface CeremonyCrystals {
  enabled?: boolean;
  total?: number;
  label?: string;
}

export interface CeremonyConfig {
  id: string;
  title: string;
  version: number;
  kind?: "control" | "prompt";
  duration_min?: number[];
  duration_label?: string;
  summary?: string;
  next_station?: string;
  link_gate?: CeremonyLinkGate;
  jog?: { enabled?: boolean; hint?: string };
  sound_check?: CeremonySoundCheck;
  crystals?: CeremonyCrystals;
  cues: CeremonyCue[];
  steps?: CeremonyStep[];
  /** @deprecated prefer steps */
  beats?: { id: string; title: string; teacher: string; cues: string[] }[];
}

export interface StationCard {
  id: string;
  title: string;
  duration_label?: string;
  config: string;
  blurb?: string;
  icon?: string;
}

export interface StationsCatalog {
  id: string;
  title: string;
  summary?: string;
  stations: StationCard[];
}

export interface CeremonyRobotSnapshot {
  connected?: boolean;
  mode?: number;
  cmd_readers?: number;
  health?: { ok?: boolean; hint?: string; age_status_sec?: number };
  battery?: number;
}

const STATIONS_URL = "/ceremony/stations.json";
const configCache = new Map<string, CeremonyConfig>();
let stationsCache: StationsCatalog | null = null;

export async function loadStationsCatalog(): Promise<StationsCatalog> {
  if (stationsCache) return stationsCache;
  const r = await fetch(STATIONS_URL, { cache: "no-store" });
  if (!r.ok) throw new Error(`加载节目列表失败 HTTP ${r.status}`);
  const data = (await r.json()) as StationsCatalog;
  if (!data?.stations?.length) throw new Error("节目列表为空");
  stationsCache = data;
  return data;
}

export async function loadCeremonyConfig(url: string): Promise<CeremonyConfig> {
  const key = url || "/ceremony/kinder_tech_open.json";
  // Always refetch so JSON 改版后立刻生效（体积很小）
  const r = await fetch(key, { cache: "no-store" });
  if (!r.ok) throw new Error(`加载活动配置失败 HTTP ${r.status}`);
  const data = (await r.json()) as CeremonyConfig;
  if (!data?.cues?.length) throw new Error("活动配置缺少 cues");
  if (!data.steps?.length && data.beats?.length) {
    data.steps = data.beats.map((b) => ({
      id: b.id,
      title: b.title,
      hint: b.teacher,
      script: b.teacher,
      primary_cue: b.cues[0] || "stop",
      show_jog: true,
    }));
  }
  configCache.set(key, data);
  return data;
}

/** @deprecated use loadCeremonyConfig(url) */
export async function loadCeremonyConfigDefault(): Promise<CeremonyConfig> {
  return loadCeremonyConfig("/ceremony/kinder_tech_open.json");
}

export function cueGateReason(
  gate: CeremonyLinkGate | undefined,
  snap: CeremonyRobotSnapshot
): string {
  if (!gate) return "";
  const mode = snap.mode ?? -1;
  if (gate.block_modes?.includes(mode)) {
    return `当前 Mode ${mode}（保护等）禁止发口令，请急停/复位`;
  }
  if (gate.require_connected !== false && !snap.connected) {
    return "未连接小布米，请先连接";
  }
  const readers = snap.cmd_readers;
  const needReaders = gate.require_cmd_readers ?? 0;
  if (needReaders > 0 && (readers == null || readers < needReaders)) {
    return `CmdWriter 无订阅（readers=${readers ?? 0}），请检查 DDS / VONETS`;
  }
  if (gate.require_health_ok && snap.health && snap.health.ok === false) {
    return snap.health.hint || "链路不健康，暂不发指令";
  }
  return "";
}

export interface RunCueResult {
  ok: boolean;
  msg: string;
  skipped?: boolean;
  audioPlayed?: boolean;
  voicePlayed?: boolean;
  voiceVia?: "audio" | "speech" | "none";
  usedFallback?: boolean;
  repeating?: boolean;
}

const lastFired = new Map<string, number>();
let sharedAudio: HTMLAudioElement | null = null;
let voiceAudio: HTMLAudioElement | null = null;
let repeatTimer: ReturnType<typeof setInterval> | null = null;
let repeatGeneration = 0;
let voicePlaying = false;

function clearRepeatTimer(): void {
  if (repeatTimer) {
    clearInterval(repeatTimer);
    repeatTimer = null;
  }
}

/** 只停话术（mp3 / Web Speech），保留舞曲 BGM */
export function stopCeremonyVoice(): void {
  if (voiceAudio) {
    try {
      voiceAudio.pause();
      voiceAudio.currentTime = 0;
    } catch {
      /* ignore */
    }
  }
  if (typeof window !== "undefined" && "speechSynthesis" in window) {
    window.speechSynthesis.cancel();
  }
  voicePlaying = false;
}

export function stopCeremonyAudio(): void {
  if (sharedAudio) {
    try {
      sharedAudio.pause();
      sharedAudio.currentTime = 0;
    } catch {
      /* ignore */
    }
  }
  stopCeremonyVoice();
}

/** 停语音 + 停动作连做 + 停 BGM */
export function stopCeremonyPerformance(): void {
  repeatGeneration += 1;
  clearRepeatTimer();
  stopCeremonyAudio();
}

/** 关闭小布米话术：停平板话术 + 尝试停机身播报；BGM 不动 */
export function muteBumiVoiceNow(): void {
  stopCeremonyVoice();
  void bumiRobotSpeakStop();
}

/** Play optional local BGM; missing file is ignored. */
export async function playCueAudio(src: string | undefined): Promise<boolean> {
  if (!src) return false;
  try {
    const head = await fetch(src, { method: "HEAD", cache: "no-store" });
    if (!head.ok) return false;
    if (sharedAudio) {
      try {
        sharedAudio.pause();
        sharedAudio.currentTime = 0;
      } catch {
        /* ignore */
      }
    }
    const audio = new Audio(src);
    audio.volume = 0.9;
    sharedAudio = audio;
    await audio.play();
    return true;
  } catch {
    return false;
  }
}

function waitAudioEnded(audio: HTMLAudioElement): Promise<void> {
  return new Promise((resolve) => {
    const done = () => {
      audio.removeEventListener("ended", done);
      audio.removeEventListener("error", done);
      resolve();
    };
    audio.addEventListener("ended", done);
    audio.addEventListener("error", done);
  });
}

async function playVoiceTrack(
  cue: CeremonyCue
): Promise<{ played: boolean; via: "audio" | "speech" | "none"; ended: Promise<void> }> {
  const endedIdle = Promise.resolve();
  // 舞曲 cue：禁止 Web Speech 机械音抢麦，只认预置 mp3
  const allowSpeechFallback = !cue.audio;

  if (cue.voice) {
    try {
      const head = await fetch(cue.voice, { method: "HEAD", cache: "no-store" });
      if (head.ok) {
        if (voiceAudio) {
          try {
            voiceAudio.pause();
            voiceAudio.currentTime = 0;
          } catch {
            /* ignore */
          }
        }
        if (typeof window !== "undefined" && "speechSynthesis" in window) {
          window.speechSynthesis.cancel();
        }
        const audio = new Audio(cue.voice);
        audio.volume = 1;
        voiceAudio = audio;
        voicePlaying = true;
        await audio.play();
        const ended = waitAudioEnded(audio).then(() => {
          if (voiceAudio === audio) voicePlaying = false;
        });
        return { played: true, via: "audio", ended };
      }
    } catch {
      /* fallthrough */
    }
  }

  if (!allowSpeechFallback) {
    return { played: false, via: "none", ended: endedIdle };
  }

  const line = (cue.voice_text || "").trim();
  if (typeof window !== "undefined" && "speechSynthesis" in window && line) {
    try {
      if (voiceAudio) {
        try {
          voiceAudio.pause();
          voiceAudio.currentTime = 0;
        } catch {
          /* ignore */
        }
      }
      window.speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(line);
      u.lang = "zh-CN";
      u.rate = 0.95;
      voicePlaying = true;
      const ended = new Promise<void>((resolve) => {
        u.onend = () => {
          voicePlaying = false;
          resolve();
        };
        u.onerror = () => {
          voicePlaying = false;
          resolve();
        };
      });
      window.speechSynthesis.speak(u);
      return { played: true, via: "speech", ended };
    } catch {
      voicePlaying = false;
    }
  }
  return { played: false, via: "none", ended: endedIdle };
}

/** Sound-check: try mp3, else Web Speech for the ready line. */
export async function playSoundCheck(opts: {
  audio?: string;
  line?: string;
}): Promise<{ ok: boolean; via: "audio" | "speech" | "none"; msg: string }> {
  if (opts.audio) {
    const played = await playCueAudio(opts.audio);
    if (played) return { ok: true, via: "audio", msg: "已播放试音" };
  }
  const line = (opts.line || "小布米准备好啦").trim();
  if (typeof window !== "undefined" && "speechSynthesis" in window && line) {
    try {
      stopCeremonyAudio();
      const u = new SpeechSynthesisUtterance(line);
      u.lang = "zh-CN";
      u.rate = 0.95;
      window.speechSynthesis.speak(u);
      return { ok: true, via: "speech", msg: "已用语音试音（缺 mp3 时降级）" };
    } catch {
      /* fallthrough */
    }
  }
  return { ok: false, via: "none", msg: "无法播放试音，请检查平板音量/外放" };
}

async function fireCueAction(
  cue: CeremonyCue
): Promise<{ ok: boolean; msg: string; skipped?: boolean; usedFallback?: boolean }> {
  const fireOnce = async (action: BumiActionId, index?: number) => {
    const extra: { ver?: number; hor?: number; index?: number } = {
      ver: cue.ver ?? 0,
      hor: cue.hor ?? 0,
    };
    if (index !== undefined) extra.index = index;
    return bumiCmd(action, extra);
  };

  try {
    let r = await fireOnce(cue.action, cue.index);
    let usedFallback = false;
    const failed =
      r.ok === false || Boolean(r.error) || Boolean(r.dds_unmatched) || Boolean(r.skipped);
    if (failed && cue.fallback_action && cue.fallback_action !== cue.action) {
      r = await fireOnce(cue.fallback_action);
      usedFallback = true;
    }
    const idx = cue.index !== undefined ? ` #${cue.index}` : "";
    const fb = usedFallback ? `（已降级 ${cue.fallback_action}）` : "";
    return {
      ok: r.ok !== false,
      msg: r.msg || r.error || `${cue.label}${idx}${r.skipped ? "（跳过）" : ""}${fb}`,
      skipped: Boolean(r.skipped),
      usedFallback,
    };
  } catch (e) {
    if (cue.fallback_action && cue.fallback_action !== cue.action) {
      try {
        const r = await fireOnce(cue.fallback_action);
        return {
          ok: r.ok !== false,
          msg: r.msg || `${cue.label}（已降级 ${cue.fallback_action}）`,
          usedFallback: true,
        };
      } catch {
        /* fallthrough */
      }
    }
    return {
      ok: false,
      msg: e instanceof Error ? e.message : String(e),
    };
  }
}

function scheduleActionRepeat(
  cue: CeremonyCue,
  voiceEnded: Promise<void>
): boolean {
  if (!cueAllowsActionRepeat(cue)) return false;
  const rep = cue.action_repeat!;
  const interval = Math.max(800, Number(rep.interval_ms || 2800));
  const maxTimes = Math.max(1, Number(rep.max_times || 6));
  const untilVoice = rep.until_voice_ends !== false;
  const gen = repeatGeneration;
  let fired = 1; // first action already done

  clearRepeatTimer();
  repeatTimer = setInterval(() => {
    void (async () => {
      if (gen !== repeatGeneration) {
        clearRepeatTimer();
        return;
      }
      if (fired >= maxTimes) {
        clearRepeatTimer();
        return;
      }
      if (untilVoice && !voicePlaying) {
        clearRepeatTimer();
        return;
      }
      try {
        const s = await bumiState();
        if ((s.mode ?? -1) === 23) {
          stopCeremonyPerformance();
          return;
        }
      } catch {
        /* ignore state read */
      }
      fired += 1;
      try {
        await fireCueAction(cue);
      } catch {
        /* ignore pulse errors */
      }
    })();
  }, interval);

  void voiceEnded.then(() => {
    if (gen !== repeatGeneration) return;
    if (untilVoice) {
      setTimeout(() => {
        if (gen === repeatGeneration) clearRepeatTimer();
      }, 400);
    }
  });

  return true;
}

/**
 * 退出 Mode23：停语音连做 → DEFAULT；仍粘滞则短 jog 前进再停（现场日志已验证）。
 */
export async function exitCeremonyMode23(): Promise<{
  ok: boolean;
  msg: string;
  mode?: number;
  usedJog?: boolean;
}> {
  stopCeremonyPerformance();
  try {
    await bumiCmd("default", { ver: 0, hor: 0 });
  } catch {
    /* continue */
  }
  await sleep(450);
  let mode = -1;
  try {
    mode = (await bumiState()).mode ?? -1;
  } catch {
    mode = -1;
  }
  if (mode !== 23) {
    return { ok: true, msg: "已退出示教播放", mode, usedJog: false };
  }

  let usedJog = false;
  try {
    usedJog = true;
    await bumiJog({ ver: 0.35, hor: 0, stop: false });
    await sleep(320);
    await bumiJog({ stop: true });
    await bumiCmd("default", { ver: 0, hor: 0 });
  } catch {
    /* fallthrough */
  }
  await sleep(350);
  try {
    mode = (await bumiState()).mode ?? -1;
  } catch {
    mode = -1;
  }
  if (mode !== 23) {
    return {
      ok: true,
      msg: usedJog ? "已退出示教播放（含轻推）" : "已退出示教播放",
      mode,
      usedJog,
    };
  }
  return {
    ok: false,
    msg: "仍卡在 Mode23，请再按停止或急停",
    mode,
    usedJog,
  };
}

export function cueCooldownLeftMs(cue: CeremonyCue): number {
  const cool = Math.max(0, Number(cue.cooldown_ms || 0));
  if (cool <= 0 || cue.emergency) return 0;
  const prev = lastFired.get(cue.id) || 0;
  return Math.max(0, cool - (Date.now() - prev));
}

/**
 * 点按 = 播语音 + 立刻动作；若 action_repeat 开启则在语音未结束前按间隔连做。
 * 舞段请在 JSON 里关掉 action_repeat。急停会停语音与连做。
 */
export async function runCeremonyCue(
  cue: CeremonyCue,
  opts?: { force?: boolean; playAudio?: boolean; playVoice?: boolean }
): Promise<RunCueResult> {
  if (cue.emergency) {
    stopCeremonyPerformance();
  }

  const now = Date.now();
  const cool = Math.max(0, Number(cue.cooldown_ms || 0));
  const prev = lastFired.get(cue.id) || 0;
  if (!opts?.force && !cue.emergency && cool > 0 && now - prev < cool) {
    const left = Math.ceil((cool - (now - prev)) / 1000);
    return { ok: false, msg: `冷却中 ${left}s`, skipped: true };
  }

  // 新一次人手点按：停掉上一段语音/连做（急停已在上面处理）
  if (!cue.emergency) {
    stopCeremonyPerformance();
  }

  let voicePlayed = false;
  let voiceVia: "audio" | "speech" | "none" = "none";
  let voiceEnded: Promise<void> = Promise.resolve();

  if (opts?.playVoice !== false && (cue.voice || cue.voice_text)) {
    const v = await playVoiceTrack(cue);
    voicePlayed = v.played;
    voiceVia = v.via;
    voiceEnded = v.ended;
  }

  let audioPlayed = false;
  if (opts?.playAudio !== false && cue.audio) {
    // 舞曲 BGM：与语音可并行；缺文件则忽略
    audioPlayed = await playCueAudio(cue.audio);
  }

  const actionResult = await fireCueAction(cue);
  lastFired.set(cue.id, Date.now());

  // playteach/dance 进播后若已落在 23，立刻停连做（防脉冲 cheer）
  if (!cue.emergency && (cue.action === "playteach" || NO_ACTION_REPEAT.has(cue.action))) {
    try {
      const s = await bumiState();
      if ((s.mode ?? -1) === 23) {
        stopCeremonyPerformance();
      }
    } catch {
      /* ignore */
    }
  }

  const repeating =
    !cue.emergency && cueAllowsActionRepeat(cue) && scheduleActionRepeat(cue, voiceEnded);

  const voiceNote =
    opts?.playVoice === false
      ? " · 话术已关"
      : voicePlayed && voiceVia === "speech"
        ? " · 话术语音（缺 mp3）"
        : voicePlayed
          ? " · 已播语音"
          : cue.voice
            ? " · 无语音文件"
            : "";
  const bgmName = cue.audio_label || "本地音乐";
  const audioNote = audioPlayed
    ? ` · 已播${bgmName}`
    : cue.audio
      ? " · 无本地音乐"
      : "";
  const repeatNote = repeating ? " · 动作跟语音连做" : "";

  return {
    ok: actionResult.ok,
    msg: (actionResult.msg || cue.label) + voiceNote + audioNote + repeatNote,
    skipped: actionResult.skipped,
    audioPlayed,
    voicePlayed,
    voiceVia,
    usedFallback: actionResult.usedFallback,
    repeating,
  };
}

export function resetCeremonyCooldowns(): void {
  lastFired.clear();
}

export function crystalCountForStep(
  steps: CeremonyStep[] | undefined,
  stepIndex: number
): number {
  if (!steps?.length || stepIndex < 0) return 0;
  let n = 0;
  for (let i = 0; i <= stepIndex && i < steps.length; i += 1) {
    if (steps[i]?.award_crystal) n += 1;
  }
  return n;
}
