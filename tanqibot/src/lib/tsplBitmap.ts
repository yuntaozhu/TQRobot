/** Pack a binarized canvas into TSPL BITMAP bytes (MSB first, 1 = black). */

export type TsplBitmap = {
  widthBytes: number;
  height: number;
  bitmapBase64: string;
};

function loadImage(src: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error("图片无法加载"));
    img.src = src;
  });
}

export async function imageToTsplBitmap(
  src: string,
  maxWidthDots = 576
): Promise<TsplBitmap> {
  const img = await loadImage(src);
  const scale = Math.min(1, maxWidthDots / Math.max(1, img.width));
  const width = Math.max(8, Math.floor((img.width * scale) / 8) * 8);
  const height = Math.max(8, Math.round(img.height * (width / img.width)));
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("无法创建画布");
  ctx.fillStyle = "#ffffff";
  ctx.fillRect(0, 0, width, height);
  ctx.drawImage(img, 0, 0, width, height);
  const { data } = ctx.getImageData(0, 0, width, height);
  const widthBytes = width / 8;
  const out = new Uint8Array(widthBytes * height);
  const threshold = 180;
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      const i = (y * width + x) * 4;
      const avg = 0.299 * data[i] + 0.587 * data[i + 1] + 0.114 * data[i + 2];
      if (avg < threshold) {
        const byteIndex = y * widthBytes + (x >> 3);
        out[byteIndex] |= 0x80 >> (x & 7);
      }
    }
  }
  let binary = "";
  for (let i = 0; i < out.length; i++) binary += String.fromCharCode(out[i]);
  return { widthBytes, height, bitmapBase64: btoa(binary) };
}
