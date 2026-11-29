import { propertySource } from "./property-source.js";
import { defineConfig, loadEnv } from "vite";
import { fileURLToPath } from "node:url";
export default defineConfig(({ mode }) => ({
  plugins: [
    propertySource(
      loadEnv(mode, fileURLToPath(new URL(".", import.meta.url)), "SLOPEPACK_")
        .SLOPEPACK_PROPERTY_FILE,
    ),
  ],
  build: {
    rollupOptions: {
      input: {
        canvas: fileURLToPath(new URL("./index.html", import.meta.url)),
        property: fileURLToPath(new URL("./property.html", import.meta.url)),
        park: fileURLToPath(new URL("./park.html", import.meta.url)),
      },
    },
  },
  resolve: { dedupe: ["three", "react", "react-dom", "@sparkjsdev/spark"] },
  server: {
    fs: { allow: [fileURLToPath(new URL("../../../", import.meta.url))] },
    proxy: { "/context/": "http://127.0.0.1:4178" },
  },
  optimizeDeps: {
    include: [
      "@sparkjsdev/spark",
      "three",
      "react",
      "react-dom/client",
      "@excalidraw/excalidraw",
      "tldraw",
      "robust-segment-intersect",
      "polygon-clipping",
      "simplify-js",
    ],
  },
}));
