import { expect, test } from '@playwright/test';
import { openView, seriousAxe, watchErrors } from './support';

test('proof: no recorded run yet, dashes in every table, links to the pre-registration', async ({ page }) => {
  const errors = watchErrors(page);
  await openView(page, '/proof', /The proof page/);
  await expect(page.getByText('No recorded run yet').first()).toBeVisible();
  const heads = await page.locator('.hcard__v').allTextContents();
  expect(heads.length).toBe(3);
  expect(heads.every((t) => t.replace(/Local: not measured/, '').trim() === '—')).toBe(true);
  await expect(page.getByRole('link', { name: /PREREGISTRATION/ })).toHaveAttribute('href', /testset-de_v1-frozen/);
  const body = await page.locator('body').innerText();
  for (const old of ['0.84', '66/66', '13/13']) expect(body).not.toContain(old);
  expect(await seriousAxe(page)).toEqual([]);
  expect(errors).toEqual([]);
});
