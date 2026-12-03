// Asset pipeline (spec §9.3, ADR 0029 decision 4): source models -> optimised GLB + assets/manifest.json.
//   node scripts/assets/build.mjs [--src assets/src] [--out assets] [--size 1024] [--no-optimize]
// Each source model `<name>.gltf|.glb` needs a sidecar `<name>.<ext>.meta.json` with
// { licence, source_url, author, category, tier }. A model without a licence is refused.
// Optimising runs `gltf-transform optimize --compress meshopt --texture-compress ktx2`, which needs
// @gltf-transform/cli and the `toktx` binary (KTX-Software) on a dev machine. This script never
// downloads them: if they are missing it stops and says so. `--no-optimize` copies the file as it is
// (used by the tests, which run offline). CI only checks the manifest (tests/yard/test_assets_manifest.py).
import { createHash } from "node:crypto";
import { copyFileSync, existsSync, mkdirSync, readFileSync, readdirSync, statSync, writeFileSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { basename, dirname, extname, join, relative, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const arg = (name, fallback) => { const i = process.argv.indexOf(name); return i < 0 ? fallback : process.argv[i + 1]; };
const flag = (name) => process.argv.includes(name);
const src = resolve(arg("--src", join(here, "../../../assets/src")));
const out = resolve(arg("--out", join(here, "../../../assets")));
const size = arg("--size", "1024");
const optimize = !flag("--no-optimize");
if (!optimize && !process.argv.includes("--out")) { console.error("assets: --no-optimize needs an explicit --out, so it cannot overwrite the real manifest"); process.exit(1); }
const CATEGORIES = ["props", "plants", "sounds", "textures", "fonts"];
const TIERS = ["low", "medium", "high"];

const fail = (msg) => { console.error(`assets: ${msg}`); process.exit(1); };

function* walk(dir) {
  if (!existsSync(dir)) return;
  for (const name of readdirSync(dir).sort()) {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) yield* walk(p);
    else if ([".gltf", ".glb", ".ogg"].includes(extname(p))) yield p;
  }
}

/** Triangles in a glTF/GLB: indexed primitives count indices/3, others the position count/3 (triangle mode only). */
function triangles(file) {
  const buf = readFileSync(file);
  let json;
  if (extname(file) === ".glb") {
    const len = buf.readUInt32LE(12);
    json = JSON.parse(buf.subarray(20, 20 + len).toString("utf8"));
  } else json = JSON.parse(buf.toString("utf8"));
  let n = 0;
  for (const mesh of json.meshes ?? []) {
    for (const p of mesh.primitives ?? []) {
      if ((p.mode ?? 4) !== 4) continue;
      const acc = json.accessors[p.indices ?? p.attributes.POSITION];
      n += Math.floor(acc.count / 3);
    }
  }
  return n;
}

function run(cmd, args) {
  const r = spawnSync(cmd, args, { stdio: "inherit" });
  if (r.error || r.status !== 0) fail(`\`${cmd} ${args.slice(0, 2).join(" ")}\` failed${r.error ? `: ${r.error.message}` : ""}`);
}

function haveTool(cmd, args) {
  const r = spawnSync(cmd, args, { stdio: "ignore" });
  return !r.error && r.status === 0;
}

if (optimize) {
  if (!haveTool("npx", ["--no-install", "gltf-transform", "--version"])) fail("@gltf-transform/cli is not installed (npm i -D @gltf-transform/cli on a dev machine; this script never downloads it)");
  if (!haveTool("toktx", ["--version"])) fail("`toktx` (KTX-Software) is not installed; KTX2 textures need it. Install it on a dev machine; this script never downloads it");
}

const assets = [];
const ids = new Set();
for (const file of walk(src)) {
  const metaPath = `${file}.meta.json`;
  if (!existsSync(metaPath)) fail(`${relative(src, file)} has no ${basename(metaPath)} sidecar: a licence is required`);
  const meta = JSON.parse(readFileSync(metaPath, "utf8"));
  if (!meta.licence) fail(`${relative(src, file)}: the sidecar has no licence`);
  if (!String(meta.source_url ?? "").startsWith("https://")) fail(`${relative(src, file)}: the sidecar needs an https source_url`);
  if (!CATEGORIES.includes(meta.category)) fail(`${relative(src, file)}: category must be one of ${CATEGORIES.join(", ")}`);
  if (!TIERS.includes(meta.tier)) fail(`${relative(src, file)}: tier must be one of ${TIERS.join(", ")}`);
  const stem = basename(file, extname(file));
  if (ids.has(`${meta.category}/${stem}`)) fail(`${relative(src, file)}: duplicate id ${meta.category}/${stem}`);
  ids.add(`${meta.category}/${stem}`);
  const audio = extname(file) === ".ogg";
  const ext = optimize && !audio ? ".glb" : extname(file);
  const rel = `${meta.category}/${stem}${ext}`;
  const dest = join(out, rel);
  mkdirSync(dirname(dest), { recursive: true });
  if (optimize && !audio) run("npx", ["--no-install", "gltf-transform", "optimize", file, dest, "--compress", "meshopt", "--texture-compress", "ktx2", "--texture-size", size]);
  else copyFileSync(file, dest);
  const data = readFileSync(dest);
  assets.push({
    id: `${meta.category}/${stem}`, path: rel, sha256: createHash("sha256").update(data).digest("hex"), bytes: data.length,
    triangles: audio ? 0 : triangles(dest), licence: meta.licence, source_url: meta.source_url, author: meta.author ?? null, category: meta.category, tier: meta.tier,
  });
}
mkdirSync(out, { recursive: true });
// Texture and HDRI records come from scripts/assets/placeholders.py (or the real KTX2 fetch), not from
// this model build: keep them, so writing the manifest never drops them.
const manifestPath = join(out, "manifest.json");
const kept = existsSync(manifestPath) ? JSON.parse(readFileSync(manifestPath, "utf8")).assets.filter((a) => a.category === "textures") : [];
const all = [...assets, ...kept].sort((a, b) => (a.path < b.path ? -1 : 1));
writeFileSync(manifestPath, JSON.stringify({ version: 1, assets: all }, null, 2) + "\n");
console.log(`assets: ${assets.length} written to ${out}`);
