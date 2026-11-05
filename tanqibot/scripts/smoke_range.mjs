import { createRequire } from "module";
const require = createRequire(import.meta.url);
const { parseRange } = require("../electron/httpRange.cjs");

function assert(cond, msg) {
  if (!cond) throw new Error(msg);
}

assert(JSON.stringify(parseRange("bytes=0-99", 1000)) === '{"start":0,"end":99}', "r1");
assert(JSON.stringify(parseRange("bytes=100-", 1000)) === '{"start":100,"end":999}', "r2");
assert(JSON.stringify(parseRange("bytes=-200", 1000)) === '{"start":800,"end":999}', "r3");
assert(parseRange("bytes=2000-3000", 1000).unsatisfiable, "r4");
assert(parseRange(undefined, 1000) === null, "r5");
console.log("parseRange ok");
