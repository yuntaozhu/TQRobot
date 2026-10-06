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
};

export type ClassroomPatch = Omit<Partial<ClassroomConfig>, "printer"> & {
  printer?: Partial<ClassroomConfig["printer"]>;
};

export type TanqiApi = {
  connectBumi: () => Promise<{
    ok: boolean;
    reused?: boolean;
    error?: string;
    logs?: string[];
    state?: BumiStateLike;
  }>;
  bumiFetch: (payload: {
    method?: string;
    path: string;
    body?: unknown;
    timeoutMs?: number;
  }) => Promise<{ ok: boolean; status?: number; data?: any; error?: string }>;
  procLogs: () => Promise<string[]>;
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
