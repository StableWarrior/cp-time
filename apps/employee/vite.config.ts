import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { themeScript } from '../../packages/ui/src/theme-script.ts';
export default defineConfig({
  plugins: [
    react(),
    {
      name: 'cp-theme',
      transformIndexHtml() {
        return [{ tag: 'script', children: themeScript, injectTo: 'head-prepend' }];
      },
    },
  ],
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: {
      '/api': {
        target: process.env.CP_TIME_API_PROXY || 'http://localhost:8080',
        changeOrigin: false,
      },
      '/management': { target: 'http://127.0.0.1:3000', changeOrigin: false, ws: true },
    },
  },
  build: { outDir: 'dist' },
});
