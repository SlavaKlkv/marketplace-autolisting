import { expect, test } from '@playwright/test';

import { fixtures, mockCoreApi } from './helpers/api-mocks';

test.beforeEach(async ({ page }) => {
  await mockCoreApi(page);
  await page.goto('/');
});

test('загрузка задачи показывает прогресс, список карточек и сравнение', async ({ page }) => {
  await page.getByText('Открыть другую загрузку').click();
  await page.getByLabel('Код загрузки').fill(fixtures.jobId);
  await page.getByRole('button', { name: 'Открыть', exact: true }).click();

  await expect(page.getByText('READY_FOR_REVIEW')).toBeVisible();
  await expect(page.getByText('100%')).toBeVisible();
  await expect(page.getByText(/E2E Товар · v1/)).toBeVisible();

  await expect(page.getByText('Сравнение')).toBeVisible();
  await expect(page.getByText('E2E Product')).toBeVisible();
  await expect(page.getByText('Описание e2e')).toBeVisible();
  await expect(page.getByText('Готовность к публикации')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Одобрить', exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Отклонить', exact: true })).toBeVisible();
});

test('форма загрузки принимает инструкции и показывает лимиты', async ({ page }) => {
  await expect(page.getByText(/до 256 МБ/)).toBeVisible();
  await page.getByLabel('Пояснения к обработке').fill('без внешнего поиска');
  await expect(page.getByLabel('Пояснения к обработке')).toHaveValue('без внешнего поиска');
  await expect(page.getByRole('button', { name: 'Отправить файлы' })).toBeVisible();
});
