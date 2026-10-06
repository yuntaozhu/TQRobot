export type Pose = "standing" | "lying" | "transitional" | "unknown";

const BLOCKED_MODES = new Set([26, 27, 30, -1]);

export function inferPose(accel: number[] | undefined): Pose {
  if (!accel || accel.length < 3) return "unknown";
  const [ax, ay, az] = accel;
  if (Math.abs(ax) + Math.abs(ay) + Math.abs(az) < 0.5) return "unknown";
  if (Math.abs(az) > 6) return "standing";
  if (Math.abs(ax) > 6) return "lying";
  return "transitional";
}

export function poseLabel(pose: Pose): string {
  if (pose === "standing") return "站立";
  if (pose === "lying") return "平躺";
  if (pose === "transitional") return "起身中 / 不稳";
  return "未知";
}

/** 未站稳禁止进舞台剧、课程。 */
export function canEnterModules(opts: {
  serverUp: boolean;
  connected: boolean;
  mode: number;
  pose: Pose;
  standingHoldMs: number;
}): boolean {
  if (!opts.serverUp || !opts.connected) return false;
  if (BLOCKED_MODES.has(opts.mode)) return false;
  if (opts.pose !== "standing") return false;
  return opts.standingHoldMs >= 1500;
}

export function standBlockReason(opts: {
  serverUp: boolean;
  connected: boolean;
  mode: number;
  pose: Pose;
  standingHoldMs: number;
}): string {
  if (!opts.serverUp) return "尚未连上 BumiServer";
  if (!opts.connected) return "BumiServer 在线，但没收到机器人状态（先连 VONETS，并只开一个 BumiServer）";
  if (opts.mode === 30) return "失能中，请先使能";
  if (opts.mode === 26) return "保护模式，请检查是否摔倒";
  if (opts.mode === 27) return "正在起身，请等站稳";
  if (opts.pose === "lying") return "当前平躺，请先确认场地后起身";
  if (opts.pose === "transitional") return "姿态不稳，请等完全站直";
  if (opts.pose === "standing" && opts.standingHoldMs < 1500) return "刚站直，再稳住约 1.5 秒";
  if (opts.mode < 0) return "还没有模式数据";
  return "未站稳，禁止进入后续模块";
}
