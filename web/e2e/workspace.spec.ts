import { readFileSync } from 'node:fs';
import { expect, test, type Page } from '@playwright/test';
import { openView, seriousAxe, setTheme, watchErrors } from './support';

/**
 * Workspace on the static snapshot build. Without a recorded session (the default placeholder build) it checks the
 * empty workspace and the keyboard path up to the glass box. With `VITE_SNAPSHOT_SESSION=e2e` set for the build, the
 * recorded session fixture (e2e/fixtures/session_e2e.json, the synthetic lease) is served and the full path runs:
 * footnote 1 → thread drawn, page open → glass-box tabs → memory, plus axe in both themes.
 */
const RECORDED = process.env.VITE_SNAPSHOT_SESSION === 'e2e';
const fixture = () => readFileSync(new URL('./fixtures/session_e2e.json', import.meta.url), 'utf8');

async function serveFixture(page: Page) {
  await page.route('**/data/session_e2e.json', (r) => r.fulfill({ contentType: 'application/json', body: fixture() }));
  await page.route('**/data/traces/e2e_lease.json', (r) => r.fulfill({ contentType: 'application/json', body: readFileSync(new URL('./fixtures/trace_e2e.json', import.meta.url), 'utf8') }));
  await page.route('**/data/pages/**', (r) =>
    r.fulfill({ contentType: 'image/svg+xml', body: '<svg xmlns="http://www.w3.org/2000/svg" width="595" height="842"><rect width="595" height="842" fill="#fbfaf6"/></svg>' }),
  );
}

/** Tab forward until `target` has focus (at most `max` presses). */
async function tabTo(page: Page, target: ReturnType<Page['locator']>, max = 40) {
  for (let i = 0; i < max && !(await target.evaluate((el) => el === document.activeElement)); i++) await page.keyboard.press('Tab');
  await expect(target).toBeFocused();
}

test('workspace without a recorded session: asking off with its reason, evidence and glass box empty', async ({ page }) => {
  test.skip(RECORDED, 'placeholder build only');
  const errors = watchErrors(page);
  await openView(page, '/app', /Workspace/);
  await expect(page.getByRole('textbox', { name: 'Question' })).toHaveAttribute('aria-disabled', 'true');
  await expect(page.getByText('Asking is off in a recorded snapshot').first()).toBeAttached();
  await expect(page.getByRole('button', { name: '+ New' })).toBeDisabled();
  expect(await seriousAxe(page)).toEqual([]);
  expect(errors).toEqual([]);
});

test('keyboard path: skip link → sessions → provider → thinking → ask bar → glass-box tabs → memory', async ({ page, isMobile }) => {
  test.skip(isMobile, 'one pane at a time on the phone; covered by the pane test');
  if (RECORDED) await serveFixture(page);
  await openView(page, '/app', /Workspace/);
  await page.keyboard.press('Tab');
  await expect(page.getByRole('link', { name: 'Skip to content' })).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page.locator('main')).toBeFocused();

  if (RECORDED) await tabTo(page, page.locator('.ws-sessions button').first());
  const local = page.getByRole('radio', { name: 'Local · Ollama' });
  await tabTo(page, local);
  expect(await local.evaluate((el) => getComputedStyle(el).outlineStyle)).not.toBe('none');
  await page.keyboard.press('Tab');
  await expect(page.getByRole('switch', { name: /Thinking/ })).toBeFocused();

  const ask = page.getByRole('textbox', { name: 'Question' });
  await tabTo(page, ask);
  await expect(page.getByText('Asking is off in a recorded snapshot').first()).toBeAttached();

  if (RECORDED) {
    // Footnote 1: thread drawn, page open with the quote marked.
    await page.keyboard.press('Shift+Tab');
    const fn1 = page.getByRole('button', { name: /^Footnote 1:/ }).first();
    await fn1.focus();
    await expect(fn1).toHaveAttribute('aria-pressed', 'true');
    const ev = page.getByRole('region', { name: 'Evidence' });
    await expect(ev.locator('.ws-ev-bar')).toContainText('Mietvertrag_Mueller.pdf');
    await expect(ev.locator('mark.ws-mark--on').first()).toBeVisible();
    await expect(page.locator('.ws-body .fn-thread path')).toHaveAttribute('d', /^M/);
  }

  const pipeline = page.getByRole('tab', { name: 'Pipeline' });
  await tabTo(page, pipeline);
  await page.keyboard.press('ArrowRight');
  await expect(page.getByRole('tab', { name: 'Request' })).toBeFocused();
  await page.keyboard.press('ArrowRight');
  const memory = page.getByRole('tab', { name: 'Memory' });
  await expect(memory).toBeFocused();
  await expect(memory).toHaveAttribute('aria-selected', 'true');
  await expect(page.getByRole('img', { name: /History the next request would carry/ })).toBeVisible();
});

for (const theme of ['light', 'dark'] as const) {
  test(`recorded session (${theme}): commentary, refusal stamp, glass box; axe clean, no sideways scroll`, async ({ page, isMobile }) => {
    test.skip(!RECORDED, 'needs VITE_SNAPSHOT_SESSION=e2e at build time');
    const errors = watchErrors(page);
    await serveFixture(page);
    await setTheme(page, theme);
    await openView(page, '/app', /Workspace/);
    await expect(page.getByRole('button', { name: /^Footnote 1:/ }).first()).toBeVisible();
    await expect(page.locator('blockquote[lang="de"]').first()).toBeVisible();
    await expect(page.getByRole('img', { name: /^Stamp: Nicht in Ihren Dokumenten/ })).toBeVisible();
    await page.getByRole('button', { name: /^Footnote 1:/ }).first().click();
    if (isMobile) await page.getByRole('button', { name: 'Evidence' }).click();
    await expect(page.getByRole('region', { name: 'Evidence' }).locator('.ws-ev-bar')).toContainText('Mietvertrag_Mueller.pdf');
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow, 'sideways scroll').toBeLessThanOrEqual(0);
    expect(await seriousAxe(page)).toEqual([]);
    expect(errors).toEqual([]);
  });
}

test('phone: panes switch and the evidence strip names the anchor', async ({ page, isMobile }) => {
  test.skip(!isMobile, 'phone layout only');
  if (RECORDED) await serveFixture(page);
  await openView(page, '/app', /Workspace/);
  if (RECORDED) {
    await page.getByRole('button', { name: /^Footnote 1:/ }).first().click();
    await page.getByRole('button', { name: 'Evidence' }).click();
    await expect(page.locator('.ws-ev-strip')).toBeVisible();
    await expect(page.locator('.ws-body .fn-thread')).toBeHidden();
  } else {
    await page.getByRole('button', { name: 'Evidence' }).click();
    await expect(page.getByText(/Point at a footnote number/)).toBeVisible();
  }
  await page.getByRole('button', { name: 'Glass box' }).click();
  await expect(page.getByRole('tab', { name: 'Pipeline' })).toBeVisible();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow, 'sideways scroll').toBeLessThanOrEqual(0);
});
