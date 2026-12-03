import { defineConfig } from "vite";

export default defineConfig({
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
            // Lazy-only group (M2): must only ever be dynamically imported, or it joins the first-frame set.
            // camera-controls, three-mesh-bvh and @three.ez/instanced-mesh get no group on purpose: a group
            // pulled three's core into a statically imported chunk (M2-01); their dynamic imports split them.
            { name: "three-post", test: /node_modules[\\/]three[\\/]examples[\\/]jsm[\\/]tsl[\\/]display[\\/]/, priority: 4 },
            // M9-01: KTX2Loader and its libs, loaded only with the realistic look. Without this group they fall into "three".
            { name: "three-realistic", test: /node_modules[\\/]three[\\/]examples[\\/]jsm[\\/](loaders[\\/]KTX2Loader|math[\\/]ColorSpaces|libs[\\/](ktx-parse|zstddec)|utils[\\/]WorkerPool)/, priority: 5 },
            { name: "three", test: /node_modules[\\/]three[\\/]build[\\/]three\.(core|module)\.js$/, priority: 3 },
            { name: "three-webgpu", test: /node_modules[\\/]three[\\/]build[\\/]three\.(webgpu|tsl)\.js$/, priority: 2 },
            { name: "three", test: /node_modules[\\/]three[\\/]/, priority: 1 },
          ],
        },
      },
    },
  },
});
