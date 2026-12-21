import { expect, test } from '@playwright/test';
import { AskResponse, Health, ProvidersResponse } from '../src/api/schemas';

/**
 * Opt-in live check: the dev server proxies /api to the real local API. Health and providers must match the
 * contract, and one real question is asked on local Ollama over the library (stateless /ask).
 * The workspace builder extends this to ask through the UI once the chat lands.
 */
test('health and providers through the dev proxy match the contract', async ({ request }) => {
  const health = Health.parse(await (await request.get('/api/v1/health')).json());
  expect(['ok', 'degraded']).toContain(health.status);
  const providers = ProvidersResponse.safeParse(await (await request.get('/api/v1/providers')).json());
  expect(providers.success, 'GET /providers matches ProvidersResponse').toBe(true);
});

test('one real question on local Ollama', async ({ request }) => {
  const res = await request.post('/api/v1/ask', {
    headers: { 'X-Footnote-Client': '1' },
    data: { question: 'Bis wann muss bei einem Wohnraummietverhältnis ordentlich gekündigt werden?', provider: 'ollama' },
  });
  expect(res.status()).toBe(200);
  const turn = AskResponse.parse(await res.json());
  expect(['answered', 'partial', 'refused']).toContain(turn.status);
  if (turn.status !== 'refused') expect(turn.citations.length).toBeGreaterThan(0);
});

test('the console loads in live mode without console errors', async ({ page }) => {
  const errors: string[] = [];
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()));
  await page.goto('/app');
  await expect(page.getByRole('heading', { level: 1, name: /Workspace/ })).toBeAttached();
  await expect(page.locator('.fn-chip').first()).toContainText('Live');
  expect(errors).toEqual([]);
});
