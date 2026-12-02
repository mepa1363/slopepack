import { defineConfig } from "vite";

// The WebGPU device-loss test page (tests/viewer/test_webgpu_loss.py). Built on its own, so it
// never counts against the Studio budgets and is never part of the Studio bundle.
export default defineConfig({
  base: "./",
  build: {
    outDir: "losstest-dist",
    target: "es2022",
    rolldownOptions: { input: "losstest.html" },
  },
});
