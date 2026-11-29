import { defineConfig } from "vite";

export default defineConfig({
  build: {
    outDir: "studio-dist",
    target: "es2022",
    rolldownOptions: { input: "studio.html" },
  },
});
