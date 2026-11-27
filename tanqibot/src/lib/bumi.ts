export const BUMI_URL = "http://127.0.0.1:9550";

export type BumiActionId =
  | "walk" | "swing" | "shake" | "cheer" | "start" | "switch"
  | "startteach" | "saveteach" | "playteach" | "dance" | "falltostand"
  | "standtofall" | "dance1" | "dance2" | "tear" | "default";

export type BumiState = {
  ok: boolean;
  connected?: boolean;
  mode?: number;
  mode_name?: string;
  pose?: string;
  battery?: number;
  accel?: number[];
  gyro?: number[];
  frames?: number;
  arm_errors?: number;
  leg_errors?: number;
  leg_standby?: number;
  cmd_readers?: number;
  teach_gate_ok?: boolean;
  stand_cooldown_s?: number;
  health?: {
    ok?: boolean;
    hint?: string;
    age_status_sec?: number;
    dds_unhealthy?: boolean;
    no_cmd_readers?: boolean;
    status_stale?: boolean;
  };
  error?: string;
  log_file?: string;
};

async function viaElectron(path: string, init?: { method?: string; body?: unknown; timeoutMs?: number }) {
  if (!window.tanqi?.bumiFetch) return null;
  return window.tanqi.bumiFetch({
    path,
    method: init?.method || "GET",
    body: init?.body,
    timeoutMs: init?.timeoutMs,
  });
}

export async function bumiState(): Promise<BumiState> {
  const proxied = await viaElectron("/api/state", { timeoutMs: 2500 });
  if (proxied) {
    if (!proxied.ok || !proxied.data) throw new Error(proxied.error || "BumiServer 无状态");
    return proxied.data as BumiState;
  }
  const r = await fetch(`${BUMI_URL}/api/state`, {
    signal: AbortSignal.timeout(2500),
    cache: "no-store",
  });
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  return r.json();
}

export async function bumiCmd(
  action: BumiActionId | number,
  extra: { ver?: number; hor?: number; index?: number } = {}
): Promise<{
  ok: boolean;
  mode?: number;
  skipped?: boolean;
  error?: string;
  msg?: string;
  dds_unmatched?: boolean;
}> {
  const body: {
    action: BumiActionId | number;
    ver: number;
    hor: number;
    index?: number;
  } = {
    action,
    ver: extra.ver ?? 0.3,
    hor: extra.hor ?? 0,
  };
  if (extra.index !== undefined) body.index = extra.index;
  const proxied = await viaElectron("/api/cmd", { method: "POST", body, timeoutMs: 12000 });
  if (proxied) {
    if (!proxied.ok) {
      const err = proxied.data?.error || proxied.error || "指令失败";
      const e = new Error(err) as Error & { dds_unmatched?: boolean };
      e.dds_unmatched = Boolean(proxied.data?.dds_unmatched || proxied.status === 503);
      throw e;
    }
    return proxied.data;
  }
  const r = await fetch(`${BUMI_URL}/api/cmd`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(12000),
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    const e = new Error(data.error || `HTTP ${r.status}`) as Error & { dds_unmatched?: boolean };
    e.dds_unmatched = Boolean(data.dds_unmatched || r.status === 503);
    throw e;
  }
  return data;
}

/** Hold-to-walk. Server repeats WALK until stop. unsupported=true means old BumiServer. */
export async function bumiJog(extra: {
  ver?: number;
  hor?: number;
  stop?: boolean;
}): Promise<{
  ok: boolean;
  unsupported?: boolean;
  error?: string;
  mode?: number;
  dds_unmatched?: boolean;
}> {
  const body = {
    ver: extra.ver ?? 0,
    hor: extra.hor ?? 0,
    stop: Boolean(extra.stop),
  };
  const proxied = await viaElectron("/api/jog", { method: "POST", body, timeoutMs: 4000 });
  if (proxied) {
    if (proxied.status === 404) return { ok: false, unsupported: true };
    if (!proxied.ok) {
      return {
        ok: false,
        error: proxied.data?.error || proxied.error || "行走失败",
        dds_unmatched: Boolean(proxied.data?.dds_unmatched || proxied.status === 503),
      };
    }
    return proxied.data || { ok: true };
  }
  const r = await fetch(`${BUMI_URL}/api/jog`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(4000),
  });
  if (r.status === 404) return { ok: false, unsupported: true };
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    return {
      ok: false,
      error: data.error || `HTTP ${r.status}`,
      dds_unmatched: Boolean(data.dds_unmatched || r.status === 503),
    };
  }
  return data;
}

/** M0: confirm packaged BumiServer exposes /api/jog. */
export async function bumiDiag(): Promise<{
  ok: boolean;
  capabilities?: { jog?: boolean };
  cmd_readers?: number;
  error?: string;
}> {
  const proxied = await viaElectron("/api/diag", { timeoutMs: 3000 });
  if (proxied) {
    if (!proxied.ok) return { ok: false, error: proxied.error || "diag failed" };
    return proxied.data || { ok: true };
  }
  try {
    const r = await fetch(`${BUMI_URL}/api/diag`, {
      signal: AbortSignal.timeout(3000),
      cache: "no-store",
    });
    if (!r.ok) return { ok: false, error: `HTTP ${r.status}` };
    return r.json();
  } catch (e) {
    return { ok: false, error: e instanceof Error ? e.message : String(e) };
  }
}

export function sleep(ms: number) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

/** Send MP3 bytes to BumiServer host so speakers near the robot play narration. */
export async function bumiSpeakMp3(mp3Base64: string): Promise<{ ok: boolean; error?: string }> {
  const body = { mp3_base64: mp3Base64 };
  const proxied = await viaElectron("/api/speak", { method: "POST", body, timeoutMs: 20000 });
  if (proxied) {
    if (!proxied.ok) return { ok: false, error: proxied.data?.error || proxied.error || "speak failed" };
    return { ok: true };
  }
  try {
    const r = await fetch(`${BUMI_URL}/api/speak`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(20000),
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) return { ok: false, error: data.error || `HTTP ${r.status}` };
    return { ok: true };
  } catch (e) {
    return { ok: false, error: e instanceof Error ? e.message : String(e) };
  }
}

export async function bumiSpeakStop(): Promise<void> {
  const body = { stop: true };
  const proxied = await viaElectron("/api/speak", { method: "POST", body, timeoutMs: 3000 });
  if (proxied) return;
  try {
    await fetch(`${BUMI_URL}/api/speak`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(3000),
    });
  } catch {
    /* ignore */
  }
}

export type RobotSpeakResult = {
  ok: boolean;
  queued?: boolean;
  bytes?: number;
  backend?: string | null;
  media_ok?: boolean;
  error?: string;
  replaced?: boolean;
  topic?: string | null;
  readers?: number | null;
};

/** Push MP3 to robot speakers via MediaController (EDU) — /api/robot_speak */
export async function bumiRobotSpeakMp3(mp3Base64: string): Promise<RobotSpeakResult> {
  const body = { mp3_base64: mp3Base64 };
  const proxied = await viaElectron("/api/robot_speak", { method: "POST", body, timeoutMs: 60000 });
  if (proxied) {
    if (!proxied.ok) {
      return {
        ok: false,
        error: proxied.data?.error || proxied.error || "robot_speak failed",
        media_ok: proxied.data?.media_ok,
        backend: proxied.data?.backend,
        replaced: proxied.data?.replaced,
        topic: proxied.data?.topic,
        readers: proxied.data?.readers,
      };
    }
    return {
      ok: true,
      queued: true,
      bytes: proxied.data?.bytes,
      backend: proxied.data?.backend,
      media_ok: proxied.data?.media_ok ?? true,
      topic: proxied.data?.topic,
      readers: proxied.data?.readers,
    };
  }
  try {
    const r = await fetch(`${BUMI_URL}/api/robot_speak`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(60000),
    });
    const data = (await r.json().catch(() => ({}))) as RobotSpeakResult;
    if (!r.ok) {
      return {
        ok: false,
        error: data.error || `HTTP ${r.status}`,
        media_ok: data.media_ok,
        replaced: data.replaced,
        topic: data.topic,
        readers: data.readers,
      };
    }
    return {
      ok: true,
      queued: true,
      bytes: data.bytes,
      backend: data.backend,
      media_ok: data.media_ok,
      topic: data.topic,
      readers: data.readers,
    };
  } catch (e) {
    return { ok: false, error: e instanceof Error ? e.message : String(e) };
  }
}

export async function bumiRobotSpeakStop(): Promise<void> {
  const body = { stop: true };
  const proxied = await viaElectron("/api/robot_speak", { method: "POST", body, timeoutMs: 5000 });
  if (proxied) return;
  try {
    await fetch(`${BUMI_URL}/api/robot_speak`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(5000),
    });
  } catch {
    /* ignore */
  }
}

/** Block until the current robot clip leaves "playing", or the page aborts. */
export async function waitForRobotSpeakIdle(signal: AbortSignal, timeoutMs = 120000): Promise<RobotSpeakResult> {
  const started = Date.now();
  while (!signal.aborted && Date.now() - started < timeoutMs) {
    const st = await bumiRobotSpeakStatus();
    const status = st?.status;
    if (status === "error" || st?.last_ok === false) {
      return { ok: false, error: String(st?.error || "机身未播") };
    }
    if (status === "idle") return { ok: true };
    await new Promise((r) => setTimeout(r, 250));
  }
  if (signal.aborted) return { ok: false, replaced: true };
  return { ok: false, error: "等待小布米播完超时" };
}

export async function bumiRobotSpeakStatus(): Promise<Record<string, unknown> | null> {
  const proxied = await viaElectron("/api/robot_speak/status", { timeoutMs: 4000 });
  if (proxied) return (proxied.data as Record<string, unknown>) || null;
  try {
    const r = await fetch(`${BUMI_URL}/api/robot_speak/status`, {
      signal: AbortSignal.timeout(4000),
      cache: "no-store",
    });
    if (!r.ok) return null;
    return r.json();
  } catch {
    return null;
  }
}

export async function urlToBase64(url: string): Promise<string> {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`fetch audio ${res.status}`);
  const buf = await res.arrayBuffer();
  const bytes = new Uint8Array(buf);
  let binary = "";
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunk));
  }
  return btoa(binary);
}
