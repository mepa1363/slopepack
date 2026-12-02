import { defineConfig } from "vite";

// The M0-05 bake-off page. Built on its own, so it never counts against the Studio budgets.
export default defineConfig({
  base: "./",
  build: {
    outDir: "bakeoff-dist",
    target: "es2022",
    rolldownOptions: { input: "bakeoff.html" },
  },
});
