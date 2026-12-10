import { expect, test } from '@playwright/test';

import { fixtures, mockCoreApi } from './helpers/api-mocks';

test.beforeEach(async ({ page }) => {
  await mockCoreApi(page);
  await page.goto('/');
});

test('загрузка задачи показывает прогресс, список карточек и сравнение', async ({ page }) => {
  await page.getByText('Открыть по id загрузки').click();
  await page.getByLabel('ID загрузки', { exact: true }).fill(fixtures.jobId);
  await page.getByRole('button', { name: 'Открыть', exact: true }).click();

  await expect(page.getByRole('heading', { name: 'Проверка карточек' })).toBeVisible();
  await expect(page.getByText('100%')).toBeVisible();
  await page.getByRole('button', { name: /E2E Товар/ }).click();
  await expect(page.getByRole('textbox', { name: 'Название', exact: true })).toHaveValue(
    'E2E Товар',
  );
  await page.getByRole('button', { name: '← Назад к списку', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Проверка карточек' })).toBeVisible();
  await page.getByRole('button', { name: /E2E Товар/ }).click();
  await expect(page.getByRole('textbox', { name: 'Название', exact: true })).toHaveValue(
    'E2E Товар',
  );

  await expect(page.getByText('Оригинал', { exact: true })).toBeVisible();
  await expect(page.getByText('E2E Product')).toBeVisible();
  await expect(page.getByRole('textbox', { name: 'Описание', exact: true })).toHaveValue(
    'Описание e2e',
  );
  await expect(page.getByText('Готовность к публикации')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Одобрить карточку', exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Отклонить', exact: true })).toBeVisible();
});

test('форма загрузки принимает инструкции и показывает лимиты', async ({ page }) => {
  await expect(page.getByText(/до 256 МБ/)).toBeVisible();
  await page.getByText('Добавить пожелания к карточкам (необязательно)').click();
  await page.getByLabel('Пожелания к карточкам').fill('без внешнего поиска');
  await expect(page.getByLabel('Пожелания к карточкам')).toHaveValue('без внешнего поиска');
  await expect(page.getByRole('button', { name: 'Создать карточки' })).toBeVisible();
});
