import { expect, test } from '@playwright/test';

test('стартовый экран Mini App отображается', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Marketplace AutoListing' })).toBeVisible();
});
