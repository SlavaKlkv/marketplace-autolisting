import { expect, test } from '@playwright/test';

import { fixtures, mockCoreApi } from './helpers/api-mocks';

test.beforeEach(async ({ page }) => {
  await mockCoreApi(page);
  await page.goto('/');
  await page.getByText('Дашборд', { exact: true }).click();
});

test('загрузка списка задач и открытие диагностики', async ({ page }) => {
  const card = page.getByRole('button', { name: fixtures.jobId });
  await expect(card).toBeVisible();
  await expect(card.getByText('Не удалось обработать')).toBeVisible();
  await expect(card.getByText('stage timeout', { exact: true })).toBeVisible();

  await card.click();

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
  await expect(page.getByText(fixtures.jobId)).toBeVisible();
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
  await page.evaluate(() => window.scrollTo(0, 0));
  await detail.evaluate((el) => {
    el.scrollTop = el.scrollHeight;
  });
  const box = await detail.boundingBox();
  expect(box).not.toBeNull();
  const scrollBefore = await page.evaluate(() => window.scrollY);
  const pageMaxBefore = await page.evaluate(
    () => document.documentElement.scrollHeight - window.innerHeight,
  );
  expect(pageMaxBefore).toBeGreaterThan(scrollBefore);
  await page.mouse.move(box!.x + box!.width / 2, box!.y + 100);
  for (let i = 0; i < 10; i += 1) {
    await page.mouse.wheel(0, 300);
    await page.waitForTimeout(30);
  }
  const scrollAfter = await page.evaluate(() => window.scrollY);
  expect(scrollAfter).toBeGreaterThan(scrollBefore);

  // Левая колонка в master-detail тоже имеет собственный скролл: колесо над ней
  // листает только список загрузок, не трогая правую панель и страницу.
  const list = page.locator('.mp-admin-jobs-column');
  await expect(list).toBeVisible();
  await list.evaluate((el) => {
    el.scrollIntoView({ block: 'start' });
    el.scrollTop = 0;
  });
  const listBefore = await list.evaluate((el) => ({
    overflowY: getComputedStyle(el).overflowY,
    clientHeight: el.clientHeight,
    scrollHeight: el.scrollHeight,
  }));
  expect(listBefore.overflowY).toBe('auto');
  expect(listBefore.scrollHeight).toBeGreaterThan(listBefore.clientHeight);

  const listBox = await list.boundingBox();
  expect(listBox).not.toBeNull();
  const detailTopBeforeList = await detail.evaluate((el) => el.scrollTop);
  await page.mouse.move(listBox!.x + listBox!.width / 2, listBox!.y + 250);
  await page.mouse.wheel(0, 300);
  await page.waitForTimeout(80);
  // Колесо над колонкой двигает именно её, а не правую панель деталей.
  expect(await list.evaluate((el) => el.scrollTop)).toBeGreaterThan(0);
  expect(await detail.evaluate((el) => el.scrollTop)).toBe(detailTopBeforeList);

  // Колесо над правой панелью не двигает левый список.
  const listTopAfterWheel = await list.evaluate((el) => el.scrollTop);
  const detailBox = await detail.boundingBox();
  expect(detailBox).not.toBeNull();
  await page.mouse.move(detailBox!.x + detailBox!.width / 2, detailBox!.y + 250);
  await page.mouse.wheel(0, 300);
  await page.waitForTimeout(80);
  expect(await list.evaluate((el) => el.scrollTop)).toBe(listTopAfterWheel);
});

test('тулбар фильтров: короткий статус без дублей, вложенный этап, сброс, сортировка и архив', async ({
  page,
}) => {
  await expect(page.getByText(fixtures.jobId)).toBeVisible();

  // Один короткий список статусов: без «Результата обработки» и без дублей.
  expect(page.getByLabel('Результат обработки')).toHaveCount(0);
  const statusSelect = page.getByLabel('Статус');
  const labels = await statusSelect.locator('option').allTextContents();
  expect(new Set(labels).size).toBe(labels.length);
  expect(labels).toEqual([
    'Все',
    'В работе',
    'Ждут решения',
    'Готово к проверке',
    'На проверке',
    'Одобрено',
    'Завершено',
    'Не удалось обработать',
    'Отменено',
  ]);
  // Этап скрыт, пока статус не требует уточнения.
  expect(page.getByLabel('Этап')).toHaveCount(0);

  // «В работе» раскрывает вложенный список этапов; выбор этапа уходит в workflow_status.
  const requests: string[] = [];
  page.on('request', (request) => {
    if (request.url().includes('/api/v1/admin/jobs')) requests.push(request.url());
  });
  const activeValue =
    'DRAFT,AWAITING_UPLOAD,SCANNING,PROCESSING,RETRYING_FILES,MATCHING,WEB_ENRICHMENT,GENERATING_CARDS,EXPORTING';
  await statusSelect.selectOption(activeValue);
  const stageSelect = page.getByLabel('Этап');
  await expect(stageSelect).toBeVisible();
  await stageSelect.selectOption('PROCESSING,RETRYING_FILES');
  await expect
    .poll(() => requests.some((url) => url.includes('workflow_status=PROCESSING%2CRETRYING_FILES')))
    .toBe(true);

  // «Сбросить» возвращает фильтры и сортировку к дефолту (и скрывает этап).
  const requestsBeforeReset = requests.length;
  await page.getByRole('button', { name: 'Сбросить' }).click();
  await expect(stageSelect).toHaveCount(0);
  await expect
    .poll(() => requests.slice(requestsBeforeReset).some((url) => !url.includes('workflow_status')))
    .toBe(true);
  await expect(statusSelect).toHaveValue('');

  const sortSelect = page.getByLabel('Сортировка');
  const sortLabels = await sortSelect.locator('option').allTextContents();
  expect(sortLabels).toContain('Дата создания');

  // «Показывать архив» переключает фильтр: список не дёргается (баннер не вставляет полосу),
  // а запрос уходит с archived=all. Позицию тулбара меряем в документе — скролл страницы
  // при клике (Playwright подводит элемент в кадр) не должен влиять на проверку.
  const toolbar = page.locator('.mp-admin-jobs-toolbar');
  const toolbarOffsetTop = () =>
    toolbar.evaluate((el) => el.getBoundingClientRect().top + window.scrollY);
  const before = await toolbarOffsetTop();
  const bannerBefore = await page.locator('.mp-status-banner').count();
  await page.getByLabel('Показывать архив').check();
  await expect.poll(() => requests.some((url) => url.includes('archived=all'))).toBe(true);
  await expect
    .poll(async () => (await page.locator('.mp-admin-jobs-column [role=button]').count()) > 0)
    .toBe(true);
  const after = await toolbarOffsetTop();
  expect(Math.abs(after - before)).toBeLessThan(2);
  expect(await page.locator('.mp-status-banner').count()).toBe(bannerBefore);
});

test('открытие загрузки из дашборда в Мастере', async ({ page }) => {
  await expect(page.getByText(fixtures.jobId)).toBeVisible();
  await page.getByRole('button', { name: fixtures.jobId }).click();
  await expect(page.getByText('Детали загрузки')).toBeVisible();

  await page.getByRole('button', { name: 'Открыть в мастере' }).click();

  await expect(page).toHaveURL(/\/?job_id=/);
  await expect(page.getByRole('heading', { name: 'Проверка карточек' })).toBeVisible();
});
