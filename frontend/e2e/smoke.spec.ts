import { expect, test } from '@playwright/test';

import { mockCoreApi } from './helpers/api-mocks';

test.beforeEach(async ({ page }) => {
  await mockCoreApi(page);
});

test('стартовый экран Mini App', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'MP AutoListing' })).toBeVisible();
  await expect(page).toHaveTitle('MP AutoListing — Карточки для маркетплейсов');
  await expect(page.getByText('Загрузка каталога')).toBeVisible();
  await expect(page.getByText('Форматы: PDF, CSV')).toBeVisible();
});

test('переключение локали интерфейса', async ({ page }) => {
  await page.goto('/');
  await page.getByText('EN', { exact: true }).click();
  await expect(
    page.getByRole('heading', { name: 'Upload your catalog or price list' }),
  ).toBeVisible();
  await page.getByText('中文', { exact: true }).click();
  await expect(page.getByRole('heading', { name: '上传商品目录或价格表' })).toBeVisible();
  await page.getByText('RU', { exact: true }).click();
  await expect(
    page.getByRole('heading', { name: 'Загрузите каталог или прайс-лист' }),
  ).toBeVisible();
});

test('навигация Загрузка ↔ Админка', async ({ page }) => {
  await page.goto('/');
  await page.getByText('Дашборд', { exact: true }).click();
  await expect(page.getByText('Мониторинг обработок')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Показать загрузки' })).toHaveCount(0);
  await expect(page.getByLabel('Токен доступа')).toHaveCount(0);

  await page.getByText('Мастер', { exact: true }).click();
  await expect(
    page.getByRole('heading', { name: 'Загрузите каталог или прайс-лист' }),
  ).toBeVisible();
});

test('прямой вход на /admin', async ({ page }) => {
  await page.goto('/admin');
  await expect(page.getByText('Мониторинг обработок')).toBeVisible();
});
