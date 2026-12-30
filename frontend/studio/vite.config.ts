import { defineConfig } from 'vite';
import vue from '@vitejs/plugin-vue';
import { fileURLToPath } from 'node:url';
// server.py scans forward when its port is busy, so a second instance beside a
// running one does not answer on 8765. AMPILOT_API_PORT points the dev proxy at
// whichever port it actually bound.
const api = `http://127.0.0.1:${process.env.AMPILOT_API_PORT || 8765}`;
export default defineConfig({
  root: fileURLToPath(new URL('.', import.meta.url)), base: '/studio/', plugins: [vue()],
  build: { outDir: '../studio-dist', emptyOutDir: true, sourcemap: true },
  // allowedHosts: true only relaxes Vite's dev-server Host-header check (DNS
  // rebinding protection); it never applies to the built app, which the real
  // deployment serves from uvicorn (backend/server.py), not this dev server.
  server: { host: '127.0.0.1', allowedHosts: true, proxy: { '/public': api, '/api': { target: api, changeOrigin: true, configure(proxy) { proxy.on('proxyReq', request => { request.setHeader('origin', api); }); } } } },
});
