import { defineConfig } from "vite";
export default defineConfig({
  resolve: { dedupe: ["three", "maplibre-gl"] },
  build: { target: "esnext" },
  server: { host: "127.0.0.1" },
});
