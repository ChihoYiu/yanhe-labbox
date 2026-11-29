import { fileURLToPath, URL } from 'node:url';
import react from '@vitejs/plugin-react';
import { defineConfig, loadEnv, type Plugin } from 'vite';
import { parseEnv } from './src/config/env.schema';

/**
 * 构建期校验环境变量：缺关键变量时直接中断，而不是把坏配置带进产物。
 */
function envGuard(): Plugin {
  return {
    name: 'labbox:env-guard',
    config(_config, { mode }) {
      const raw = loadEnv(mode, process.cwd(), 'VITE_');
      const result = parseEnv(raw);
      if (!result.ok) {
        throw new Error(result.error);
      }
    },
  };
}

export default defineConfig({
  plugins: [react(), envGuard()],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  // 临时公网联调：允许 Cloudflare Quick Tunnel 的随机域名访问 dev/preview。
  server: {
    allowedHosts: ['.trycloudflare.com'],
  },
  preview: {
    allowedHosts: ['.trycloudflare.com'],
  },
});