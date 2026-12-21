import { setupWorker } from 'msw/browser';
import { handlers } from './handlers';

/** Dev only (`npm run dev:mock`): placeholder API answers in the browser. Unhandled requests pass through. */
export async function startMockWorker() {
  await setupWorker(...handlers).start({ onUnhandledRequest: 'bypass', quiet: true });
}
