import { defineConfig } from "vite";

export default defineConfig({
  build: {
    outDir: "studio-dist",
    target: "es2022",
    rolldownOptions: {
      input: "studio.html",
      output: {
        codeSplitting: {
          // three ships as one ES module (~526 kB minified, tree-shaken) so it cannot be split
          // further (ceiling enforced by bundle-budget.json); keeping it in its own chunk leaves app code small and cacheable.
          groups: [{ name: "three", test: /node_modules[\\/]three[\\/]/ }],
        },
      },
    },
  },
});
