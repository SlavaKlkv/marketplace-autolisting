import { act, fireEvent, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { renderWithProviders } from '../../test-utils';
import { JobReviewSection } from './JobReviewSection';

const progress = {
  job_id: 'job-1',
  workflow_status: 'RUNNING',
  processing_outcome: 'NONE',
  stages_total: 4,
  stages_succeeded: 2,
  stages_failed: 0,
  stages_running: 1,
  files_done: 2,
  files_total: 4,
  percent: 50,
  cards_total: 1,
  cards_approved: 0,
  open_clarifications: 0,
  current_clarification_id: null,
  is_terminal: false,
};

const cards = [
  {
    card_id: 'card-1',
    version: 1,
    fingerprint: 'fp',
    approval_status: 'PENDING' as const,
    processing_job_id: 'job-1',
    category_code: null,
    category_path: null,
    title: 'Камера',
    price: null,
  },
];

function makeCards(count: number) {
  return Array.from({ length: count }, (_, index) => ({
    card_id: `card-${index + 1}`,
    version: 1,
    fingerprint: `fp-${index + 1}`,
    approval_status: 'PENDING' as const,
    processing_job_id: 'job-1',
    category_code: null,
    category_path: null,
    title: `Товар ${index + 1}`,
    price: null,
  }));
}

describe('JobReviewSection', () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it('показывает спиннер только у массовой публикации, пока она выполняется', () => {
    renderWithProviders(
      <JobReviewSection
        progress={progress}
        cards={cards}
        selectedIds={['card-1']}
        onToggleSelection={vi.fn()}
        onToggleAllSelection={vi.fn()}
        activeCardId={null}
        onOpenCard={vi.fn()}
        busy={false}
        onBulkReview={vi.fn()}
        marketplaceStatus={{
          provider: 'woocommerce',
          store_url: 'http://localhost:8081',
          admin_url: 'http://localhost:8081/wp-admin/',
          currency: 'RUB',
          credentials: true,
          connected: true,
        }}
        onBulkPublish={vi.fn()}
        bulkPublishing
      />,
    );

    const publish = screen.getByRole('button', { name: 'Опубликовать выбранные в магазин' });
    expect(publish).toBeDisabled();
    expect(publish).toHaveAttribute('data-loading', 'true');
    expect(screen.getByRole('button', { name: 'Одобрить выбранные' })).toBeEnabled();
  });

  it('предлагает остановить активную обработку', () => {
    const onCancelProcessing = vi.fn();
    renderWithProviders(
      <JobReviewSection
        progress={{ ...progress, workflow_status: 'PROCESSING' }}
        cards={[]}
        selectedIds={[]}
        onToggleSelection={vi.fn()}
        onToggleAllSelection={vi.fn()}
        activeCardId={null}
        onOpenCard={vi.fn()}
        busy={false}
        onBulkReview={vi.fn()}
        onCancelProcessing={onCancelProcessing}
      />,
    );
    fireEvent.click(screen.getByRole('button', { name: 'Отменить обработку' }));
    expect(onCancelProcessing).toHaveBeenCalledOnce();
  });

  it('показывает круг повторной обработки и позволяет пропустить повторы', () => {
    const onSkipFileRetries = vi.fn();
    renderWithProviders(
      <JobReviewSection
        progress={{
          ...progress,
          workflow_status: 'RETRYING_FILES',
          file_round: 2,
          max_file_rounds: 3,
          retry_files_done: 1,
          retry_files_total: 2,
        }}
        cards={[]}
        selectedIds={[]}
        onToggleSelection={vi.fn()}
        onToggleAllSelection={vi.fn()}
        activeCardId={null}
        onOpenCard={vi.fn()}
        busy={false}
        onBulkReview={vi.fn()}
        onSkipFileRetries={onSkipFileRetries}
      />,
    );
    expect(screen.getByRole('heading', { name: 'Повтор оставшихся файлов' })).toBeInTheDocument();
    expect(screen.getByText('Повтор: 50%')).toBeInTheDocument();
    expect(screen.getByText('Круг 2 из 3 · Файлов: 1 из 2')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Пропустить повторы' }));
    expect(onSkipFileRetries).toHaveBeenCalledOnce();
  });

  it('показывает число циклов моделей и создание без AI', () => {
    const onAIDecision = vi.fn();
    renderWithProviders(
      <JobReviewSection
        progress={{ ...progress, workflow_status: 'AWAITING_AI_DECISION', ai_provider_rounds: 2 }}
        cards={cards}
        selectedIds={[]}
        onToggleSelection={vi.fn()}
        onToggleAllSelection={vi.fn()}
        activeCardId={null}
        onOpenCard={vi.fn()}
        busy={false}
        onBulkReview={vi.fn()}
        onAIDecision={onAIDecision}
      />,
    );
    expect(screen.getByText(/Круг обращения к AI: 2/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Повторить с ИИ' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Продолжить без AI' })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Продолжить без AI' }));
    expect(onAIDecision).toHaveBeenCalledOnce();
    expect(onAIDecision).toHaveBeenCalledWith('deterministic');
  });

  it('считает процент по карточкам, когда известно их итоговое количество', () => {
    renderWithProviders(
      <JobReviewSection
        progress={{
          ...progress,
          workflow_status: 'GENERATING_CARDS',
          percent: 100,
          cards_total: 2,
          cards_expected: 113,
        }}
        cards={cards}
        selectedIds={[]}
        onToggleSelection={vi.fn()}
        onToggleAllSelection={vi.fn()}
        activeCardId={null}
        onOpenCard={vi.fn()}
        busy={false}
        onBulkReview={vi.fn()}
      />,
    );
    expect(screen.getByText('Создание карточек: 2%')).toBeInTheDocument();
    expect(screen.getByText('Создано карточек: 2 из 113')).toBeInTheDocument();
  });

  it('отображает индикатор 3 этапов и подсвечивает текущий этап', () => {
    const { rerender } = renderWithProviders(
      <JobReviewSection
        progress={{ ...progress, workflow_status: 'PROCESSING', percent: 40 }}
        cards={[]}
        selectedIds={[]}
        onToggleSelection={vi.fn()}
        onToggleAllSelection={vi.fn()}
        activeCardId={null}
        onOpenCard={vi.fn()}
        busy={false}
        onBulkReview={vi.fn()}
      />,
    );

    const step1 = screen.getByRole('listitem', { name: /1\./ });
    const step2 = screen.getByRole('listitem', { name: /2\./ });
    const step3 = screen.getByRole('listitem', { name: /3\./ });
    expect(step1).toHaveAttribute('data-stage-state', 'active');
    expect(step2).toHaveAttribute('data-stage-state', 'pending');
    expect(step3).toHaveAttribute('data-stage-state', 'pending');

    rerender(
      <JobReviewSection
        progress={{ ...progress, workflow_status: 'MATCHING', percent: 100 }}
        cards={[]}
        selectedIds={[]}
        onToggleSelection={vi.fn()}
        onToggleAllSelection={vi.fn()}
        activeCardId={null}
        onOpenCard={vi.fn()}
        busy={false}
        onBulkReview={vi.fn()}
      />,
    );
    expect(screen.getByRole('listitem', { name: /1\./ })).toHaveAttribute(
      'data-stage-state',
      'completed',
    );
    expect(screen.getByRole('listitem', { name: /2\./ })).toHaveAttribute(
      'data-stage-state',
      'active',
    );
    expect(screen.queryByRole('progressbar')).not.toBeInTheDocument();
    expect(screen.getByLabelText('Выполняется…')).toBeInTheDocument();
    expect(screen.queryByText('Выполняется…')).not.toBeInTheDocument();

    rerender(
      <JobReviewSection
        progress={{
          ...progress,
          workflow_status: 'GENERATING_CARDS',
          percent: 100,
          cards_total: 1,
          cards_expected: 5,
        }}
        cards={cards}
        selectedIds={[]}
        onToggleSelection={vi.fn()}
        onToggleAllSelection={vi.fn()}
        activeCardId={null}
        onOpenCard={vi.fn()}
        busy={false}
        onBulkReview={vi.fn()}
      />,
    );
    expect(screen.getByRole('listitem', { name: /3\./ })).toHaveAttribute(
      'data-stage-state',
      'active',
    );
  });

  it('при PROCESSING + card_content показывает этап 3 и «Создание карточек»', () => {
    renderWithProviders(
      <JobReviewSection
        progress={{
          ...progress,
          workflow_status: 'PROCESSING',
          current_stage: 'card_content',
          percent: 100,
          cards_total: 10,
          cards_expected: 22,
        }}
        cards={cards}
        selectedIds={[]}
        onToggleSelection={vi.fn()}
        onToggleAllSelection={vi.fn()}
        activeCardId={null}
        onOpenCard={vi.fn()}
        busy={false}
        onBulkReview={vi.fn()}
      />,
    );

    expect(screen.getByRole('listitem', { name: /3\./ })).toHaveAttribute(
      'data-stage-state',
      'active',
    );
    expect(screen.getByRole('heading', { name: 'Создание карточек' })).toBeInTheDocument();
    expect(screen.getByText('Создание карточек: 45%')).toBeInTheDocument();
    expect(
      screen.queryByText('Извлекаем товары, фотографии и характеристики из каталога'),
    ).not.toBeInTheDocument();
  });

  it('скрывает прогресс-бар при достижении 100%', () => {
    renderWithProviders(
      <JobReviewSection
        progress={{ ...progress, workflow_status: 'READY_FOR_REVIEW', percent: 100 }}
        cards={cards}
        selectedIds={[]}
        onToggleSelection={vi.fn()}
        onToggleAllSelection={vi.fn()}
        activeCardId={null}
        onOpenCard={vi.fn()}
        busy={false}
        onBulkReview={vi.fn()}
      />,
    );

    expect(screen.queryByRole('progressbar')).not.toBeInTheDocument();
    expect(screen.queryByText(/100%/)).not.toBeInTheDocument();
    expect(screen.queryByRole('listitem')).not.toBeInTheDocument();
  });

  it('показывает человеческий статус, открывает карточку и делает bulk review', async () => {
    const onToggleSelection = vi.fn();
    const onOpenCard = vi.fn();
    const onBulkReview = vi.fn();

    renderWithProviders(
      <JobReviewSection
        progress={progress}
        cards={cards}
        selectedIds={['card-1']}
        onToggleSelection={onToggleSelection}
        onToggleAllSelection={vi.fn()}
        activeCardId="card-1"
        onOpenCard={onOpenCard}
        busy={false}
        onBulkReview={onBulkReview}
      />,
    );

    expect(screen.getByText('Идёт обработка')).toBeInTheDocument();
    expect(screen.queryByText(/RUNNING/)).not.toBeInTheDocument();
    await waitFor(() => expect(screen.getByText(/50%/)).toBeInTheDocument(), { timeout: 2000 });
    expect(screen.queryByRole('button', { name: 'Проверить' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Открыта' })).not.toBeInTheDocument();
    // Пустая цена — обязательное поле, не скрываем.
    expect(screen.getByText('Цена: Не указана')).toBeInTheDocument();

    fireEvent.click(screen.getByText('Камера'));
    expect(onOpenCard).toHaveBeenCalledWith('card-1');

    onOpenCard.mockClear();
    fireEvent.click(screen.getByRole('checkbox', { name: 'Камера' }));
    expect(onToggleSelection).toHaveBeenCalled();
    expect(onOpenCard).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: 'Одобрить выбранные' }));
    expect(onBulkReview).toHaveBeenCalledWith('APPROVED');

    fireEvent.click(screen.getByRole('button', { name: 'Отклонить выбранные' }));
    expect(onBulkReview).toHaveBeenCalledWith('REJECTED');
  });

  it('пагинирует список карточек по 10 на страницу', async () => {
    renderWithProviders(
      <JobReviewSection
        progress={progress}
        cards={makeCards(12)}
        selectedIds={[]}
        onToggleSelection={vi.fn()}
        onToggleAllSelection={vi.fn()}
        activeCardId="card-12"
        onOpenCard={vi.fn()}
        busy={false}
        onBulkReview={vi.fn()}
      />,
    );

    await waitFor(() => {
      expect(screen.getByText(/Товар 12/)).toBeInTheDocument();
    });
    expect(screen.queryByText(/^Товар 1$/)).not.toBeInTheDocument();
    expect(screen.getByText('Показаны 11–12 из 12')).toBeInTheDocument();
  });

  it('сразу показывает сохранённый процент и перебирает цифры при новом прогрессе', () => {
    vi.useFakeTimers();
    const initial = { ...progress, percent: 10 };
    const updated = { ...progress, percent: 14 };

    const { rerender } = renderWithProviders(
      <JobReviewSection
        progress={initial}
        cards={[]}
        selectedIds={[]}
        onToggleSelection={vi.fn()}
        onToggleAllSelection={vi.fn()}
        activeCardId={null}
        onOpenCard={vi.fn()}
        busy={false}
        onBulkReview={vi.fn()}
      />,
    );
    expect(screen.getByText('Обработка файлов: 10%')).toBeInTheDocument();

    rerender(
      <JobReviewSection
        progress={updated}
        cards={[]}
        selectedIds={[]}
        onToggleSelection={vi.fn()}
        onToggleAllSelection={vi.fn()}
        activeCardId={null}
        onOpenCard={vi.fn()}
        busy={false}
        onBulkReview={vi.fn()}
      />,
    );

    expect(screen.getByText('Обработка файлов: 10%')).toBeInTheDocument();
    for (let percent = 11; percent <= 14; percent += 1) {
      act(() => vi.advanceTimersByTime(80));
      expect(screen.getByText(`Обработка файлов: ${percent}%`)).toBeInTheDocument();
    }
  });

  it('поддерживает выбор всех карточек и состояние indeterminate', () => {
    const onToggleAllSelection = vi.fn();
    const twoCards = makeCards(2);

    const { rerender } = renderWithProviders(
      <JobReviewSection
        progress={progress}
        cards={twoCards}
        selectedIds={[]}
        onToggleSelection={vi.fn()}
        onToggleAllSelection={onToggleAllSelection}
        activeCardId={null}
        onOpenCard={vi.fn()}
        busy={false}
        onBulkReview={vi.fn()}
      />,
    );

    const selectAllCheckbox = screen.getByRole<HTMLInputElement>('checkbox', {
      name: 'Выбрать все',
    });
    expect(selectAllCheckbox.checked).toBe(false);
    expect(selectAllCheckbox.indeterminate).toBe(false);

    fireEvent.click(selectAllCheckbox);
    expect(onToggleAllSelection).toHaveBeenCalledWith(true);

    rerender(
      <JobReviewSection
        progress={progress}
        cards={twoCards}
        selectedIds={['card-1']}
        onToggleSelection={vi.fn()}
        onToggleAllSelection={onToggleAllSelection}
        activeCardId={null}
        onOpenCard={vi.fn()}
        busy={false}
        onBulkReview={vi.fn()}
      />,
    );

    expect(selectAllCheckbox.checked).toBe(false);
    expect(selectAllCheckbox.indeterminate).toBe(true);

    rerender(
      <JobReviewSection
        progress={progress}
        cards={twoCards}
        selectedIds={['card-1', 'card-2']}
        onToggleSelection={vi.fn()}
        onToggleAllSelection={onToggleAllSelection}
        activeCardId={null}
        onOpenCard={vi.fn()}
        busy={false}
        onBulkReview={vi.fn()}
      />,
    );

    expect(selectAllCheckbox.checked).toBe(true);
    expect(selectAllCheckbox.indeterminate).toBe(false);

    fireEvent.click(selectAllCheckbox);
    expect(onToggleAllSelection).toHaveBeenCalledWith(false);
  });

  it('называет внутренний прогресс обработкой каталога', () => {
    renderWithProviders(
      <JobReviewSection
        progress={progress}
        cards={[]}
        selectedIds={[]}
        onToggleSelection={vi.fn()}
        onToggleAllSelection={vi.fn()}
        activeCardId={null}
        onOpenCard={vi.fn()}
        busy={false}
        onBulkReview={vi.fn()}
      />,
    );

    expect(screen.getByText('Обработано файлов: 2 из 4')).toBeInTheDocument();
  });

  it('показывает сообщение, если обработка завершилась без карточек', () => {
    renderWithProviders(
      <JobReviewSection
        progress={{
          ...progress,
          workflow_status: 'DONE',
          processing_outcome: 'COMPLETED_WITH_ERRORS',
          stages_succeeded: 4,
          percent: 100,
          cards_total: 0,
          is_terminal: true,
        }}
        cards={[]}
        selectedIds={[]}
        onToggleSelection={vi.fn()}
        onToggleAllSelection={vi.fn()}
        activeCardId={null}
        onOpenCard={vi.fn()}
        busy={false}
        onBulkReview={vi.fn()}
      />,
    );

    expect(
      screen.getByText(/Обработка завершена, но товары для создания карточек не найдены/),
    ).toBeInTheDocument();
    expect(screen.queryByText(/Разбираем страницы каталога/)).not.toBeInTheDocument();
  });

  it('при терминальной задаче с карточками в прогрессе, но пустым списком предлагает обновить', () => {
    const onJobUpdated = vi.fn();
    renderWithProviders(
      <JobReviewSection
        progress={{
          ...progress,
          workflow_status: 'READY_FOR_REVIEW',
          stages_succeeded: 4,
          percent: 100,
          cards_total: 40,
          is_terminal: true,
        }}
        cards={[]}
        selectedIds={[]}
        onToggleSelection={vi.fn()}
        onToggleAllSelection={vi.fn()}
        activeCardId={null}
        onOpenCard={vi.fn()}
        busy={false}
        onBulkReview={vi.fn()}
        onJobUpdated={onJobUpdated}
      />,
    );

    expect(screen.getByText(/Не удалось загрузить список товаров/)).toBeInTheDocument();
    expect(screen.queryByText(/товары для создания карточек не найдены/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Обновить список' }));
    expect(onJobUpdated).toHaveBeenCalledTimes(1);
  });

  it('показывает статус WooCommerce, запускает массовую публикацию и выводит итоговую сводку', () => {
    const onBulkPublish = vi.fn();
    const onDismissPublishSummary = vi.fn();

    renderWithProviders(
      <JobReviewSection
        progress={{
          ...progress,
          workflow_status: 'APPROVED',
          percent: 100,
          is_terminal: true,
        }}
        cards={cards}
        selectedIds={['card-1']}
        onToggleSelection={vi.fn()}
        onToggleAllSelection={vi.fn()}
        activeCardId={null}
        onOpenCard={vi.fn()}
        busy={false}
        onBulkReview={vi.fn()}
        marketplaceStatus={{
          provider: 'woocommerce',
          store_url: 'http://localhost:8081',
          admin_url: 'http://localhost:8081/wp-admin/',
          currency: 'RUB',
          credentials: true,
          connected: true,
        }}
        publicationsByCard={{
          'card-1': {
            card_id: 'card-1',
            title: 'Камера',
            status: 'PUBLISHED',
            confirmed_via_readback: true,
            listing_id: '42',
            listing_url: 'http://localhost:8081/product/kamera/',
            admin_url: 'http://localhost:8081/wp-admin/post.php?post=42&action=edit',
            sku: 'SKU-1',
            marketplace_id: 'WOOCOMMERCE',
            error_code: null,
            error_message: null,
            issues: [],
            warnings: [],
            updated_at: null,
          },
        }}
        bulkPublishSummary={{
          total: 1,
          published: 1,
          unconfirmed: 0,
          failed: 0,
          results: [
            {
              card_id: 'card-1',
              title: 'Камера',
              status: 'PUBLISHED',
              confirmed_via_readback: true,
              listing_id: '42',
              listing_url: 'http://localhost:8081/product/kamera/',
              admin_url: 'http://localhost:8081/wp-admin/post.php?post=42&action=edit',
              sku: 'SKU-1',
              marketplace_id: 'WOOCOMMERCE',
              error_code: null,
              error_message: null,
              issues: [],
              warnings: [],
              updated_at: null,
            },
          ],
        }}
        onBulkPublish={onBulkPublish}
        onDismissPublishSummary={onDismissPublishSummary}
      />,
    );

    expect(screen.getByText('Магазин WooCommerce подключён')).toBeInTheDocument();
    expect(screen.getByText('Результат публикации в WooCommerce')).toBeInTheDocument();
    expect(
      screen.getByText('Всего: 1 · Опубликовано: 1 · Не подтверждено: 0 · С ошибкой: 0'),
    ).toBeInTheDocument();
    expect(screen.getByRole('link', { name: '#42 · Открыть в магазине' })).toHaveAttribute(
      'href',
      'http://localhost:8081/product/kamera/',
    );

    fireEvent.click(screen.getByRole('button', { name: 'Опубликовать выбранные в магазин' }));
    expect(onBulkPublish).toHaveBeenCalledOnce();
  });

  it('не дублирует заголовок бейджем и описанием на этапах MATCHING и GENERATING_CARDS', () => {
    const { rerender } = renderWithProviders(
      <JobReviewSection
        progress={{
          ...progress,
          workflow_status: 'MATCHING',
          percent: 50,
          cards_total: 0,
          is_terminal: false,
        }}
        cards={[]}
        selectedIds={[]}
        onToggleSelection={vi.fn()}
        onToggleAllSelection={vi.fn()}
        activeCardId={null}
        onOpenCard={vi.fn()}
        busy={false}
        onBulkReview={vi.fn()}
      />,
    );

    expect(screen.getAllByText('Сопоставление товаров')).toHaveLength(1);

    rerender(
      <JobReviewSection
        progress={{
          ...progress,
          workflow_status: 'GENERATING_CARDS',
          percent: 60,
          cards_total: 1,
          cards_expected: 5,
          is_terminal: false,
        }}
        cards={[]}
        selectedIds={[]}
        onToggleSelection={vi.fn()}
        onToggleAllSelection={vi.fn()}
        activeCardId={null}
        onOpenCard={vi.fn()}
        busy={false}
        onBulkReview={vi.fn()}
      />,
    );

    expect(screen.getAllByText('Создание карточек')).toHaveLength(1);
    expect(screen.getByText('Создание карточек: 20%')).toBeInTheDocument();
  });

  it('сворачивает и разворачивает список карточек вместе с пагинацией', () => {
    renderWithProviders(
      <JobReviewSection
        progress={progress}
        cards={makeCards(15)}
        selectedIds={[]}
        onToggleSelection={vi.fn()}
        onToggleAllSelection={vi.fn()}
        activeCardId={null}
        onOpenCard={vi.fn()}
        busy={false}
        onBulkReview={vi.fn()}
      />,
    );

    const collapseBtn = screen.getByRole('button', { name: 'Свернуть' });
    expect(collapseBtn).toHaveAttribute('aria-expanded', 'true');
    const regionId = collapseBtn.getAttribute('aria-controls');
    expect(regionId).toBeTruthy();

    expect(screen.getByText('Товар 1')).toBeVisible();
    expect(screen.getByRole('navigation', { name: 'Товары из каталога' })).toBeVisible();

    fireEvent.click(collapseBtn);

    const expandBtn = screen.getByRole('button', { name: 'Развернуть' });
    expect(expandBtn).toHaveAttribute('aria-expanded', 'false');
    expect(document.getElementById(regionId!)).toHaveAttribute('aria-hidden', 'true');

    fireEvent.click(expandBtn);

    expect(screen.getByRole('button', { name: 'Свернуть' })).toHaveAttribute(
      'aria-expanded',
      'true',
    );
    expect(screen.getByText('Товар 1')).toBeVisible();
  });
});
