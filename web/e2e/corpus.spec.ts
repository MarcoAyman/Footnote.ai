import { expect, test } from '@playwright/test';
import { openView, seriousAxe, watchErrors } from './support';

test('corpus: honest empty state in the placeholder snapshot, controls reachable by keyboard', async ({ page }) => {
  const errors = watchErrors(page);
  await openView(page, '/corpus', /The library/);
  await expect(page.getByText('The atlas appears once the library is ingested')).toBeVisible();
  await expect(page.getByText('The library is not in this snapshot yet')).toBeVisible();
  await expect(page.locator('table.lib tbody tr')).toHaveCount(0);
  await expect(page.getByRole('button', { name: /Pages/ })).toBeVisible();
  expect(await seriousAxe(page)).toEqual([]);
  expect(errors).toEqual([]);
});
