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
          groups: [{ name: "three", test: /node_modules[\\/]three[\\/]/ }],
        },
      },
    },
  },
});
