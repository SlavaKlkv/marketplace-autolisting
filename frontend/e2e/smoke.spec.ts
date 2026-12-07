import { expect, test } from '@playwright/test';

import { mockCoreApi } from './helpers/api-mocks';

test.beforeEach(async ({ page }) => {
  await mockCoreApi(page);
});

test('стартовый экран Mini App', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'MP AutoListing' })).toBeVisible();
  await expect(page.getByText('Загрузка каталога')).toBeVisible();
  await expect(page.getByText('PDF', { exact: true })).toBeVisible();
  await expect(page.getByText('CSV', { exact: true })).toBeVisible();
});

test('переключение локали интерфейса', async ({ page }) => {
  await page.goto('/');
  await page.getByText('EN', { exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Upload catalog' })).toBeVisible();
  await page.getByText('中文', { exact: true }).click();
  await expect(page.getByRole('heading', { name: '上传目录' })).toBeVisible();
  await page.getByText('RU', { exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Загрузка каталога' })).toBeVisible();
});

test('навигация Загрузка ↔ Админка', async ({ page }) => {
  await page.goto('/');
  await page.getByText('Админка').click();
  await expect(page.getByText('Панель оператора')).toBeVisible();
  await expect(page.getByLabel('Токен доступа')).toBeVisible();

  await page.getByText('Загрузка').click();
  await expect(page.getByText('Загрузка каталога')).toBeVisible();
});

test('прямой вход на /admin', async ({ page }) => {
  await page.goto('/admin');
  await expect(page.getByText('Панель оператора')).toBeVisible();
});
