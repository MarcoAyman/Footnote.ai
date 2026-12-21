import { defineConfig } from '@playwright/test';

/**
 * make web-live-check (opt-in, never in CI): the Vite dev server in live mode against the real local API
 * (`make dev` running, Ollama up). Asks one real question.
 */
export default defineConfig({
  testDir: 'e2e-live',
  outputDir: 'test-results/live',
  timeout: 240_000,
  reporter: [['list']],
  use: { baseURL: 'http://127.0.0.1:5184/', trace: 'retain-on-failure' },
  webServer: {
    command: 'npm run dev',
    url: 'http://127.0.0.1:5184/',
    reuseExistingServer: true,
    timeout: 60_000,
  },
  projects: [{ name: 'desktop', use: { browserName: 'chromium', viewport: { width: 1440, height: 900 } } }],
});
