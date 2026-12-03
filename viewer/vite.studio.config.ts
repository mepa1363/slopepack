import { defineConfig } from "vite";
import solid from "@solidjs/vite-plugin";
import { realisticAssets } from "./vite.realistic.mjs";

export default defineConfig({
  plugins: [solid(), realisticAssets()], // APP-01: solid() compiles the lazy Yard app's .tsx; // M9-02: Studio loads the realistic look lazily, so it emits the transcoder beside its chunks
  worker: { format: "es" }, // M3-11b: the wall-solids worker imports manifold lazily, which an iife worker cannot code-split
  build: {
    outDir: "studio-dist",
    target: "es2022",
    manifest: true,
    rolldownOptions: {
      input: "studio.html",
      output: {
        codeSplitting: {
          // three ships as one chunk (~591 kB minified at r187, core plus module, tree-shaken) so it cannot be split
          // further; the gzip budgets are checked from the manifest by tests/viewer/test_bundle_budget.py. Keeping it in its own chunk leaves app code small and cacheable.
          // three.webgpu.js and three.tsl.js (WebGPURenderer, node materials) load only with the 3D
          // scene, so they get their own lazy chunk and stay out of the initial set.
          groups: [
            // No group for three/examples/jsm/tsl/display (GTAONode): a group named three-post pulled three's core into a
            // statically imported chunk (M2-14). The dynamic import of render/post.ts splits it on its own.
            // camera-controls, three-mesh-bvh and @three.ez/instanced-mesh get no group on purpose (M2-01) for the same reason.
            // No group for src/yard/hud/ either: scene3d imports copy.ts, timebar.ts and look-toggle.ts statically, so a group
            // would drag Solid into the first frame. Solid is reached only through the dynamic entry yard-hud.tsx (M2-15).
            { name: "three", test: /node_modules[\\/]three[\\/]build[\\/]three\.(core|module)\.js$/, priority: 3 },
            { name: "three-webgpu", test: /node_modules[\\/]three[\\/]build[\\/]three\.(webgpu|tsl)\.js$/, priority: 2 },
            // M9-01: KTX2Loader and its helpers are excluded from this catch-all on purpose. A group of their own pulled three's core
            // into a statically imported chunk (a cycle), so they get no group: their dynamic imports (realistic.ts, sky.ts) split them.
            { name: "three", test: /node_modules[\\/]three[\\/](?!examples[\\/]jsm[\\/](loaders[\\/]KTX2Loader|math[\\/]ColorSpaces|libs[\\/](ktx-parse|zstddec)|utils[\\/]WorkerPool))/, priority: 1 },
          ],
        },
      },
    },
  },
});
