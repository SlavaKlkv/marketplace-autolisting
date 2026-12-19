import { expect, test } from '@playwright/test';

import { fixtures, mockCoreApi } from './helpers/api-mocks';

test.beforeEach(async ({ page }) => {
  await mockCoreApi(page);
  await page.goto('/');
});

test('загрузка задачи показывает прогресс, список карточек и сравнение', async ({
  page,
}, testInfo) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByText('Открыть по id загрузки').click();
  await page.getByRole('textbox', { name: 'ID загрузки', exact: true }).fill(fixtures.jobId);
  await page.getByRole('button', { name: 'Открыть', exact: true }).click();

  await expect(page.getByRole('heading', { name: 'Проверка карточек' })).toBeVisible();
  await expect(page.getByRole('progressbar')).toBeHidden();
  await expect(page.getByText('100%')).toBeHidden();
  const backToUpload = page.getByRole('button', { name: '← Назад к загрузке', exact: true });
  await expect(backToUpload).toBeVisible();
  const backBox = await backToUpload.boundingBox();
  const reviewBox = await page.getByRole('heading', { name: 'Проверка карточек' }).boundingBox();
  expect(backBox && reviewBox && backBox.y < reviewBox.y).toBeTruthy();
  await page.screenshot({ path: testInfo.outputPath('review-mobile.png'), fullPage: true });
  await page.emulateMedia({ colorScheme: 'dark' });
  await page.screenshot({ path: testInfo.outputPath('review-mobile-dark.png'), fullPage: true });

  await page.getByRole('button', { name: /E2E Товар/ }).click();
  await expect(page.getByRole('textbox', { name: 'Название', exact: true })).toHaveValue(
    'E2E Товар',
  );
  const sourcesToggle = page.getByRole('button', { name: /Источник/ });
  await expect(sourcesToggle).toBeVisible();
  await expect(sourcesToggle).toHaveAttribute('aria-expanded', 'false');
  await sourcesToggle.click();
  await expect(page.getByText('catalog_e2e.pdf')).toBeVisible();
  await expect(page.getByText('Распознано ИИ')).toBeVisible();
  await expect(page.getByRole('textbox', { name: 'Описание', exact: true })).toHaveValue(
    'Описание e2e',
  );
  await expect(page.getByText('Готовность к публикации')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Одобрить карточку', exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Отклонить', exact: true })).toBeVisible();

  await page.getByRole('button', { name: '← Назад к списку', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Проверка карточек' })).toBeVisible();
  await backToUpload.click();
  await expect(
    page.getByRole('heading', { name: 'Загрузите каталог или прайс-лист' }),
  ).toBeVisible();
});

test('ожидание карточек поясняет внутренний прогресс обработки', async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.route('**/api/v1/jobs/*/progress', async (route) => {
    await route.fulfill({
      contentType: 'application/json',
      body: JSON.stringify({
        job_id: fixtures.jobId,
        workflow_status: 'RUNNING',
        processing_outcome: 'NONE',
        stages_total: 4,
        stages_succeeded: 3,
        stages_failed: 0,
        stages_running: 1,
        files_total: 4,
        files_done: 3,
        percent: 65,
        cards_total: 0,
        cards_expected: 12,
        current_stage: 'catalog_extract',
        cards_approved: 0,
        open_clarifications: 0,
        current_clarification_id: null,
        is_terminal: false,
      }),
    });
  });
  await page.route('**/api/v1/cards?*', (route) =>
    route.fulfill({ contentType: 'application/json', body: '[]' }),
  );

  await page.getByText('Открыть по id загрузки').click();
  await page.getByRole('textbox', { name: 'ID загрузки', exact: true }).fill(fixtures.jobId);
  await page.getByRole('button', { name: 'Открыть', exact: true }).click();

  await expect(page.getByText('Обработано файлов: 3 из 4')).toBeVisible();
  await expect(page.getByText('Создано карточек: 0 из 12')).not.toBeVisible();
  await expect(page.getByText('Текущий этап: Поиск товаров')).toBeVisible();
  await expect(page.getByText('Обработка файлов: 65%')).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath('catalog-progress-mobile.png') });
});

test('при сбое AI показывает одну кнопку «Продолжить без AI» и продолжает после выбора', async ({
  page,
}, testInfo) => {
  await page.setViewportSize({ width: 390, height: 844 });
  let workflowStatus = 'AWAITING_AI_DECISION';
  let receivedDecision = '';
  await page.route('**/api/v1/jobs/*/progress', (route) =>
    route.fulfill({
      contentType: 'application/json',
      body: JSON.stringify({
        job_id: fixtures.jobId,
        workflow_status: workflowStatus,
        processing_outcome: 'IN_PROGRESS',
        stages_total: 4,
        stages_succeeded: 3,
        stages_failed: 0,
        stages_running: 0,
        percent: 86,
        cards_total: 2,
        cards_expected: 113,
        cards_approved: 0,
        open_clarifications: 0,
        current_clarification_id: null,
        ai_provider_rounds: 2,
        is_terminal: false,
      }),
    }),
  );
  await page.route('**/api/v1/cards?*', (route) =>
    route.fulfill({ contentType: 'application/json', body: '[]' }),
  );
  await page.route('**/api/v1/jobs/*/ai-decision', async (route) => {
    receivedDecision = route.request().postDataJSON().decision;
    workflowStatus = 'PROCESSING';
    await route.fulfill({
      contentType: 'application/json',
      body: JSON.stringify({ id: fixtures.jobId, workflow_status: workflowStatus }),
    });
  });

  await page.getByText('Открыть по id загрузки').click();
  await page.getByRole('textbox', { name: 'ID загрузки', exact: true }).fill(fixtures.jobId);
  await page.getByRole('button', { name: 'Открыть', exact: true }).click();
  await expect(page.getByText(/Круг обращения к AI: 2/)).toBeVisible();
  await expect(page.getByText('Создание карточек: 2%')).toBeVisible();
  await expect(page.getByText('Создано карточек: 2 из 113')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Повторить с ИИ' })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Продолжить без AI' })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath('ai-decision-mobile.png') });
  await page.getByRole('button', { name: 'Тёмная тема' }).click();
  await page.screenshot({ path: testInfo.outputPath('ai-decision-mobile-dark.png') });
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.screenshot({ path: testInfo.outputPath('ai-decision-desktop-dark.png') });
  await page.getByRole('button', { name: 'Продолжить без AI' }).click();
  await expect(page.getByText(/Круг обращения к AI: 2/)).not.toBeVisible();
  expect(receivedDecision).toBe('deterministic');
});

test('форма загрузки принимает инструкции и показывает лимиты', async ({ page }) => {
  await expect(page.getByText(/до 256 МБ/)).toBeVisible();
  await expect(page.getByText(/до 500 стр для PDF/)).toBeVisible();
  await expect(page.getByText(/до 1 ГБ и 20 файлов на загрузку/)).toBeVisible();
  await page.getByText('Добавить пожелания к карточкам (необязательно)').click();
  await page.getByLabel('Пожелания к карточкам').fill('без внешнего поиска');
  await expect(page.getByLabel('Пожелания к карточкам')).toHaveValue('без внешнего поиска');
  await expect(page.getByRole('button', { name: 'Создать карточки' })).toBeVisible();
});

test('неподдерживаемые файлы отмечаются сразу, а PDF остаётся доступен для загрузки', async ({
  page,
}) => {
  await page.locator('input[type="file"]').setInputFiles([
    { name: 'unsupported-sample.svg', mimeType: 'image/svg+xml', buffer: Buffer.from('<svg/>') },
    { name: 'unsupported-sample.json', mimeType: 'application/json', buffer: Buffer.from('{}') },
    { name: 'catalog.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4\n%%EOF') },
  ]);

  const warning = page.getByRole('alert');
  await expect(warning).toContainText('unsupported-sample.svg');
  await expect(warning).toContainText('unsupported-sample.json');
  await expect(page.getByText('Каталог или прайс-лист (1)')).toBeVisible();
  await expect(page.getByText('catalog.pdf')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Создать карточки' })).toBeEnabled();
});

test('файл сверх лимита на файл не добавляется, а клик по имени показывает уведомление', async ({
  page,
}, testInfo) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  // Свой набор моков с уменьшенным лимитом на файл (1 МБ) вместо лимитов из beforeEach.
  await page.unrouteAll({ behavior: 'ignoreErrors' });
  await mockCoreApi(page, { limits: { max_file_size_mib: 1 } });
  // Перезагрузка нужна: beforeEach уже открыл страницу со старыми лимитами.
  await page.goto('/');
  await page.reload();

  await page.locator('input[type="file"]').setInputFiles([
    {
      name: 'too-big.pdf',
      mimeType: 'application/pdf',
      buffer: Buffer.alloc(2 * 1024 * 1024, 1),
    },
  ]);

  const warning = page.getByRole('alert');
  await expect(warning).toBeVisible();
  await expect(warning).toContainText('too-big.pdf');
  await expect(warning).toContainText('превышен лимит 1 МБ на файл');
  await expect(page.getByText('Каталог или прайс-лист (1)')).toHaveCount(0);

  await warning.getByRole('button', { name: 'too-big.pdf' }).click();
  await expect(page.getByRole('alert')).toContainText('больше лимита 1 МБ');
  await expect(page.getByRole('alert')).not.toContainText(/бот|Mini App/);

  // Даём баннеру доехать из анимации появления, чтобы скриншот был стабильным.
  await page.waitForTimeout(300);
  await page.screenshot({
    path: testInfo.outputPath('upload-size-limit-desktop.png'),
    fullPage: true,
  });

  await page.emulateMedia({ colorScheme: 'dark' });
  await page.waitForTimeout(200);
  await page.screenshot({
    path: testInfo.outputPath('upload-size-limit-desktop-dark.png'),
    fullPage: true,
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(200);
  await page.screenshot({
    path: testInfo.outputPath('upload-size-limit-mobile-dark.png'),
    fullPage: true,
  });
});

test('повтор того же файла не добавляет дубль и показывает предупреждение', async ({
  page,
}, testInfo) => {
  const pdfBuffer = Buffer.from('%PDF-1.4\n%%EOF');
  await page
    .locator('input[type="file"]')
    .setInputFiles([{ name: 'catalog.pdf', mimeType: 'application/pdf', buffer: pdfBuffer }]);
  await expect(page.getByText('Каталог или прайс-лист (1)')).toBeVisible();

  await page.locator('input[type="file"]').setInputFiles([
    { name: 'catalog.pdf', mimeType: 'application/pdf', buffer: pdfBuffer },
    {
      name: 'extra.pdf',
      mimeType: 'application/pdf',
      buffer: Buffer.from('%PDF-1.4\nextra\n%%EOF'),
    },
  ]);

  const status = page.getByRole('status');
  await expect(status).toContainText('catalog.pdf');
  await expect(status).toContainText('уже в списке');
  await expect(page.getByText('Каталог или прайс-лист (2)')).toBeVisible();
  await expect(page.getByText('extra.pdf')).toBeVisible();

  await page.setViewportSize({ width: 1280, height: 800 });
  await page.screenshot({ path: testInfo.outputPath('upload-dedupe-desktop.png'), fullPage: true });
  await page.emulateMedia({ colorScheme: 'dark' });
  await page.screenshot({
    path: testInfo.outputPath('upload-dedupe-desktop-dark.png'),
    fullPage: true,
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({
    path: testInfo.outputPath('upload-dedupe-mobile-dark.png'),
    fullPage: true,
  });
});

test('dropzone держит пропорцию 3:1.9 на разных вьюпортах и не обрезает содержимое', async ({
  page,
}) => {
  const dropzone = page.locator('.mp-dropzone');
  await expect(dropzone).toBeVisible();
  await expect(dropzone).toHaveAttribute('data-compact', 'false');

  for (const viewport of [
    { width: 1280, height: 800 },
    { width: 1024, height: 768 },
    { width: 768, height: 1024 },
    { width: 390, height: 844 },
  ]) {
    await page.setViewportSize(viewport);
    const info = await dropzone.evaluate((el) => {
      const r = el.getBoundingClientRect();
      return { ratio: r.width / r.height, overflow: el.scrollHeight - el.clientHeight };
    });
    // Пропорция 3:1.9 (ширина : высота) на любом вьюпорте, без искажений.
    expect(info.ratio).toBeCloseTo(3 / 1.9, 1);
    expect(info.overflow).toBeLessThanOrEqual(1);
  }
});

test('dropzone сворачивается в компактную полосу после загрузки файла и разворачивается после очистки', async ({
  page,
}) => {
  const dropzone = page.locator('.mp-dropzone');
  await page.setViewportSize({ width: 1280, height: 800 });
  await expect(dropzone).toHaveAttribute('data-compact', 'false');
  const expandedHeight = (await dropzone.boundingBox())!.height;

  await page.locator('input[type="file"]').setInputFiles({
    name: 'catalog.pdf',
    mimeType: 'application/pdf',
    buffer: Buffer.from('%PDF-1.4\n%%EOF'),
  });
  await expect(dropzone).toHaveAttribute('data-compact', 'true');
  await expect(dropzone).toContainText('Добавить ещё файлы');
  await expect(dropzone).not.toContainText('Перетащите каталог или прайс-лист сюда');
  const compactHeight = (await dropzone.boundingBox())!.height;
  expect(compactHeight).toBeLessThan(expandedHeight);
  await expect(dropzone).toHaveRole('button');

  await page.getByRole('button', { name: 'Очистить список' }).click();
  await expect(dropzone).toHaveAttribute('data-compact', 'false');
  await expect(dropzone).toContainText('Перетащите каталог или прайс-лист сюда');
  const restoredHeight = (await dropzone.boundingBox())!.height;
  expect(restoredHeight).toBeGreaterThan(compactHeight);
});

test('на сенсорном экране поля ввода не вызывают автозум iOS (шрифт >= 16px)', async ({
  browser,
  baseURL,
}) => {
  // Без devices['iPhone 14']: он тянет WebKit, а в CI установлен только Chromium.
  const context = await browser.newContext({
    baseURL,
    viewport: { width: 390, height: 844 },
    deviceScaleFactor: 2,
    isMobile: true,
    hasTouch: true,
  });
  const mobilePage = await context.newPage();
  await mockCoreApi(mobilePage);
  await mobilePage.goto('/');

  await mobilePage.getByText('Открыть по id загрузки').click();
  await mobilePage.getByRole('textbox', { name: 'ID загрузки', exact: true }).fill(fixtures.jobId);
  await mobilePage.getByRole('button', { name: 'Открыть', exact: true }).click();
  await expect(mobilePage.getByRole('heading', { name: 'Проверка карточек' })).toBeVisible();
  await mobilePage.getByRole('button', { name: /E2E Товар/ }).click();

  const fields = mobilePage.locator('.mantine-Input-input');
  const fontSizes = await fields.evaluateAll((els) =>
    els.map((el) => parseFloat(getComputedStyle(el).fontSize)),
  );
  expect(fontSizes.length).toBeGreaterThan(0);
  for (const size of fontSizes) {
    expect(size).toBeGreaterThanOrEqual(16);
  }
  await context.close();
});

test('в полноэкранном Telegram шапка не перекрывает контент на всех экранах', async ({
  page,
}, testInfo) => {
  // Эмуляция Telegram fullscreen (Bot API 8.0+): сверху плавают кнопки «Закрыть/⌄/⋯»,
  // снизу — системный индикатор. Инсеты складываются: safe area + content safe area.
  // Init script обязан стоять ДО page.goto, иначе SDK ещё не знает про fullscreen.
  await page.addInitScript(() => {
    (window as unknown as { Telegram?: unknown }).Telegram = {
      WebApp: {
        initData: 'query_id=fake&user=%7B%22id%22%3A7687963688%7D&hash=fake',
        initDataUnsafe: { user: { id: 7687963688, language_code: 'ru' } },
        isFullscreen: true,
        safeAreaInset: { top: 62, bottom: 34, left: 0, right: 0 },
        contentSafeAreaInset: { top: 52, bottom: 0, left: 0, right: 0 },
        ready() {},
        expand() {},
        requestFullscreen() {},
        isVersionAtLeast() {
          return true;
        },
        onEvent() {},
      },
    };
  });
  await page.setViewportSize({ width: 390, height: 844 });
  // В оффлайновом CI внешний SDK Telegram не нужен: подставляем заглушку,
  // иначе реальный telegram-web-app.js перезапишет window.Telegram из init script.
  await page.route('https://telegram.org/**', (route) =>
    route.fulfill({ contentType: 'application/javascript', body: '' }),
  );
  await page.goto('/');
  await expect(page.locator('.mp-step-chip').first()).toBeVisible();
  await expect(page.locator('html')).toHaveAttribute('data-tg-fullscreen', 'true');

  // Бренд стоит слева под системными кнопками, подпись видна целиком без многоточия.
  const brandBox = await page.locator('.mp-shell-brand').boundingBox();
  const logoBox = await page.locator('.mp-shell-brand img').boundingBox();
  expect(brandBox?.y ?? 0).toBeGreaterThanOrEqual(114);
  expect(logoBox?.x ?? 0).toBeLessThan(80);
  const subtitle = page.locator('.mp-shell-brand-text .mantine-Text-root');
  await expect(subtitle).toBeVisible();
  expect(await subtitle.evaluate((el) => getComputedStyle(el).textOverflow)).not.toBe('ellipsis');
  expect(await subtitle.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);
  await page.screenshot({ path: testInfo.outputPath('telegram-fullscreen-home.png') });

  // Список карточек: sticky-шапка компактная (без 100+px отступа под плавающие кнопки),
  // поэтому не перекрывает содержимое списка.
  await page.getByText('Открыть по id загрузки').click();
  await page.getByRole('textbox', { name: 'ID загрузки', exact: true }).fill(fixtures.jobId);
  await page.getByRole('button', { name: 'Открыть', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Проверка карточек' })).toBeVisible();
  // Видимая под кнопками Telegram часть sticky-шапки: box.height включает padding-top
  // (полоса кнопок 126px + 12), а при прокрутке шапка дополнительно сдвинута вверх на полосу
  // кнопок — видимая часть = низ шапки минус 114px, и она компактна.
  const reviewHeader = await page.locator('.mp-shell-header').boundingBox();
  const reviewHeaderBottom = (reviewHeader?.y ?? 0) + (reviewHeader?.height ?? 0);
  const reviewVisibleH = reviewHeaderBottom - 114;
  expect(reviewVisibleH).toBeLessThan(160);
  await page.screenshot({ path: testInfo.outputPath('telegram-fullscreen-review.png') });

  // Карточка товара: при прокрутке шапка остаётся компактной и не наезжает на верх карточки.
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole('button', { name: /E2E Товар/ }).click();
  await expect(page.getByRole('textbox', { name: 'Название', exact: true })).toBeVisible();
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.waitForTimeout(300);
  const cardHeader = await page.locator('.mp-shell-header').boundingBox();
  const cardHeaderBottom = (cardHeader?.y ?? 0) + (cardHeader?.height ?? 0);
  // В fullscreen sticky-шапка после прокрутки уходит вверх на полосу кнопок: видимая часть
  // = низ шапки минус полоса кнопок (114px) — компактна и не наезжает на верх карточки.
  expect(cardHeaderBottom - 114).toBeLessThan(160);
  const cardSurfaceTop = await page
    .locator('.mp-card-detail')
    .evaluate((el) => Math.round(el.getBoundingClientRect().top));
  expect(cardSurfaceTop).toBeGreaterThanOrEqual(cardHeaderBottom - 2);

  // Sticky-панель модерации не упирается в системный индикатор Telegram (34px).
  const reviewBar = await page.locator('.mp-card-review-bar').boundingBox();
  expect(reviewBar && reviewBar.y + reviewBar.height).toBeLessThanOrEqual(844 - 34);
  await page.screenshot({ path: testInfo.outputPath('telegram-fullscreen-card.png') });
});

test('в Telegram Web (десктоп) Mini App не разворачивается во fullscreen и остаётся обычным окном', async ({
  page,
}, testInfo) => {
  await page.addInitScript(() => {
    const calls: string[] = [];
    (window as unknown as { __tgCalls?: string[] }).__tgCalls = calls;
    (window as unknown as { Telegram?: unknown }).Telegram = {
      WebApp: {
        initData: 'query_id=fake&user=%7B%22id%22%3A7687963688%7D&hash=fake',
        initDataUnsafe: { user: { id: 7687963688, language_code: 'ru' } },
        isFullscreen: true,
        platform: 'weba',
        safeAreaInset: { top: 62, bottom: 34, left: 0, right: 0 },
        contentSafeAreaInset: { top: 52, bottom: 0, left: 0, right: 0 },
        ready() {
          calls.push('ready');
        },
        expand() {
          calls.push('expand');
        },
        requestFullscreen() {
          calls.push('requestFullscreen');
        },
        exitFullscreen() {
          calls.push('exitFullscreen');
        },
        isVersionAtLeast() {
          return true;
        },
        onEvent() {},
      },
    };
  });
  await page.route('https://telegram.org/**', (route) =>
    route.fulfill({ contentType: 'application/javascript', body: '' }),
  );
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto('/');
  await expect(page.locator('.mp-step-chip').first()).toBeVisible();

  // Даже если клиент передал isFullscreen=true, на десктопе остаёмся в обычном окне.
  await expect(page.locator('html')).not.toHaveAttribute('data-tg-fullscreen', 'true');
  await expect(page.locator('html')).toHaveAttribute('data-tg-webapp', 'true');

  const calls = await page.evaluate(
    () => (window as unknown as { __tgCalls?: string[] }).__tgCalls ?? [],
  );
  expect(calls).toContain('exitFullscreen');
  expect(calls).not.toContain('expand');
  expect(calls).not.toContain('requestFullscreen');

  // Никакого разворота на весь экран: горизонтальной прокрутки нет.
  expect(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)).toBe(
    false,
  );
  await page.screenshot({ path: testInfo.outputPath('telegram-web-desktop-windowed.png') });
});

test('на мобильном Telegram Mini App разворачивается: expand и requestFullscreen вызваны', async ({
  page,
}, testInfo) => {
  await page.addInitScript(() => {
    const calls: string[] = [];
    (window as unknown as { __tgCalls?: string[] }).__tgCalls = calls;
    (window as unknown as { Telegram?: unknown }).Telegram = {
      WebApp: {
        initData: 'query_id=fake&user=%7B%22id%22%3A7687963688%7D&hash=fake',
        initDataUnsafe: { user: { id: 7687963688, language_code: 'ru' } },
        isFullscreen: false,
        platform: 'ios',
        safeAreaInset: { top: 0, bottom: 0, left: 0, right: 0 },
        contentSafeAreaInset: { top: 0, bottom: 0, left: 0, right: 0 },
        ready() {
          calls.push('ready');
        },
        expand() {
          calls.push('expand');
        },
        requestFullscreen() {
          calls.push('requestFullscreen');
        },
        exitFullscreen() {
          calls.push('exitFullscreen');
        },
        isVersionAtLeast() {
          return true;
        },
        onEvent() {},
      },
    };
  });
  await page.route('https://telegram.org/**', (route) =>
    route.fulfill({ contentType: 'application/javascript', body: '' }),
  );
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/');
  await expect(page.locator('.mp-step-chip').first()).toBeVisible();

  const calls = await page.evaluate(
    () => (window as unknown as { __tgCalls?: string[] }).__tgCalls ?? [],
  );
  // На телефоне разворачиваем Mini App: expand() + requestFullscreen() (Bot API 8.0+).
  expect(calls).toContain('ready');
  expect(calls).toContain('expand');
  expect(calls).toContain('requestFullscreen');
  await expect(page.locator('html')).toHaveAttribute('data-tg-webapp', 'true');
  await page.screenshot({ path: testInfo.outputPath('telegram-mobile-expanded.png') });
});

test('шапка не перекрывает бренд/бейджи на узких вьюпортах: бренд+язык, разделы+AI/тема', async ({
  page,
}) => {
  for (const viewport of [
    { width: 380, height: 844 },
    { width: 420, height: 844 },
    { width: 460, height: 844 },
    { width: 500, height: 844 },
    { width: 600, height: 844 },
  ]) {
    await page.setViewportSize(viewport);
    const boxes = await page.evaluate(() => {
      const pick = (sel: string) => {
        const el = document.querySelector<HTMLElement>(sel);
        if (!el) {
          return null;
        }
        const r = el.getBoundingClientRect();
        return { left: r.left, right: r.right, top: r.top, bottom: r.bottom };
      };
      return {
        brand: pick('.mp-shell-brand'),
        locale: pick('.mp-shell-locale-row'),
        settings: pick('.mp-shell-settings'),
        role: pick('.mp-shell-role-row'),
      };
    });
    expect(boxes.brand && boxes.locale && boxes.settings && boxes.role).toBeTruthy();
    if (!boxes.brand || !boxes.locale || !boxes.settings || !boxes.role) {
      continue;
    }
    const overlap = (a: typeof boxes.brand, b: typeof boxes.brand) =>
      a && b && a.right > b.left && b.right > a.left && a.bottom > b.top && b.bottom > a.top;
    expect(overlap(boxes.brand, boxes.locale), `бренд/язык на ${viewport.width}px`).toBe(false);
    expect(overlap(boxes.brand, boxes.role), `бренд/разделы на ${viewport.width}px`).toBe(false);
    expect(overlap(boxes.locale, boxes.role), `язык/разделы на ${viewport.width}px`).toBe(false);
    expect(overlap(boxes.role, boxes.settings), `разделы/AI-тема на ${viewport.width}px`).toBe(
      false,
    );

    // Строка 1 — бренд слева + язык справа (на одной высоте), строка 2 — разделы слева +
    // AI/тема справа: роль и AI/тема на одной строке, ниже бренда с языком.
    expect(
      Math.abs(boxes.brand.top + boxes.brand.bottom - (boxes.locale.top + boxes.locale.bottom)),
    ).toBeLessThanOrEqual(14);
    expect(boxes.role.top).toBeGreaterThanOrEqual(boxes.brand.bottom - 1);
    expect(boxes.role.top).toBeGreaterThanOrEqual(boxes.locale.bottom - 10);
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
    ).toBe(true);
  }
});

test('в браузере на узком экране шапка: бренд+язык в строке 1, разделы+AI/тема в строке 2', async ({
  page,
}, testInfo) => {
  // 420px: бренд с подписью и язык помещаются в строку 1; роли + AI/тема — строка 2.
  await page.setViewportSize({ width: 420, height: 844 });
  await page.goto('/');
  await expect(page.locator('.mp-step-chip').first()).toBeVisible();

  const parts = await page.evaluate(() => {
    const box = (sel: string) => {
      const el = document.querySelector<HTMLElement>(sel);
      if (!el) {
        return null;
      }
      const r = el.getBoundingClientRect();
      return { top: r.top, bottom: r.bottom, left: r.left, right: r.right };
    };
    return {
      brand: box('.mp-shell-brand'),
      locale: box('.mp-shell-locale-row'),
      settings: box('.mp-shell-settings'),
      role: box('.mp-shell-role-row'),
    };
  });
  expect(parts.brand && parts.locale && parts.settings && parts.role).toBeTruthy();
  if (!parts.brand || !parts.locale || !parts.settings || !parts.role) {
    return;
  }
  // Строка 1: язык справа от бренда (на той же высоте) и не наезжает на него.
  expect(parts.locale.top).toBeLessThanOrEqual(parts.brand.top + 10);
  expect(parts.locale.left).toBeGreaterThanOrEqual(parts.brand.right);
  // Строка 2: роли слева + AI/тема справа на той же высоте, под брендом/языком.
  // Зазор между строками компактный (≤ 12px), без «пропасти» из двойного row-gap.
  const rowGap = parts.role.top - parts.brand.bottom;
  expect(rowGap).toBeGreaterThanOrEqual(0);
  expect(rowGap, `зазор между строками на 420px: ${rowGap}px`).toBeLessThanOrEqual(12);
  expect(Math.abs(parts.settings.top - parts.role.top)).toBeLessThanOrEqual(12);
  expect(parts.settings.left).toBeGreaterThanOrEqual(parts.role.right);
  // Подпись бренда видна целиком.
  const subtitle = page.locator('.mp-shell-brand-text .mantine-Text-root');
  await expect(subtitle).toBeVisible();
  expect(await subtitle.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);
  await page.screenshot({ path: testInfo.outputPath('shell-header-420-two-rows.png') });
});
