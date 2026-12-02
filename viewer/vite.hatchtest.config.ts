import { defineConfig } from "vite";

// The estimate-hatch pixel test page (tests/viewer/test_hatch_pixels.py). Built on its own, so it
// never counts against the Studio budgets and is never part of the Studio bundle.
export default defineConfig({
  base: "./",
  build: {
    outDir: "hatchtest-dist",
    target: "es2022",
    rolldownOptions: { input: "hatchtest.html" },
  },
});
