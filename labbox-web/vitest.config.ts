import { fileURLToPath, URL } from 'node:url';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    restoreMocks: true,
    // This machine runs the API/model processes too; serial files avoid worker OOM.
    fileParallelism: false,
    maxWorkers: 1,
    env: {
      VITE_API_BASE_URL: 'http://localhost:8787',
      VITE_DATA_SOURCE: 'mock',
      VITE_DEMO_MODE: 'true',
      VITE_AUTH_MODE: 'none',
      VITE_MOCK_FAILURE_RATE: '0',
    },
  },
});
