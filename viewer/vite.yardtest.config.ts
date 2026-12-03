import { defineConfig } from "vite";
import solid from "@solidjs/vite-plugin";
import { realisticAssets } from "./vite.realistic.mjs";

// The shared Yard Designer test page (tests/viewer/yardtest.py). Built on its own, so it never
// counts against the Studio budgets. Each M2 task adds a case under src/yard/testpage/cases/.
export default defineConfig({
  base: "./",
  plugins: [solid(), realisticAssets()],
  worker: { format: "es" }, // the solids worker imports manifold lazily, which an iife worker cannot code-split
  build: {
    outDir: "yardtest-dist",
    target: "es2022",
    rolldownOptions: { input: "yardtest.html" },
  },
});
