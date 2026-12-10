import { defineConfig, type Plugin } from 'vite';
import react from '@vitejs/plugin-react';
import tailwind from '@tailwindcss/vite';
import { localProxy } from './localProxy.ts';

const host = '127.0.0.1';
const port = 5173;
const loopbackGuard: Plugin = {
  name: 'taskflow-loopback',
  configureServer(server) { server.middlewares.use(localProxy); },
  configurePreviewServer(server) { server.middlewares.use(localProxy); },
};

export default defineConfig({
  plugins: [loopbackGuard, react(), tailwind()],
  // The exact-port guard handles every HTTP request, including bad Hosts,
  // with the documented status. Vite's HMR socket is disabled.
  server: { host, port, strictPort: true, cors: false, allowedHosts: true, ws: false, hmr: false },
  preview: { host, port, strictPort: true, cors: false, allowedHosts: true },
});
