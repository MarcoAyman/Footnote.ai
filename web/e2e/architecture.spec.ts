import { expect, test } from '@playwright/test';
import { openView, seriousAxe, setTheme, watchErrors } from './support';

test('architecture: the switch lights the wire and the model stages; the pipeline is keyboard-reachable', async ({ page }) => {
  const errors = watchErrors(page);
  await openView(page, '/architecture', /What leaves the machine/);
  await expect(page.locator('.wire')).toContainText('Nothing crosses this line.');
  await page.getByRole('radio', { name: 'Cloud · NVIDIA' }).click();
  await expect(page.locator('.arch-view')).toHaveAttribute('data-provider', 'nvidia');
  await expect(page.locator('.wire')).toContainText('model requests cross');
  await expect(page.locator('.pn--model .pn__cloud').first()).toBeVisible();

  const q7 = page.getByRole('button', { name: /^Q7 Generate/ });
  await q7.focus();
  await page.keyboard.press('Enter');
  await expect(q7).toHaveAttribute('aria-pressed', 'true');
  await expect(page.locator('.pd')).toContainText('Cloud: this request goes to NVIDIA');
  expect(await seriousAxe(page)).toEqual([]);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(0);
  expect(errors).toEqual([]);
});

test('architecture: #encryption opens at the key chain; the limits table names the journal-file limit', async ({ page }) => {
  await page.goto('/architecture#encryption');
  await expect(page.getByRole('heading', { level: 2, name: /Encrypted in the app/ })).toBeInViewport();
  await expect(page.locator('table.limits')).toContainText('unlinked, not zeroed');
  await expect(page.locator('.col--enc').first()).toContainText('enc');
});

for (const theme of ['light', 'dark'] as const) {
  test(`architecture shots (${theme})`, async ({ page }, info) => {
    test.skip(!process.env.FN_SHOTS, 'set FN_SHOTS=1 to take review screenshots');
    const dir = process.env.FN_SHOTS_DIR ?? 'test-results/shots';
    const w = info.project.name === 'desktop' ? 1440 : 390;
    await setTheme(page, theme);
    await openView(page, '/architecture', /What leaves the machine/);
    await page.screenshot({ path: `${dir}/p5b-arch-${theme}-${w}.png` });
    await page.screenshot({ path: `${dir}/p5b-arch-${theme}-${w}-full.png`, fullPage: true });
    await page.getByRole('radio', { name: 'Cloud · NVIDIA' }).click();
    await page.locator('.pipes').scrollIntoViewIfNeeded();
    await page.screenshot({ path: `${dir}/p5b-arch-${theme}-${w}-cloud.png` });
  });
}
