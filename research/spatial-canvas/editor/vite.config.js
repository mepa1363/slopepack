import { defineConfig } from "vite";
import { fileURLToPath } from "node:url";
export default defineConfig({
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
});
