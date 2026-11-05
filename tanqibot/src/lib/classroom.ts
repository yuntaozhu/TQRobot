import type { ClassroomConfig, ClassroomPatch, PrinterPort } from "@/lib/electron";

const FALLBACK: ClassroomConfig = {
  printer: { port: "", baud: 115200, density: 8, paperWidthMm: 80, continuous: true, language: "escpos" },
  tanqiApi: "https://tanqibot.up.railway.app",
  deviceToken: "tanqibot-pad",
  ideogramApiKey:
    "lShslcYHjJMCnvCZiDRspmv5SrQWsK7ijocKcnJOun_REMTjfA3Jj9SFHENALXWTwomVDT49Mriv5MImexViMw",
  bumiCmdPack: "hy0",
};

function desktop(): NonNullable<Window["tanqi"]> | null {
  return typeof window === "undefined" ? null : window.tanqi || null;
}

export async function loadClassroom(): Promise<ClassroomConfig> {
  const api = desktop();
  if (!api?.getClassroom) return FALLBACK;
  const r = await api.getClassroom();
  return r.config || FALLBACK;
}

export async function saveClassroom(partial: ClassroomPatch): Promise<ClassroomConfig> {
  const api = desktop();
  if (!api?.saveClassroom) return { ...FALLBACK, ...partial, printer: { ...FALLBACK.printer, ...(partial.printer || {}) } };
  const r = await api.saveClassroom(partial);
  if (!r.ok || !r.config) throw new Error(r.error || "保存失败");
  return r.config;
}

export async function listPrinterPorts(): Promise<PrinterPort[]> {
  const api = desktop();
  if (!api?.listPrinterPorts) return [];
  const r = await api.listPrinterPorts();
  if (!r.ok) throw new Error(r.error || "扫不到串口");
  return r.ports || [];
}

export async function printerTest() {
  const api = desktop();
  if (!api?.printerTest) throw new Error("请用 tanqiBot 桌面端打开（浏览器里打不了蓝牙串口）");
  const r = await api.printerTest();
  if (!r.ok) throw new Error(r.error || "测试页失败");
  return r;
}

export async function printerPrint(payload: {
  widthBytes: number;
  height: number;
  bitmapBase64: string;
  title?: string;
}) {
  const api = desktop();
  if (!api?.printerPrint) throw new Error("请用 tanqiBot 桌面端打开");
  const r = await api.printerPrint(payload);
  if (!r.ok) throw new Error(r.error || "打印失败");
  return r;
}

export async function generateLineArt(prompt: string, seed?: number): Promise<string> {
  const api = desktop();
  if (!api?.generateImage) throw new Error("请用 tanqiBot 桌面端出图");
  const r = await api.generateImage({ prompt, seed });
  if (!r.ok || !r.dataUrl) throw new Error(r.error || "出图失败");
  return r.dataUrl;
}

export async function imageToDataUrl(src: string): Promise<string> {
  if (src.startsWith("data:")) return src;
  const api = desktop();
  if (api?.fetchDataUrl) {
    const r = await api.fetchDataUrl(src);
    if (r.ok && r.dataUrl) return r.dataUrl;
  }
  return src;
}
