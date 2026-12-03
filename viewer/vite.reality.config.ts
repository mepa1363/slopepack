import { defineConfig } from "vite";

// The M8-02 reality view. Built on its own (like the bake-off page), so Spark never counts against the
// Studio budgets and Studio's initial set never contains it (tests/viewer/test_yard_reality.py).
export default defineConfig({
  base: "./",
  build: {
    outDir: "reality-dist",
    target: "es2022",
    manifest: true,
    rolldownOptions: { input: "reality.html" },
  },
});
