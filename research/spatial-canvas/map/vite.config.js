import { defineConfig } from 'vite';
export default defineConfig({
  base: '/context/',
  server: { fs: { allow: ['..'] } },
  build: { target: 'es2022', chunkSizeWarningLimit: 1800 },
});
