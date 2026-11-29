// Run the separately distributed WASI CLI with only the experiment scratch directory mapped.
import { readFileSync } from "node:fs";
import { createHash } from "node:crypto";
import { WASI } from "node:wasi";
const [binary, scratch, ...args] = process.argv.slice(2);
const bytes = readFileSync(binary);
if (
  createHash("sha256").update(bytes).digest("hex") !==
  "4aea9652b7f6f59937321e9af24d1770ed9d4e0aea586af4f20bc054a06ec39e"
)
  throw Error("Expected pinned Whitebox WASI 0.7.4");
const wasi = new WASI({
  version: "preview1",
  args: ["whitebox", ...args],
  preopens: { "/work": scratch },
});
const { instance } = await WebAssembly.instantiate(
  bytes,
  wasi.getImportObject(),
);
process.exitCode = wasi.start(instance);
console.error(
  JSON.stringify({
    peak_rss_kib: process.resourceUsage().maxRSS,
    linear_memory_bytes: instance.exports.memory.buffer.byteLength,
  }),
);
