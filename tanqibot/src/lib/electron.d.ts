export type PrinterPort = { path: string; label: string };

export type ClassroomConfig = {
  printer: {
    port: string;
    baud: number;
    density: number;
    paperWidthMm: number;
    continuous: boolean;
    language: "escpos" | "tspl";
  };
  tanqiApi: string;
  deviceToken: string;
  ideogramApiKey: string;
  /** Doubao seed-tts-2.0 API key — same voice as course MP3s. */
  doubaoTtsApiKey?: string;
  /** Walk DDS axes pack: z0x | hy0 | x0z */
  bumiCmdPack?: "z0x" | "hy0" | "x0z";
};

export type ClassroomPatch = Omit<Partial<ClassroomConfig>, "printer"> & {
  printer?: Partial<ClassroomConfig["printer"]>;
};

export type TanqiApi = {
  connectBumi: (payload?: { restart?: boolean }) => Promise<{
    ok: boolean;
    reused?: boolean;
    error?: string;
    logs?: string[];
    state?: BumiStateLike;
    pack?: string;
  }>;
  bumiFetch: (payload: {
    method?: string;
    path: string;
    body?: unknown;
    timeoutMs?: number;
  }) => Promise<{ ok: boolean; status?: number; data?: any; error?: string }>;
  procLogs: () => Promise<string[]>;
  appendLog: (payload: {
    tag?: string;
    message: string;
  }) => Promise<{ ok: boolean; file?: string; dir?: string; error?: string }>;
  logInfo: () => Promise<{ ok: boolean; dir?: string | null; file?: string | null }>;
  courseInfo: () => Promise<{
    ok: boolean;
    root?: string;
    baseUrl?: string;
    /** true = Pad 安装包读 C:\\course；false = 本机开发用内置 public/tqcourse */
    preferDisk?: boolean;
    isPackaged?: boolean;
    logDir?: string | null;
    logFile?: string | null;
    catalog?: {
      ok?: boolean;
      root?: string;
      books?: Array<{
        id: string;
        label: string;
        open: boolean;
        lessons: Array<{
          book: string;
          lesson: string;
          title: string;
          cover?: string;
          href: string;
          ready: boolean;
        }>;
      }>;
      error?: string;
    };
    error?: string;
  }>;
  listCourses: () => Promise<{
    ok: boolean;
    root?: string;
    books?: Array<{
      id: string;
      label: string;
      open: boolean;
      lessons: Array<{
        book: string;
        lesson: string;
        title: string;
        cover?: string;
        href: string;
        ready: boolean;
      }>;
    }>;
    error?: string;
  }>;
  getClassroom: () => Promise<{ ok: boolean; config?: ClassroomConfig; error?: string }>;
  saveClassroom: (
    partial: ClassroomPatch
  ) => Promise<{ ok: boolean; config?: ClassroomConfig; error?: string }>;
  listPrinterPorts: () => Promise<{ ok: boolean; ports?: PrinterPort[]; error?: string }>;
  printerTest: () => Promise<{ ok: boolean; port?: string; bytes?: number; error?: string }>;
  printerPrint: (payload: {
    widthBytes: number;
    height: number;
    bitmapBase64: string;
    title?: string;
  }) => Promise<{ ok: boolean; error?: string }>;
  generateImage: (payload: {
    prompt: string;
    seed?: number;
  }) => Promise<{ ok: boolean; dataUrl?: string; error?: string }>;
  fetchDataUrl: (url: string) => Promise<{ ok: boolean; dataUrl?: string; error?: string }>;
  deviceChat: (payload: { text: string }) => Promise<{
    ok: boolean;
    error?: string;
    text_response?: string;
    audio_base64?: string | null;
    requires_drawing?: boolean;
    drawing_prompt?: string;
    draft_prompt?: string;
    action?: { type?: string; prompt?: string } | null;
  }>;
  deviceVoice: (payload: { wavBase64: string }) => Promise<{
    ok: boolean;
    error?: string;
    text_response?: string;
    audio_base64?: string | null;
    requires_drawing?: boolean;
    drawing_prompt?: string;
    draft_prompt?: string;
    stt_empty?: boolean;
    action?: { type?: string; prompt?: string } | null;
  }>;
  /** M6: synthesize welcome MP3 with course Doubao voice (天才童声). */
  synthesizeWelcome: (payload: {
    text?: string;
    force?: boolean;
  }) => Promise<{
    ok: boolean;
    error?: string;
    mp3Base64?: string;
    cached?: boolean;
    engine?: string;
    speaker?: string;
    text?: string;
    bytes?: number;
  }>;
  setWindowFullscreen: (payload: {
    fullscreen: boolean;
  }) => Promise<{ ok: boolean; fullscreen?: boolean; error?: string }>;
  getWindowFullscreen: () => Promise<{ ok: boolean; fullscreen?: boolean; error?: string }>;
  onWindowFullscreen: (
    handler: (data: { fullscreen?: boolean }) => void
  ) => () => void;
};

type BumiStateLike = {
  ok?: boolean;
  connected?: boolean;
  mode?: number;
  frames?: number;
};

declare global {
  interface Window {
    tanqi?: TanqiApi;
  }
}

export {};
