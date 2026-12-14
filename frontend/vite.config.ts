import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

const backendProxyTarget = process.env.VITE_BACKEND_PROXY_TARGET || 'http://localhost:8000';
const s3ProxyTarget = process.env.VITE_S3_PROXY_TARGET || 'http://127.0.0.1:9000';
const s3ProxyHost = new URL(process.env.VITE_S3_PUBLIC_ENDPOINT || 'http://127.0.0.1:9000').host;

export default defineConfig({
  plugins: [react()],
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (!id.includes('node_modules')) {
            return;
          }
          if (id.includes('@mantine')) {
            return 'mantine';
          }
          if (id.includes('@tanstack/react-query')) {
            return 'react-query';
          }
          if (id.includes('react-dom') || /\/node_modules\/react\//.test(id)) {
            return 'react';
          }
        },
      },
    },
  },
  server: {
    host: '0.0.0.0',
    port: 5173,
    allowedHosts: ['.trycloudflare.com', '.slvklkv.com', 'localhost', '127.0.0.1'],
    proxy: {
      '/api': {
        target: backendProxyTarget,
        changeOrigin: true,
      },
      '/health': {
        target: backendProxyTarget,
        changeOrigin: true,
      },
      '/s3': {
        target: s3ProxyTarget,
        changeOrigin: false,
        headers: {
          Host: s3ProxyHost,
        },
        rewrite: (path) => path.replace(/^\/s3/, ''),
      },
    },
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/test-setup.ts'],
    exclude: ['node_modules', 'dist', 'e2e'],
  },
});
