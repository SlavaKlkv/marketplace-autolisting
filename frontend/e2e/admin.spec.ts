import { expect, test } from '@playwright/test';

import { fixtures, mockCoreApi } from './helpers/api-mocks';

test.beforeEach(async ({ page }) => {
  await mockCoreApi(page);
  await page.goto('/');
  await page.getByText('Оператор', { exact: true }).click();
});

test('загрузка списка задач и открытие диагностики', async ({ page }) => {
  await page.getByLabel('Токен доступа').fill('e2e-token');
  await page.getByRole('button', { name: 'Показать загрузки' }).click();

  await expect(page.getByText(fixtures.jobId)).toBeVisible();
  await expect(page.getByText('Не удалось обработать')).toBeVisible();
  await expect(page.getByText('stage timeout', { exact: true })).toBeVisible();

  await page.getByRole('button', { name: fixtures.jobId, exact: true }).click();

  await expect(page.getByText('Детали загрузки')).toBeVisible();
  await expect(page.getByText('parse', { exact: true })).toBeVisible();
  await expect(page.getByText('TIMEOUT', { exact: true })).toBeVisible();
  await expect(page.getByText('Попытка 1')).toBeVisible();
  await expect(page.getByText(/10\.00 USD/)).toBeVisible();
  await expect(page.getByRole('button', { name: 'Повторить с ошибками' })).toBeVisible();
});
