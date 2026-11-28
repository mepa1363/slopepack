import { defineConfig } from "vite";

export default defineConfig({
  build: {
    target: "es2022",
    outDir: "dist-spatial",
    lib: {
      entry: "src/spatial-renderer.ts",
      formats: ["iife"],
      name: "SlopePackSpatial",
      fileName: () => "spatial.js",
    },
  },
});
