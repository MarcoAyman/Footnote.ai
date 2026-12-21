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

/**
 * The whole product path through the UI on the synthetic sample lease: new session → upload → ingest → ask (Enter)
 * → the answer's footnote 1 opens its page with the quote marked and the thread drawn; the glass box shows the
 * turn. Review screenshots at 1440 go to FN_SHOTS_DIR (default test-results/shots). The session is deleted after.
 */
test('ask through the UI on the sample lease', async ({ page, request }) => {
  test.setTimeout(420_000);
  const errors: string[] = [];
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()));
  const shots = process.env.FN_SHOTS_DIR ?? 'test-results/shots';
  await page.goto('/app');
  await expect(page.getByRole('heading', { level: 1, name: /Workspace/ })).toBeAttached();
  await page.getByRole('button', { name: '+ New' }).click();
  await expect(page).toHaveURL(/[?&]s=[0-9a-f-]{36}/);
  const sid = new URL(page.url()).searchParams.get('s');
  try {
    await page.getByLabel('Upload a PDF').setInputFiles(new URL('../public/samples/Mietvertrag_Mueller.pdf', import.meta.url).pathname);
    await expect(page.locator('.ws-doc--ok')).toContainText('Mietvertrag_Mueller.pdf', { timeout: 180_000 });

    // Ask. The local 9B model may refuse a question (seen: verify:none_backed when its sentences carry no cites, and
    // `model` not_covered), so up to three questions are asked and the first answered one is checked.
    const box = page.getByRole('textbox', { name: 'Question' });
    let answered = null as null | ReturnType<typeof page.locator>;
    let asked = 0;
    for (const q of ['Mit welcher Frist kann der Mieter kündigen?', 'Wie hoch ist die Kaution und wie kann sie gezahlt werden?', 'Wie hoch ist die monatliche Grundmiete?']) {
      await expect(box).not.toHaveAttribute('aria-disabled', 'true', { timeout: 300_000 });
      await box.fill(q);
      await box.press('Enter');
      const turn = page.locator('.ws-turn').last();
      await expect(page.locator('.ws-turn')).toHaveCount(asked + 1);
      asked += 1;
      await expect(turn).toHaveAttribute('data-status', /answered|partial|refused|failed/, { timeout: 300_000 });
      const status = await turn.getAttribute('data-status');
      expect(['answered', 'partial', 'refused']).toContain(status);
      if (status !== 'refused') {
        answered = turn;
        break;
      }
    }
    expect(answered, 'one of the questions is answered with a verified footnote').not.toBeNull();
    const fn1 = answered!.getByRole('button', { name: /^Footnote 1:/ }).first();
    await fn1.click();
    const ev = page.getByRole('region', { name: 'Evidence' });
    await expect(ev.locator('.ws-page img')).toBeVisible();
    await expect(ev.locator('mark.ws-mark--on').first()).toBeVisible();
    await expect(page.locator('.ws-body .fn-thread path')).toHaveAttribute('d', /^M/);
    await expect(page.getByRole('region', { name: 'Glass box' }).getByRole('heading', { name: /Search · three arms/ })).toBeVisible();
    await page.waitForTimeout(400);
    await page.screenshot({ path: `${shots}/p5-workspace-live-light-1440.png` });
    await page.getByRole('tab', { name: 'Request' }).click();
    await page.screenshot({ path: `${shots}/p5-workspace-live-request-1440.png` });
    await page.getByRole('tab', { name: 'Pipeline' }).click();
    await page.evaluate(() => localStorage.setItem('fn-theme', 'dark'));
    await page.reload();
    await page.locator('.ws-turn[data-status="answered"], .ws-turn[data-status="partial"]').last().getByRole('button', { name: /^Footnote 1:/ }).first().click();
    await expect(ev.locator('mark.ws-mark--on').first()).toBeVisible();
    await page.waitForTimeout(400);
    await page.screenshot({ path: `${shots}/p5-workspace-live-dark-1440.png` });
    await page.evaluate(() => localStorage.setItem('fn-theme', 'light'));
    expect(errors).toEqual([]);
  } finally {
    if (sid) await request.delete(`/api/v1/sessions/${sid}`, { headers: { 'X-Footnote-Client': '1' } });
  }
});
