import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(__dirname, "..");
const exe = path.resolve(root, "../dist-autoip/BumiServer-High/BumiServer-High.exe");
if (!fs.existsSync(exe)) {
  console.error("M0 FAIL: missing", exe);
  console.error("Rebuild with: packaging\\rebuild_bumiserver.cmd");
  process.exit(1);
}
const st = fs.statSync(exe);
console.log("M0 OK: BumiServer-High.exe", exe, "bytes=", st.size, "mtime=", st.mtime.toISOString());
