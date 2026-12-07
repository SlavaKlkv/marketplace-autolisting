import { expect, test } from '@playwright/test';

import { fixtures, mockCoreApi } from './helpers/api-mocks';

test.beforeEach(async ({ page }) => {
  await mockCoreApi(page);
  await page.goto('/');
  await page.getByText('Админка').click();
});

test('загрузка списка задач и открытие диагностики', async ({ page }) => {
  await page.getByLabel('Токен доступа').fill('e2e-token');
  await page.getByRole('button', { name: 'Показать загрузки' }).click();

  await expect(page.getByText(fixtures.jobId)).toBeVisible();
  await expect(page.getByText(/FAILED · ERROR/)).toBeVisible();

  await page.getByRole('button', { name: 'Открыть' }).first().click();

  await expect(page.getByText('Детали загрузки')).toBeVisible();
  await expect(page.getByText(/parse · FAILED · attempt 1 · TIMEOUT/)).toBeVisible();
  await expect(page.getByText(/10\.00 USD/)).toBeVisible();
  await expect(page.getByRole('button', { name: 'Повторить с ошибками' })).toBeVisible();
});
