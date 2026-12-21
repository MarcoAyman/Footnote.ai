/// <reference types="vitest/config" />
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import react from '@vitejs/plugin-react';
import { defineConfig, type Plugin } from 'vite';

/**
 * Dev-only MSW worker (`npm run dev:mock`). The worker script is served straight from the installed msw package,
 * so it always matches the library version and never lands in public/ or in the static build.
 */
function mswWorker(): Plugin {
  return {
    name: 'footnote-msw-worker',
    apply: 'serve',
    configureServer(server) {
      const path = createRequire(import.meta.url).resolve('msw/mockServiceWorker.js');
      server.middlewares.use('/mockServiceWorker.js', (_req, res) => {
        res.setHeader('Content-Type', 'text/javascript');
        res.end(readFileSync(path));
      });
    },
  };
}

export default defineConfig({
  plugins: [react(), mswWorker()],
  // Absolute base: routes may nest (/app?s=...), and the static snapshot build is served from a host root.
  base: '/',
  server: {
    host: '127.0.0.1',
    port: 5184,
    strictPort: true,
    // changeOrigin rewrites Host to 127.0.0.1:8040, which is on the API's Host allow-list (contract: security rules).
    proxy: { '/api': { target: 'http://127.0.0.1:8040', changeOrigin: true } },
  },
  // The preview serves the static snapshot build only: no proxy, so nothing can reach a backend by accident.
  preview: { host: '127.0.0.1', port: 4184, strictPort: true, proxy: {} },
  build: { outDir: 'dist', manifest: true, sourcemap: false, target: 'es2023' },
  test: {
    environment: 'jsdom',
    include: ['src/**/*.test.{ts,tsx}'],
    setupFiles: ['src/test/setup.ts'],
    css: false,
  },
});
