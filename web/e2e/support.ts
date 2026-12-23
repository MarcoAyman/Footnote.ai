import AxeBuilder from '@axe-core/playwright';
import { expect, type Page } from '@playwright/test';

export const VIEWS = [
  { path: '/', h1: /Nothing without/ },
  { path: '/app', h1: /Workspace/ },
  { path: '/proof', h1: /The proof page/ },
  { path: '/architecture', h1: /What leaves the machine/ },
  { path: '/corpus', h1: /The library/ },
] as const;

/** Collect console errors and uncaught page errors for the whole test. */
export function watchErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on('console', (m) => {
    if (m.type() === 'error') errors.push(m.text());
  });
  page.on('pageerror', (e) => errors.push(e.message));
  return errors;
}

export async function setTheme(page: Page, theme: 'light' | 'dark') {
  await page.addInitScript((t) => localStorage.setItem('fn-theme', t), theme);
}

export async function openView(page: Page, path: string, h1: RegExp) {
  await page.goto(path);
  await expect(page.getByRole('heading', { level: 1, name: h1 })).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
}

/** axe with the WCAG 2.2 AA rule sets; only serious and critical findings fail. */
export async function seriousAxe(page: Page) {
  // Scroll-triggered GSAP fades set inline opacity between 0 and 1 while they run; axe would measure the text's
  // contrast mid-fade. Wait (up to 5 s) until every inline-styled element is fully shown or fully hidden.
  await page
    .waitForFunction(
      () =>
        [...document.querySelectorAll<HTMLElement>('[style*="opacity"]')].every((el) => {
          const o = parseFloat(getComputedStyle(el).opacity);
          return o === 0 || o === 1;
        }),
      null,
      { timeout: 5000 },
    )
    .catch(() => undefined);
  const res = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']).analyze();
  return res.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => `${v.id} (${v.impact}): ${v.nodes.map((n) => n.target.join(' ')).slice(0, 3).join(', ')}`);
}
