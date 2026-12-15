import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { defineConfig, loadEnv } from 'vite';

/* Served under /data/ on Brain's origin. In development the page is on 5195 and `/brain` (the forwarded Data API,
   the engine API and devbrain's development sign-in) and `/api` (Brain's auth routes) go to devbrain on 8021. */
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '');
  const target = env.VITE_PROXY_TARGET || 'http://127.0.0.1:8021';
  return {
    base: '/data/',
    plugins: [react(), tailwindcss()],
    server: {
      port: 5195,
      strictPort: true,
      proxy: {
        '/brain': { target, changeOrigin: false },
        '/api': { target, changeOrigin: false },
      },
    },
    preview: { port: 5195 },
    build: {
      rollupOptions: {
        output: {
          manualChunks(id) {
            if (/[\\/]node_modules[\\/](react|react-dom|scheduler|react-router|react-router-dom|@remix-run[\\/]router)[\\/]/.test(id)) return 'react';
            if (/[\\/]node_modules[\\/](echarts|zrender)[\\/]/.test(id)) return 'charts';
            if (/[\\/]node_modules[\\/](zod|@tanstack)[\\/]/.test(id)) return 'finance-data';
            return undefined;
          },
        },
      },
    },
  };
});
