import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

// Plain .mjs on purpose: tsc does not load node types for the vite configs. See vite.realistic.d.mts.
// M9-01. Shared by the Studio and yardtest builds. Realistic textures are KTX2 files under the repo-root
// assets/ folder (the transcoder is unhashed, so a three upgrade can leave a stale cached copy); KTX2Loader fetches basis_transcoder.{js,wasm} by fixed name, so they are emitted unhashed.
const BASIS = fileURLToPath(new URL("./node_modules/three/examples/jsm/libs/basis/", import.meta.url));

export function realisticAssets() {
  return {
    name: "slopepack-realistic-assets",
    config: () => ({
      build: { assetsInlineLimit: (file) => (file.endsWith(".ktx2") ? false : undefined) },
      server: { fs: { allow: [".", "../assets"] } }, // not "..": the repo root holds lots/
    }),
    generateBundle() {
      for (const name of ["basis_transcoder.js", "basis_transcoder.wasm"]) {
        this.emitFile({ type: "asset", fileName: `assets/${name}`, source: readFileSync(BASIS + name) });
      }
    },
  };
}
