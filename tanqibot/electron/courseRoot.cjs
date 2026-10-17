const fs = require("fs");
const path = require("path");
const http = require("http");

const DEFAULT_ROOT = "C:\\course";

const MIME = {
  ".html": "text/html; charset=utf-8",
  ".js": "application/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".mp3": "audio/mpeg",
  ".mp4": "video/mp4",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".webp": "image/webp",
  ".gif": "image/gif",
  ".svg": "image/svg+xml",
  ".md": "text/markdown; charset=utf-8",
};

function courseRoot() {
  return process.env.TANQI_COURSE_ROOT || DEFAULT_ROOT;
}

/** Pad 安装包默认读 C:\course；本机 electron:dev 默认仍用内置 public/tqcourse */
function shouldPreferDiskCourse(isPackaged) {
  if (process.env.TANQI_USE_DISK_COURSE === "1") return true;
  if (process.env.TANQI_USE_DISK_COURSE === "0") return false;
  return Boolean(isPackaged);
}

function safeJoin(root, rel) {
  const base = path.normalize(root);
  const full = path.normalize(path.join(base, rel || "."));
  if (!full.startsWith(base)) return null;
  return full;
}

function listCatalog() {
  const root = courseRoot();
  const books = [];
  if (!fs.existsSync(root)) {
    return { ok: true, root, books: [], error: `课程目录不存在: ${root}` };
  }
  const bookDirs = fs
    .readdirSync(root, { withFileTypes: true })
    .filter((d) => d.isDirectory())
    .map((d) => d.name)
    .sort((a, b) => a.localeCompare(b, "zh-CN"));

  for (const bookName of bookDirs) {
    const bookPath = path.join(root, bookName);
    const lessons = [];
    for (const ent of fs.readdirSync(bookPath, { withFileTypes: true })) {
      if (!ent.isDirectory()) continue;
      const lessonPath = path.join(bookPath, ent.name);
      const hasRobot = fs.existsSync(path.join(lessonPath, "courserobot.json"));
      const hasCourse = fs.existsSync(path.join(lessonPath, "course.json"));
      const hasResource = fs.existsSync(path.join(lessonPath, "resource"));
      if (!hasRobot && !hasCourse && !hasResource) continue;
      let title = ent.name;
      try {
        const j = JSON.parse(
          fs.readFileSync(path.join(lessonPath, hasRobot ? "courserobot.json" : "course.json"), "utf8")
        );
        if (j.title) title = j.title;
      } catch (_) {}
      const coverCandidates = ["resource/作品图.png", "resource/导入.png", "resource/零件.png"];
      let cover = "";
      for (const c of coverCandidates) {
        if (fs.existsSync(path.join(lessonPath, c))) {
          cover = c;
          break;
        }
      }
      lessons.push({
        book: bookName,
        lesson: ent.name,
        title,
        cover,
        href: `/courses/play/?book=${encodeURIComponent(bookName)}&lesson=${encodeURIComponent(ent.name)}`,
        ready: hasRobot || hasCourse,
        needsPack: !(hasRobot || hasCourse),
      });
    }
    lessons.sort((a, b) => a.lesson.localeCompare(b.lesson, "zh-CN"));
    books.push({ id: bookName, label: bookName, open: lessons.length > 0, lessons });
  }
  return { ok: true, root, books };
}

function startCourseServer() {
  const root = courseRoot();
  return new Promise((resolve, reject) => {
    const server = http.createServer((req, res) => {
      try {
        let urlPath = decodeURIComponent((req.url || "/").split("?")[0]);
        if (urlPath.startsWith("/")) urlPath = urlPath.slice(1);
        const file = safeJoin(root, urlPath);
        if (!file || !fs.existsSync(file) || !fs.statSync(file).isFile()) {
          res.statusCode = 404;
          res.end("not found");
          return;
        }
        const ext = path.extname(file).toLowerCase();
        res.setHeader("Content-Type", MIME[ext] || "application/octet-stream");
        res.setHeader("Access-Control-Allow-Origin", "*");
        fs.createReadStream(file).on("error", () => {
          res.statusCode = 500;
          res.end("read error");
        }).pipe(res);
      } catch (e) {
        res.statusCode = 500;
        res.end(String(e));
      }
    });
    server.listen(0, "127.0.0.1", () => {
      const addr = server.address();
      resolve({ port: addr && addr.port, root });
    });
    server.on("error", reject);
  });
}

module.exports = {
  courseRoot,
  listCatalog,
  startCourseServer,
  safeJoin,
  shouldPreferDiskCourse,
};
