/** Doubao / 探奇 Railway — 听懂；出图仍走 Ideogram（主进程）。 */

export type DoubaoTurn = {
  text_response?: string;
  audio_base64?: string | null;
  requires_drawing?: boolean;
  drawing_prompt?: string;
  draft_prompt?: string;
  stt_empty?: boolean;
  action?: { type?: string; prompt?: string } | null;
};

function headers(token: string, extra?: Record<string, string>): HeadersInit {
  return { "x-device-token": token, Accept: "application/json", ...extra };
}

export function wantsDrawing(data: DoubaoTurn): boolean {
  return Boolean(data.requires_drawing || data.action?.type === "draw" || data.action?.type === "print");
}

export function drawingPromptFromTurn(data: DoubaoTurn): string {
  return (
    (data.drawing_prompt || "").trim() ||
    (data.draft_prompt || "").trim() ||
    (data.action?.prompt || "").trim()
  );
}

function desktop() {
  return typeof window === "undefined" ? null : window.tanqi || null;
}

function asTurn(r: Record<string, unknown>): DoubaoTurn {
  const { ok: _ok, error: _error, ...turn } = r;
  return turn as DoubaoTurn;
}

async function blobToBase64(blob: Blob): Promise<string> {
  const buf = await blob.arrayBuffer();
  const bytes = new Uint8Array(buf);
  let binary = "";
  for (let i = 0; i < bytes.length; i++) binary += String.fromCharCode(bytes[i]);
  return btoa(binary);
}

export async function doubaoChat(api: string, token: string, text: string): Promise<DoubaoTurn> {
  const ipc = desktop();
  if (ipc?.deviceChat) {
    const r = await ipc.deviceChat({ text });
    if (!r.ok) throw new Error(r.error || "对话失败");
    return asTurn(r);
  }
  const res = await fetch(`${api.replace(/\/$/, "")}/api/device/v1/chat`, {
    method: "POST",
    headers: headers(token, { "Content-Type": "application/json" }),
    body: JSON.stringify({ text }),
  });
  if (!res.ok) throw new Error(`对话失败 ${res.status}`);
  return res.json();
}

export async function doubaoVoice(api: string, token: string, wav: Blob): Promise<DoubaoTurn> {
  const ipc = desktop();
  if (ipc?.deviceVoice) {
    const r = await ipc.deviceVoice({ wavBase64: await blobToBase64(wav) });
    if (!r.ok) throw new Error(r.error || "语音失败");
    return asTurn(r);
  }
  const res = await fetch(`${api.replace(/\/$/, "")}/api/device/v1/voice`, {
    method: "POST",
    headers: headers(token, { "Content-Type": "audio/wav" }),
    body: wav,
  });
  if (res.status === 422) throw new Error("SILENT");
  if (!res.ok) throw new Error(`语音失败 ${res.status}`);
  return res.json();
}

export function floatToPcm16(float32: Float32Array): Int16Array {
  const out = new Int16Array(float32.length);
  for (let i = 0; i < float32.length; i++) {
    const s = Math.max(-1, Math.min(1, float32[i]));
    out[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
  }
  return out;
}

export function concatInt16(chunks: Int16Array[]): Int16Array {
  const total = chunks.reduce((n, c) => n + c.length, 0);
  const out = new Int16Array(total);
  let offset = 0;
  for (const c of chunks) {
    out.set(c, offset);
    offset += c.length;
  }
  return out;
}

export function pcm16ToWav(pcm: Int16Array, sampleRate = 16000): Blob {
  const n = pcm.byteLength;
  const buf = new ArrayBuffer(44 + n);
  const v = new DataView(buf);
  const write = (offset: number, s: string) => {
    for (let i = 0; i < s.length; i++) v.setUint8(offset + i, s.charCodeAt(i));
  };
  write(0, "RIFF");
  v.setUint32(4, 36 + n, true);
  write(8, "WAVE");
  write(12, "fmt ");
  v.setUint32(16, 16, true);
  v.setUint16(20, 1, true);
  v.setUint16(22, 1, true);
  v.setUint32(24, sampleRate, true);
  v.setUint32(28, sampleRate * 2, true);
  v.setUint16(32, 2, true);
  v.setUint16(34, 16, true);
  write(36, "data");
  v.setUint32(40, n, true);
  new Int16Array(buf, 44).set(pcm);
  return new Blob([buf], { type: "audio/wav" });
}

export function rms(float32: Float32Array): number {
  let sum = 0;
  for (let i = 0; i < float32.length; i++) sum += float32[i] * float32[i];
  return Math.sqrt(sum / Math.max(1, float32.length));
}

export function playTtsBase64(b64?: string | null): Promise<void> {
  if (!b64) return Promise.resolve();
  return new Promise((resolve) => {
    try {
      const bin = atob(b64);
      const bytes = new Uint8Array(bin.length);
      for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
      const blob = new Blob([bytes], { type: "audio/wav" });
      const url = URL.createObjectURL(blob);
      const audio = new Audio(url);
      audio.onended = () => {
        URL.revokeObjectURL(url);
        resolve();
      };
      audio.onerror = () => {
        URL.revokeObjectURL(url);
        resolve();
      };
      void audio.play().catch(() => resolve());
    } catch {
      resolve();
    }
  });
}
