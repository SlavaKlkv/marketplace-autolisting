import { expect, test } from '@playwright/test';

import { fixtures, mockCoreApi } from './helpers/api-mocks';

test.beforeEach(async ({ page }) => {
  await mockCoreApi(page);
  await page.goto('/');
  await page.getByText('Дашборд', { exact: true }).click();
});

test('загрузка списка задач и открытие диагностики', async ({ page }) => {
  await page.getByRole('button', { name: 'Показать загрузки' }).click();

  await expect(page.getByText(fixtures.jobId)).toBeVisible();
  await expect(page.getByText('Не удалось обработать')).toBeVisible();
  await expect(page.getByText('stage timeout', { exact: true })).toBeVisible();

  await page.getByRole('button', { name: fixtures.jobId }).click();

  await expect(page.getByText('Детали загрузки')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Повторить с ошибками' })).toBeVisible();

  await page.getByRole('tab', { name: /Пайплайн/ }).click();
  await expect(page.getByText('parse', { exact: true })).toBeVisible();
  await expect(page.getByText('TIMEOUT', { exact: true })).toBeVisible();
  await expect(page.getByText('Попытка 1')).toBeVisible();

  await page.getByRole('tab', { name: /Данные/ }).click();
  await expect(page.getByText(/10\.00 USD/)).toBeVisible();
});

test('открытие загрузки из дашборда в Мастере', async ({ page }) => {
  await page.getByRole('button', { name: 'Показать загрузки' }).click();
  await page.getByRole('button', { name: fixtures.jobId }).click();
  await expect(page.getByText('Детали загрузки')).toBeVisible();

  await page.getByRole('button', { name: 'Открыть в мастере' }).click();

  await expect(page).toHaveURL(/\/?job_id=/);
  await expect(page.getByRole('heading', { name: 'Проверка карточек' })).toBeVisible();
});
