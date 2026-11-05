const fs = require("fs");

/**
 * Parse a single HTTP Range header value for bytes.
 * @returns {{ start: number, end: number } | { unsatisfiable: true } | null}
 */
function parseRange(rangeHeader, size) {
  if (!rangeHeader || typeof rangeHeader !== "string" || size <= 0) return null;
  // Chromium typically sends one range: bytes=start-end | bytes=start- | bytes=-suffix
  const m = /^bytes=(\d*)-(\d*)$/i.exec(rangeHeader.trim().split(",")[0].trim());
  if (!m) return null;
  const hasStart = m[1] !== "";
  const hasEnd = m[2] !== "";
  if (!hasStart && !hasEnd) return null;

  let start;
  let end;
  if (!hasStart) {
    const suffix = Number(m[2]);
    if (!Number.isFinite(suffix) || suffix <= 0) return { unsatisfiable: true };
    start = Math.max(0, size - suffix);
    end = size - 1;
  } else {
    start = Number(m[1]);
    end = hasEnd ? Number(m[2]) : size - 1;
    if (!Number.isFinite(start) || start < 0 || start >= size) return { unsatisfiable: true };
    if (!Number.isFinite(end) || end < start) return { unsatisfiable: true };
    end = Math.min(end, size - 1);
  }
  return { start, end };
}

/**
 * Stream a local file with Accept-Ranges / 206 Partial Content so Chromium can seek MP4/MP3.
 * @param {import("http").IncomingMessage} req
 * @param {import("http").ServerResponse} res
 * @param {string} filePath
 * @param {string} contentType
 * @param {Record<string, string>} [extraHeaders]
 */
function sendFileWithRange(req, res, filePath, contentType, extraHeaders) {
  let size;
  try {
    size = fs.statSync(filePath).size;
  } catch (_) {
    res.statusCode = 404;
    res.end("not found");
    return;
  }

  if (extraHeaders) {
    for (const [k, v] of Object.entries(extraHeaders)) {
      res.setHeader(k, v);
    }
  }
  res.setHeader("Content-Type", contentType || "application/octet-stream");
  res.setHeader("Accept-Ranges", "bytes");
  res.setHeader("Access-Control-Allow-Origin", "*");
  res.setHeader("Access-Control-Expose-Headers", "Content-Range, Accept-Ranges, Content-Length");
  res.setHeader("Access-Control-Allow-Headers", "Range");

  if (req.method === "OPTIONS") {
    res.statusCode = 204;
    res.end();
    return;
  }

  if (req.method === "HEAD") {
    res.statusCode = 200;
    res.setHeader("Content-Length", String(size));
    res.end();
    return;
  }

  const range = parseRange(req.headers.range, size);
  if (range && range.unsatisfiable) {
    res.statusCode = 416;
    res.setHeader("Content-Range", `bytes */${size}`);
    res.end();
    return;
  }

  const onStreamError = () => {
    try {
      if (!res.headersSent) res.statusCode = 500;
      res.end();
    } catch (_) {
      /* ignore */
    }
  };

  if (range && "start" in range) {
    const { start, end } = range;
    const chunkSize = end - start + 1;
    res.statusCode = 206;
    res.setHeader("Content-Range", `bytes ${start}-${end}/${size}`);
    res.setHeader("Content-Length", String(chunkSize));
    fs.createReadStream(filePath, { start, end }).on("error", onStreamError).pipe(res);
    return;
  }

  res.statusCode = 200;
  res.setHeader("Content-Length", String(size));
  fs.createReadStream(filePath).on("error", onStreamError).pipe(res);
}

module.exports = {
  parseRange,
  sendFileWithRange,
};
