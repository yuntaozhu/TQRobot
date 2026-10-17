/** Shared types for TQ courserobot.json + coursevoice.json */

export type BumiCue = "swing" | "cheer" | "shake" | "tear" | "default";

/** Short classroom step. Not a continuous walk. */
export type WalkStep = "forward" | "back" | "left" | "right";

export type CourseBumi = {
  onEnter?: BumiCue;
  onComplete?: BumiCue;
  /** One short step when the page opens. Keep clear of onEnter gestures. */
  step?: WalkStep;
  ver?: number;
};

export type CoursePage = {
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
};

export type CourseRobot = {
  version?: number;
  robot?: string;
  book?: string;
  title: string;
  category?: string;
  description?: string;
  coverPath?: string;
  workName?: string;
  pages: CoursePage[];
};

export type VoiceSegment = {
  file?: string | null;
  text?: string;
  chars?: number;
};

export type CourseVoicePage = {
  index: number;
  textHash?: string;
  segments?: VoiceSegment[];
  success?: VoiceSegment;
  fail?: VoiceSegment;
};

export type CourseVoice = {
  version?: number;
  engine?: string;
  title?: string;
  pages: CourseVoicePage[];
};

export type CourseMeta = {
  book: string;
  lesson: string;
  slug: string;
  title: string;
  href: string;
  cover?: string;
  ready: boolean;
};

export const CUE_LABEL: Record<BumiCue, string> = {
  swing: "挥手",
  cheer: "欢呼",
  shake: "握手",
  tear: "擦泪",
  default: "安静/停止",
};
