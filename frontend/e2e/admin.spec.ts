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
  await expect(page.getByRole('button', { name: 'Повторить неуспешные' })).toBeVisible();

  await page.getByRole('tab', { name: /Пайплайн/ }).click();
  await expect(page.getByText('parse', { exact: true })).toBeVisible();
  await expect(page.getByText('TIMEOUT', { exact: true })).toBeVisible();
  await expect(page.getByText('Попытка 1')).toBeVisible();

  await page.getByRole('tab', { name: /Данные/ }).click();
  await expect(page.getByText(/10 USD/)).toBeVisible();
});

test('правая панель деталей скроллится сама, страница не растёт под неё', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 520 });
  await page.getByRole('button', { name: 'Показать загрузки' }).click();
  await page.getByRole('button', { name: fixtures.jobId }).click();
  await expect(page.getByText('Детали загрузки')).toBeVisible();

  const detail = page.locator('.mp-admin-side-detail');
  await expect(detail).toBeVisible();
  const before = await detail.evaluate((el) => ({
    overflowY: getComputedStyle(el).overflowY,
    clientHeight: el.clientHeight,
    scrollHeight: el.scrollHeight,
  }));

  expect(before.overflowY).toBe('auto');
  // Панель ограничена высотой вьюпорта, а не растёт по содержимому.
  expect(before.clientHeight).toBeLessThanOrEqual(600);
  expect(before.scrollHeight).toBeGreaterThan(before.clientHeight);

  await detail.evaluate((el) => {
    el.scrollTop = 200;
  });
  const after = await detail.evaluate((el) => el.scrollTop);
  expect(after).toBeGreaterThan(0);

  // После конца панели колесо продолжает прокручивать страницу (скролл-цепочка не блокируется).
  const overscroll = await detail.evaluate((el) => getComputedStyle(el).overscrollBehaviorY);
  expect(overscroll).toBe('auto');
  await detail.evaluate((el) => {
    el.scrollTop = el.scrollHeight;
  });
  const box = await detail.boundingBox();
  expect(box).not.toBeNull();
  const scrollBefore = await page.evaluate(() => window.scrollY);
  await page.mouse.move(box!.x + box!.width / 2, box!.y + 100);
  for (let i = 0; i < 10; i += 1) {
    await page.mouse.wheel(0, 300);
    await page.waitForTimeout(30);
  }
  const scrollAfter = await page.evaluate(() => window.scrollY);
  expect(scrollAfter).toBeGreaterThan(scrollBefore);

  // Колесо над левым списком загрузок тоже прокручивает страницу (у списка своего скролла нет).
  const list = page.locator('.mp-admin-workspace > :first-child');
  const listBox = await list.boundingBox();
  expect(listBox).not.toBeNull();
  await page.mouse.move(listBox!.x + listBox!.width / 2, listBox!.y + 40);
  await page.mouse.wheel(0, -300);
  await page.waitForTimeout(60);
  const scrollAfterList = await page.evaluate(() => window.scrollY);
  expect(scrollAfterList).toBeLessThan(scrollAfter);
});

test('открытие загрузки из дашборда в Мастере', async ({ page }) => {
  await page.getByRole('button', { name: 'Показать загрузки' }).click();
  await page.getByRole('button', { name: fixtures.jobId }).click();
  await expect(page.getByText('Детали загрузки')).toBeVisible();

  await page.getByRole('button', { name: 'Открыть в мастере' }).click();

  await expect(page).toHaveURL(/\/?job_id=/);
  await expect(page.getByRole('heading', { name: 'Проверка карточек' })).toBeVisible();
});
