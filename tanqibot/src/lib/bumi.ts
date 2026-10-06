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
  battery?: number;
  accel?: number[];
  gyro?: number[];
  frames?: number;
  arm_errors?: number;
  leg_errors?: number;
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
  extra: { ver?: number; hor?: number } = {}
): Promise<{ ok: boolean; mode?: number; skipped?: boolean; error?: string; msg?: string }> {
  const body = {
    action,
    ver: extra.ver ?? 0.3,
    hor: extra.hor ?? 0,
  };
  const proxied = await viaElectron("/api/cmd", { method: "POST", body, timeoutMs: 12000 });
  if (proxied) {
    if (!proxied.ok) throw new Error(proxied.data?.error || proxied.error || "指令失败");
    return proxied.data;
  }
  const r = await fetch(`${BUMI_URL}/api/cmd`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(12000),
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || `HTTP ${r.status}`);
  return data;
}

export function sleep(ms: number) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}
