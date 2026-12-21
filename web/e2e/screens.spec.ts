import { test } from '@playwright/test';
import { VIEWS, openView, setTheme } from './support';

/**
 * Review screenshots of the story shell (not baselines: those are generated in the Playwright Docker image, C6).
 * Runs only with FN_SHOTS=1 (`npm run shots`); writes to FN_SHOTS_DIR (default test-results/shots).
 */
test.skip(!process.env.FN_SHOTS, 'set FN_SHOTS=1 to take review screenshots');

const dir = process.env.FN_SHOTS_DIR ?? 'test-results/shots';

for (const theme of ['light', 'dark'] as const) {
  test(`story ${theme} at 1440`, async ({ page }, info) => {
    test.skip(info.project.name !== 'desktop', 'desktop only');
    await setTheme(page, theme);
    await openView(page, '/', /Nothing without/);
    await page.screenshot({ path: `${dir}/p5a-story-${theme}-1440.png` });
    await page.screenshot({ path: `${dir}/p5a-story-${theme}-1440-full.png`, fullPage: true });
  });
}

for (const v of VIEWS.slice(1)) {
  test(`${v.path} light at 1440`, async ({ page }, info) => {
    test.skip(info.project.name !== 'desktop', 'desktop only');
    await setTheme(page, 'light');
    await openView(page, v.path, v.h1);
    await page.screenshot({ path: `${dir}/p5a-view-${v.path.slice(1)}-light-1440.png` });
  });
}
