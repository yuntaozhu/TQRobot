/** Shared types for TQ courserobot.json + coursevoice.json */

export type BumiCue =
  | "swing"
  | "cheer"
  | "shake"
  | "tear"
  | "default"
  | "playteach"
  | "dance"
  | "dance1"
  | "dance2";

/** Short classroom step. Not a continuous walk. */
export type WalkStep = "forward" | "back" | "left" | "right";

/** Named classroom waypoints (Phase C). Teacher confirms arrival when no nav. */
export type WaypointId =
  | "standby_screen"
  | "u_center"
  | "parts_area"
  | "table_front"
  | "table_mid"
  | "teacher_side"
  | "play_area";

/** Teacher must tap before sequence continues (P4/P8/P9 classroom gates). */
export interface AwaitClickStep {
  id: string;
  /** Button label shown on Pad. */
  label: string;
  /** primary = large center CTA; dialog = confirm-style panel. */
  kind?: "primary" | "dialog";
}

/** One step in bumi.sequence director. */
export interface BumiSequenceStep {
  cue?: BumiCue;
  teachIndex?: number;
  /** Overlay MP3 path relative to course root (does not replace coursevoice). */
  speak?: string;
  /** Browser TTS fallback when speak file is missing. */
  speakText?: string;
  waitMs?: number;
  /** With waitMs: lock page-turn until countdown ends. */
  lockPage?: boolean;
  /**
   * Allow teacher to end a lockPage wait early.
   * Default: true when lockPage and waitMs >= 60s; set false for hard locks.
   */
  lockSkippable?: boolean;
  /** Ask teacher to move robot to named point, then confirm. */
  go?: WaypointId;
  /** Block until teacher taps the on-screen button. */
  awaitClick?: AwaitClickStep;
  step?: WalkStep;
  label?: string;
  /** Repeat this step N times (e.g. P18 cheer loop). */
  repeat?: number;
  /** Extra gap after this step (ms). */
  gapMs?: number;
}

export interface CourseBumi {
  onEnter?: BumiCue;
  onComplete?: BumiCue;
  /** One short step when the page opens. Keep clear of onEnter gestures. */
  step?: WalkStep;
  ver?: number;
  /** Slot index for playteach (Scheme D teach library). Required when cue is playteach. */
  teachIndex?: number;
  /** playteach index for onComplete when it differs from onEnter / sequence. */
  teachIndexOnComplete?: number;
  /**
   * Multi-step director. Default: runs after coursevoice narrate.
   * When present, onEnter is skipped unless sequenceBeforeAudio is false and you still want both
   * — prefer putting all cues in sequence.
   */
  sequence?: BumiSequenceStep[];
  /** Run sequence before narrate (rare). Default false = after narrate. */
  sequenceBeforeAudio?: boolean;
  /**
   * P10–13 continuous pointing: if previous page also held, skip re-firing the same onEnter point.
   */
  holdPointScreen?: boolean;
}

export interface CoursePage {
  type: string;
  text?: string;
  wait?: boolean;
  duration?: number;
  image?: string;
  audio?: string;
  bumi?: CourseBumi;
  bumiOnCorrect?: BumiCue;
  bumiOnWrong?: BumiCue;
  question?: string;
  options?: string[];
  correct?: number;
  successText?: string;
  failText?: string;
}

export interface CourseRobot {
  version?: number;
  robot?: string;
  book?: string;
  title: string;
  category?: string;
  description?: string;
  coverPath?: string;
  workName?: string;
  pages: CoursePage[];
  /** Optional preclass ritual (Phase C), also loadable from preclass.json. */
  preclass?: BumiSequenceStep[];
}

export interface VoiceSegment {
  file?: string | null;
  text?: string;
  chars?: number;
}

export interface CourseVoicePage {
  index: number;
  textHash?: string;
  segments?: VoiceSegment[];
  success?: VoiceSegment;
  fail?: VoiceSegment;
}

export interface CourseVoice {
  version?: number;
  engine?: string;
  title?: string;
  pages: CourseVoicePage[];
}

export interface CourseMeta {
  book: string;
  lesson: string;
  slug: string;
  title: string;
  href: string;
  cover?: string;
  ready: boolean;
}

export const CUE_LABEL: Record<BumiCue, string> = {
  swing: "挥手",
  cheer: "欢呼",
  shake: "握手",
  tear: "擦泪",
  default: "安静/停止",
  playteach: "示教回放",
  dance: "舞蹈",
  dance1: "舞蹈1",
  dance2: "舞蹈2",
};

export const WAYPOINT_LABEL: Record<WaypointId, string> = {
  standby_screen: "一体机旁边",
  u_center: "U型场地中间",
  parts_area: "零件发放区",
  table_front: "桌子正前方",
  table_mid: "课桌中间",
  teacher_side: "教师身旁",
  play_area: "空场游戏区",
};

/** PPT-aligned teach slot names (Scheme D) + Phase A/B extensions 22+. */
export const TEACH_SLOT_LABEL: Record<number, string> = {
  1: "举手",
  2: "请起立",
  3: "请上前来",
  4: "停止",
  5: "我不知道",
  6: "拥抱",
  7: "碰拳",
  8: "抱起物品",
  9: "向你保证",
  10: "请看左边",
  11: "小手背后",
  12: "大家好再见",
  13: "自我介绍",
  14: "你真棒",
  15: "请来这里",
  16: "请看右边",
  17: "鼓掌",
  18: "不可以错误",
  19: "请看这里",
  20: "听声音",
  21: "请安静坐下",
  22: "双手交叉胸前",
  23: "双手外展",
  24: "单手加油",
  25: "摸脑袋",
  26: "双手叠放身前",
  27: "指向老师",
  28: "双手捂眼",
  29: "单手禁止摆手",
  30: "认真观察委屈",
  31: "双手加油",
};
