import { fireEvent, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { renderWithProviders } from '../test-utils';
import { MiniAppPage } from './MiniAppPage';

const createJob = vi.fn();
const cancelJob = vi.fn();
const createUploadSession = vi.fn();
const uploadFileForSession = vi.fn();
const completeUpload = vi.fn();
const fetchJobProgress = vi.fn();
const fetchCards = vi.fn();
const fetchCard = vi.fn();
const bulkReviewCards = vi.fn();
const reviewCard = vi.fn();
const getMarketplaceStatus = vi.fn();
const getJobPublications = vi.fn();
const publishCardsBulk = vi.fn();
const checkCardReadiness = vi.fn();

vi.mock('../api/client', async () => {
  const actual = await vi.importActual<typeof import('../api/client')>('../api/client');
  return {
    ...actual,
    createJob: (...args: unknown[]) => createJob(...args),
    cancelJob: (...args: unknown[]) => cancelJob(...args),
    createUploadSession: (...args: unknown[]) => createUploadSession(...args),
    uploadFileForSession: (...args: unknown[]) => uploadFileForSession(...args),
    completeUpload: (...args: unknown[]) => completeUpload(...args),
    fetchJobProgress: (...args: unknown[]) => fetchJobProgress(...args),
    fetchCards: (...args: unknown[]) => fetchCards(...args),
    fetchCard: (...args: unknown[]) => fetchCard(...args),
    bulkReviewCards: (...args: unknown[]) => bulkReviewCards(...args),
    reviewCard: (...args: unknown[]) => reviewCard(...args),
    getMarketplaceStatus: (...args: unknown[]) => getMarketplaceStatus(...args),
    getJobPublications: (...args: unknown[]) => getJobPublications(...args),
    publishCardsBulk: (...args: unknown[]) => publishCardsBulk(...args),
    checkCardReadiness: (...args: unknown[]) => checkCardReadiness(...args),
  };
});

describe('MiniAppPage', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    window.localStorage.clear();
    getMarketplaceStatus.mockResolvedValue({
      provider: 'woocommerce',
      store_url: 'http://localhost:8081',
      admin_url: 'http://localhost:8081/wp-admin/',
      currency: 'RUB',
      credentials: true,
      connected: true,
    });
    getJobPublications.mockResolvedValue([]);
    fetchJobProgress.mockResolvedValue({
      job_id: '00000000-0000-0000-0000-000000000001',
      workflow_status: 'RUNNING',
      processing_outcome: 'NONE',
      stages_total: 2,
      stages_succeeded: 1,
      stages_failed: 0,
      stages_running: 1,
      percent: 40,
      cards_total: 1,
      cards_approved: 0,
      open_clarifications: 0,
      current_clarification_id: null,
      is_terminal: false,
    });
    fetchCards.mockResolvedValue([
      {
        card_id: 'card-1',
        version: 1,
        fingerprint: 'fp',
        approval_status: 'PENDING',
        processing_job_id: 'job',
        category_code: null,
        category_path: null,
        title: 'Товар',
        price: null,
      },
    ]);
    fetchCard.mockResolvedValue({
      card_id: 'card-1',
      version: 1,
      fingerprint: 'fp',
      approval_status: 'PENDING',
      processing_job_id: 'job',
      category_code: null,
      category_path: null,
      title: 'Товар',
      price: null,
      payload: {},
      field_origins: {},
      locales: [
        {
          locale: 'ru',
          title: 'Товар',
          description: 'd',
          original_title: '商品',
          original_description: '描述',
          original_language: 'zh',
          is_original: false,
          origin_label: '',
          fields: {},
        },
      ],
      review_items: [],
      media: [],
      sources: [
        {
          document_id: 'doc-1',
          filename: 'catalog.pdf',
          source_format: 'PDF',
          mime_type: 'application/pdf',
          extraction_routes: ['LLM'],
          total_pages: 5,
          locations: [
            {
              locator: 'page=2',
              page_number: 2,
              sheet_name: null,
              preview_url: '/api/v1/cards/card-1/sources/doc-1/preview?page=2',
            },
          ],
          preview_url: '/api/v1/cards/card-1/sources/doc-1/preview',
          can_preview: true,
        },
      ],
      clarifications: [],
      readiness: { ready: true, checks: [] },
      approval_current: true,
    });
  });

  it('показывает пошаговый сценарий загрузки и свёрнутый вход по коду', () => {
    renderWithProviders(<MiniAppPage />);
    expect(screen.getByText('Загрузка каталога')).toBeInTheDocument();
    expect(screen.getByText('Подготовка карточек')).toBeInTheDocument();
    expect(screen.getByText('Проверка и размещение')).toBeInTheDocument();
    expect(screen.getByText('Загрузите каталог или прайс-лист')).toBeInTheDocument();

    fireEvent.click(screen.getByText('Открыть по id загрузки'));
    fireEvent.change(screen.getByLabelText('ID загрузки'), {
      target: { value: '00000000-0000-0000-0000-000000000001' },
    });
    expect(screen.getByDisplayValue('00000000-0000-0000-0000-000000000001')).toBeInTheDocument();
  });

  it('загружает задачу, переходит к проверке карточек и показывает детали товара', async () => {
    renderWithProviders(<MiniAppPage />);

    fireEvent.click(screen.getByText('Открыть по id загрузки'));
    fireEvent.change(screen.getByLabelText('ID загрузки'), {
      target: { value: '00000000-0000-0000-0000-000000000001' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Открыть' }));

    await waitFor(() => expect(fetchJobProgress).toHaveBeenCalled());
    await waitFor(() => expect(screen.getByText('Проверка карточек')).toBeInTheDocument());
    expect(screen.queryByText('Карточка товара')).not.toBeInTheDocument();

    fireEvent.click(screen.getByText('Товар'));
    await waitFor(() => expect(screen.getByText('Карточка товара')).toBeInTheDocument());
    expect(screen.queryByText('Проверка карточек')).not.toBeInTheDocument();
    expect(screen.getByText('Источник')).toBeInTheDocument();
    expect(screen.getByText('Без категории')).toBeInTheDocument();
    expect(screen.queryByText('WooCommerce')).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Назад к списку/ }));
    await waitFor(() => expect(screen.getByText('Проверка карточек')).toBeInTheDocument());
    expect(screen.queryByText('Карточка товара')).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Назад к загрузке/ }));
    await waitFor(() =>
      expect(screen.getByText('Загрузите каталог или прайс-лист')).toBeInTheDocument(),
    );
  });

  it('отменяет обработку и показывает конечный статус', async () => {
    const jobId = '00000000-0000-0000-0000-000000000001';
    fetchCards.mockResolvedValue([]);
    fetchJobProgress
      .mockResolvedValueOnce({
        job_id: jobId,
        workflow_status: 'PROCESSING',
        processing_outcome: 'IN_PROGRESS',
        stages_total: 1,
        stages_succeeded: 0,
        stages_failed: 0,
        stages_running: 1,
        percent: 20,
        cards_total: 0,
        cards_approved: 0,
        open_clarifications: 0,
        current_clarification_id: null,
        is_terminal: false,
      })
      .mockResolvedValue({
        job_id: jobId,
        workflow_status: 'CANCELLED',
        processing_outcome: 'CANCELLED',
        stages_total: 1,
        stages_succeeded: 0,
        stages_failed: 0,
        stages_running: 0,
        percent: 20,
        cards_total: 0,
        cards_approved: 0,
        open_clarifications: 0,
        current_clarification_id: null,
        is_terminal: true,
      });
    cancelJob.mockResolvedValue({ id: jobId, workflow_status: 'CANCELLED' });
    renderWithProviders(<MiniAppPage />);
    fireEvent.click(screen.getByText('Открыть по id загрузки'));
    fireEvent.change(screen.getByLabelText('ID загрузки'), { target: { value: jobId } });
    fireEvent.click(screen.getByRole('button', { name: 'Открыть' }));
    const button = await screen.findByRole('button', { name: 'Отменить обработку' });
    fireEvent.click(button);
    await waitFor(() => expect(cancelJob).toHaveBeenCalledWith(jobId));
    await waitFor(() =>
      expect(screen.getByText('Обработка была остановлена.')).toBeInTheDocument(),
    );
    expect(screen.queryByRole('button', { name: 'Отменить обработку' })).not.toBeInTheDocument();
  });

  it('отмена загрузки прерывает аплоад, отменяет задачу и показывает уведомление', async () => {
    const jobId = '00000000-0000-0000-0000-000000000009';
    createJob.mockResolvedValue({ id: jobId });
    createUploadSession.mockResolvedValue({
      upload_session_id: 's1',
      object_key: 'obj/1',
      bucket: 'b',
      upload_url: 'https://s3/put',
      headers: {},
      multipart: false,
    });
    uploadFileForSession.mockImplementation(
      (_file: File, _session: unknown, signal?: AbortSignal) =>
        new Promise((_resolve, reject) => {
          signal?.addEventListener('abort', () =>
            reject(Object.assign(new Error('Aborted'), { name: 'AbortError' })),
          );
        }),
    );
    cancelJob.mockResolvedValue({ id: jobId, workflow_status: 'CANCELLED' });

    renderWithProviders(<MiniAppPage />);
    const input = document.querySelector('input[type="file"]') as HTMLInputElement;
    const file = new File(['a'], 'catalog-a.pdf', { type: 'application/pdf' });
    fireEvent.change(input, { target: { files: [file] } });
    fireEvent.click(screen.getByRole('button', { name: 'Создать карточки' }));

    const cancelBtn = await screen.findByRole('button', { name: 'Отменить загрузку' });
    fireEvent.click(cancelBtn);

    await waitFor(() => expect(cancelJob).toHaveBeenCalledWith(jobId));
    await waitFor(() => expect(screen.getByText(/Загрузка отменена/)).toBeInTheDocument());
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('использует meta для форматов и лимитов', () => {
    renderWithProviders(
      <MiniAppPage
        meta={{
          app_name: 'mpa',
          environment: 'test',
          api_version: 'v1',
          default_ui_locale: 'ru',
          supported_locales: ['ru'],
          supported_formats: ['ONLY-PDF'],
          limits: {
            max_file_size_mib: 11,
            max_task_size_gib: 2,
            max_files_per_task: 3,
            max_pdf_pages: 9,
            multipart_threshold_mib: 4,
          },
          external_search_enabled: false,
          ai_attribute_generation_enabled: false,
        }}
      />,
    );

    expect(screen.getByText(/ONLY-PDF/)).toBeInTheDocument();
    expect(screen.getByText(/до 11 МБ/)).toBeInTheDocument();
  });

  it('циклически переключает карточки по стрелкам вперёд и назад', async () => {
    const jobId = '00000000-0000-0000-0000-000000000001';
    fetchCards.mockResolvedValue([
      {
        card_id: 'card-1',
        version: 1,
        fingerprint: 'fp-1',
        approval_status: 'PENDING',
        processing_job_id: jobId,
        category_code: null,
        category_path: null,
        title: 'Товар 1',
        price: null,
      },
      {
        card_id: 'card-2',
        version: 1,
        fingerprint: 'fp-2',
        approval_status: 'PENDING',
        processing_job_id: jobId,
        category_code: null,
        category_path: null,
        title: 'Товар 2',
        price: null,
      },
    ]);
    fetchCard.mockImplementation(async (cardId: string) => ({
      card_id: cardId,
      version: 1,
      fingerprint: `fp-${cardId}`,
      approval_status: 'PENDING',
      processing_job_id: jobId,
      category_code: null,
      category_path: null,
      title: cardId === 'card-1' ? 'Товар 1' : 'Товар 2',
      price: null,
      payload: {},
      field_origins: {},
      locales: [
        {
          locale: 'ru',
          title: cardId === 'card-1' ? 'Товар 1' : 'Товар 2',
          description: 'd',
          original_title: '商品',
          original_description: '描述',
          original_language: 'zh',
          is_original: false,
          origin_label: '',
          fields: {},
        },
      ],
      review_items: [],
      media: [],
      sources: [
        {
          document_id: 'doc-1',
          filename: 'catalog.pdf',
          source_format: 'PDF',
          mime_type: 'application/pdf',
          extraction_routes: ['LLM'],
          total_pages: 5,
          locations: [
            {
              locator: 'page=2',
              page_number: 2,
              sheet_name: null,
              preview_url: '/api/v1/cards/card-1/sources/doc-1/preview?page=2',
            },
          ],
          preview_url: '/api/v1/cards/card-1/sources/doc-1/preview',
          can_preview: true,
        },
      ],
      clarifications: [],
      readiness: { ready: true, checks: [] },
      approval_current: true,
    }));

    renderWithProviders(<MiniAppPage />);
    fireEvent.click(screen.getByText('Открыть по id загрузки'));
    fireEvent.change(screen.getByLabelText('ID загрузки'), { target: { value: jobId } });
    fireEvent.click(screen.getByRole('button', { name: 'Открыть' }));

    await waitFor(() => expect(screen.getByText('Товар 1')).toBeInTheDocument());
    fireEvent.click(screen.getByText('Товар 1'));
    await waitFor(() => expect(screen.getByText('1/2')).toBeInTheDocument());

    const scrollToSpy = vi.spyOn(window, 'scrollTo').mockImplementation(() => {});

    try {
      // На первой карточке стрелка «назад» активна и переносит на последнюю карточку, сохраняя скролл.
      const prevButton = screen.getByRole('button', { name: 'Предыдущая карточка' });
      expect(prevButton).toBeEnabled();
      fireEvent.click(prevButton);
      await waitFor(() => expect(screen.getByText('2/2')).toBeInTheDocument());
      expect(scrollToSpy).not.toHaveBeenCalled();

      // На последней карточке стрелка «вперёд» активна и переносит на первую карточку, сохраняя скролл.
      const nextButton = screen.getByRole('button', { name: 'Следующая карточка' });
      await waitFor(() => expect(nextButton).toBeEnabled());
      fireEvent.click(nextButton);
      await waitFor(() => expect(screen.getByText('1/2')).toBeInTheDocument());
      expect(scrollToSpy).not.toHaveBeenCalled();
    } finally {
      scrollToSpy.mockRestore();
    }
  });

  it('после одобрения и отклонения остаётся на текущей карточке', async () => {
    const jobId = '00000000-0000-0000-0000-000000000001';
    const cards = [
      {
        card_id: 'card-1',
        version: 1,
        fingerprint: 'fp-1',
        approval_status: 'PENDING',
        processing_job_id: jobId,
        category_code: null,
        category_path: null,
        title: 'Товар 1',
        price: null,
      },
      {
        card_id: 'card-2',
        version: 1,
        fingerprint: 'fp-2',
        approval_status: 'PENDING',
        processing_job_id: jobId,
        category_code: null,
        category_path: null,
        title: 'Товар 2',
        price: null,
      },
    ];
    let currentCards = cards;
    fetchCards.mockImplementation(async () => currentCards);
    const makeDetail = (cardId: string) => ({
      card_id: cardId,
      version: 1,
      fingerprint: `fp-${cardId}`,
      approval_status: 'PENDING' as const,
      processing_job_id: jobId,
      category_code: null,
      category_path: null,
      title: cardId === 'card-1' ? 'Товар 1' : 'Товар 2',
      price: null,
      payload: {},
      field_origins: {},
      locales: [
        {
          locale: 'ru',
          title: cardId === 'card-1' ? 'Товар 1' : 'Товар 2',
          description: 'd',
          original_title: '商品',
          original_description: '描述',
          original_language: 'zh',
          is_original: false,
          origin_label: '',
          fields: {},
        },
      ],
      review_items: [],
      media: [],
      sources: [],
      clarifications: [],
      readiness: { ready: true, checks: [] },
      approval_current: true,
    });
    fetchCard.mockImplementation(async (cardId: string) => makeDetail(cardId));
    reviewCard.mockImplementation(async (cardId: string, body: { decision: string }) => {
      currentCards = cards.map((card) =>
        card.card_id === cardId
          ? { ...card, approval_status: body.decision === 'APPROVED' ? 'APPROVED' : 'REJECTED' }
          : card,
      );
      return { ...makeDetail(cardId), approval_status: body.decision };
    });

    renderWithProviders(<MiniAppPage />);
    fireEvent.click(screen.getByText('Открыть по id загрузки'));
    fireEvent.change(screen.getByLabelText('ID загрузки'), { target: { value: jobId } });
    fireEvent.click(screen.getByRole('button', { name: 'Открыть' }));

    await waitFor(() => expect(screen.getByText('Товар 1')).toBeInTheDocument());
    fireEvent.click(screen.getByText('Товар 1'));
    await waitFor(() => expect(screen.getByText('1/2')).toBeInTheDocument());

    fireEvent.click(screen.getByRole('button', { name: 'Одобрить карточку' }));
    await waitFor(() =>
      expect(reviewCard).toHaveBeenCalledWith(
        'card-1',
        expect.objectContaining({ decision: 'APPROVED' }),
      ),
    );
    // После refresh карточка остаётся открытой — та же позиция, а не переход к следующей.
    await waitFor(() => expect(screen.getByText('1/2')).toBeInTheDocument());
    expect(fetchCard).toHaveBeenLastCalledWith('card-1');

    fireEvent.click(screen.getByRole('button', { name: 'Отклонить' }));
    await waitFor(() =>
      expect(reviewCard).toHaveBeenCalledWith(
        'card-1',
        expect.objectContaining({ decision: 'REJECTED' }),
      ),
    );
    expect(screen.getByText('1/2')).toBeInTheDocument();
    expect(fetchCard).toHaveBeenLastCalledWith('card-1');
  });
});

describe('MiniAppPage — баннер готовности к публикации', () => {
  const jobId = '00000000-0000-0000-0000-000000000001';
  const JOB_FIELDS = {
    job_id: jobId,
    workflow_status: 'READY_FOR_REVIEW',
    processing_outcome: 'NONE',
    stages_total: 2,
    stages_succeeded: 2,
    stages_failed: 0,
    stages_running: 0,
    percent: 100,
    cards_total: 2,
    cards_approved: 0,
    open_clarifications: 0,
    current_clarification_id: null,
    is_terminal: false,
  };
  const cardSummaries = [
    {
      card_id: 'card-1',
      version: 1,
      fingerprint: 'fp-1',
      approval_status: 'PENDING',
      processing_job_id: jobId,
      category_code: null,
      category_path: null,
      title: 'Товар 1',
      price: null,
    },
    {
      card_id: 'card-2',
      version: 1,
      fingerprint: 'fp-2',
      approval_status: 'PENDING',
      processing_job_id: jobId,
      category_code: null,
      category_path: null,
      title: 'Товар 2',
      price: null,
    },
  ];
  const makeDetail = (cardId: string, overrides: Record<string, unknown> = {}) => ({
    card_id: cardId,
    version: 1,
    fingerprint: cardId === 'card-1' ? 'fp-1' : 'fp-2',
    approval_status: 'PENDING',
    processing_job_id: jobId,
    category_code: null,
    category_path: null,
    title: cardId === 'card-1' ? 'Товар 1' : 'Товар 2',
    price: null,
    payload: {},
    field_origins: {},
    locales: [
      {
        locale: 'ru',
        title: cardId === 'card-1' ? 'Товар 1' : 'Товар 2',
        description: 'd',
        original_title: '商品',
        original_description: '描述',
        original_language: 'zh',
        is_original: false,
        origin_label: '',
        fields: {},
      },
    ],
    review_items: [],
    media: [],
    sources: [],
    clarifications: [],
    readiness: { ready: true, checks: [] },
    approval_current: true,
    ...overrides,
  });

  const blockedReport = {
    ready: false,
    computed_fingerprint: 'fp-1',
    checked_remote: false,
    issues: [
      {
        code: 'PRICE_NOT_CONFIRMED',
        severity: 'BLOCKING',
        message: 'Цена продажи должна быть подтверждена.',
        field: 'price',
      },
    ],
  };

  beforeEach(() => {
    vi.clearAllMocks();
    window.localStorage.clear();
    fetchJobProgress.mockResolvedValue(JOB_FIELDS);
    fetchCards.mockResolvedValue(cardSummaries);
    getMarketplaceStatus.mockResolvedValue({
      provider: 'woocommerce',
      store_url: 'http://localhost:8081',
      admin_url: 'http://localhost:8081/wp-admin/',
      currency: 'RUB',
      credentials: true,
      connected: true,
    });
    getJobPublications.mockResolvedValue([]);
    publishCardsBulk.mockResolvedValue({
      total: 0,
      published: 0,
      unconfirmed: 0,
      failed: 0,
      results: [],
    });
  });

  it('не показывает вчерашний отчёт готовности на другой карточке после переключения', async () => {
    fetchCard.mockImplementation(async (cardId: string) => makeDetail(cardId));
    checkCardReadiness.mockResolvedValue(blockedReport);

    renderWithProviders(<MiniAppPage />);
    fireEvent.click(screen.getByText('Открыть по id загрузки'));
    fireEvent.change(screen.getByLabelText('ID загрузки'), { target: { value: jobId } });
    fireEvent.click(screen.getByRole('button', { name: 'Открыть' }));
    await waitFor(() => expect(screen.getByText('Товар 1')).toBeInTheDocument());

    fireEvent.click(screen.getByText('Товар 1'));
    await waitFor(() => expect(screen.getByText('1/2')).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: 'Проверить готовность' }));
    await waitFor(() =>
      expect(screen.getByText('Цена продажи должна быть подтверждена.')).toBeInTheDocument(),
    );

    // Переключаемся на другую карточку — отчёт первой не должен «переезжать» сюда.
    fireEvent.click(screen.getByRole('button', { name: 'Следующая карточка' }));
    await waitFor(() => expect(screen.getByText('2/2')).toBeInTheDocument());
    await waitFor(() => expect(screen.getByDisplayValue('Товар 2')).toBeInTheDocument());
    expect(screen.queryByText('Цена продажи должна быть подтверждена.')).not.toBeInTheDocument();

    // Возвращаемся обратно — старый отчёт уже показан и не всплывает повторно.
    fireEvent.click(screen.getByRole('button', { name: 'Предыдущая карточка' }));
    await waitFor(() => expect(screen.getByText('1/2')).toBeInTheDocument());
    expect(screen.queryByText('Цена продажи должна быть подтверждена.')).not.toBeInTheDocument();
  });

  it('сбрасывает отчёт готовности после одобрения карточки', async () => {
    let approved = false;
    fetchCard.mockImplementation(async (cardId: string) =>
      makeDetail(cardId, {
        approval_status: approved ? 'APPROVED' : 'PENDING',
        fingerprint: approved ? 'fp-1-next' : 'fp-1',
        version: approved ? 2 : 1,
      }),
    );
    fetchCards.mockImplementation(async () =>
      cardSummaries.map((card) =>
        card.card_id === 'card-1'
          ? {
              ...card,
              approval_status: approved ? 'APPROVED' : 'PENDING',
              version: approved ? 2 : 1,
              fingerprint: approved ? 'fp-1-next' : 'fp-1',
            }
          : card,
      ),
    );
    checkCardReadiness.mockResolvedValue(blockedReport);

    renderWithProviders(<MiniAppPage />);
    fireEvent.click(screen.getByText('Открыть по id загрузки'));
    fireEvent.change(screen.getByLabelText('ID загрузки'), { target: { value: jobId } });
    fireEvent.click(screen.getByRole('button', { name: 'Открыть' }));
    await waitFor(() => expect(screen.getByText('Товар 1')).toBeInTheDocument());

    fireEvent.click(screen.getByText('Товар 1'));
    await waitFor(() => expect(screen.getByText('1/2')).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: 'Проверить готовность' }));
    await waitFor(() =>
      expect(screen.getByText('Цена продажи должна быть подтверждена.')).toBeInTheDocument(),
    );

    // «Одобрить карточку» — версия меняется, старый отчёт про неё не актуален.
    approved = true;
    fireEvent.click(screen.getByRole('button', { name: 'Одобрить карточку' }));
    await waitFor(() => expect(fetchCard).toHaveBeenCalledWith('card-1'));
    await waitFor(() =>
      expect(screen.queryByText('Цена продажи должна быть подтверждена.')).not.toBeInTheDocument(),
    );

    // Даже вернувшись на одобренную карточку, замечание не всплывает повторно.
    if (screen.queryByText('2/2')) {
      fireEvent.click(screen.getByRole('button', { name: 'Предыдущая карточка' }));
      await waitFor(() => expect(screen.getByText('1/2')).toBeInTheDocument());
    }
    expect(screen.queryByText('Цена продажи должна быть подтверждена.')).not.toBeInTheDocument();
  });
});

describe('MiniAppPage — deep-link карточки одноразовый', () => {
  const jobId = '00000000-0000-0000-0000-000000000001';
  const makeDetail = (cardId: string) => ({
    card_id: cardId,
    version: 1,
    fingerprint: `fp-${cardId}`,
    approval_status: 'PENDING',
    processing_job_id: jobId,
    category_code: null,
    category_path: null,
    title: cardId === 'card-1' ? 'Товар 1' : 'Товар 2',
    price: null,
    payload: {},
    field_origins: {},
    locales: [
      {
        locale: 'ru',
        title: cardId === 'card-1' ? 'Товар 1' : 'Товар 2',
        description: 'd',
        original_title: '商品',
        original_description: '描述',
        original_language: 'zh',
        is_original: false,
        origin_label: '',
        fields: {},
      },
    ],
    review_items: [],
    media: [],
    sources: [],
    clarifications: [],
    readiness: { ready: true, checks: [] },
    approval_current: true,
  });

  beforeEach(() => {
    vi.clearAllMocks();
    window.localStorage.clear();
    window.history.replaceState({}, '', '/');
    fetchJobProgress.mockResolvedValue({
      job_id: jobId,
      workflow_status: 'READY_FOR_REVIEW',
      processing_outcome: 'NONE',
      stages_total: 2,
      stages_succeeded: 2,
      stages_failed: 0,
      stages_running: 0,
      percent: 100,
      cards_total: 2,
      cards_approved: 0,
      open_clarifications: 0,
      current_clarification_id: null,
      is_terminal: false,
    });
    fetchCards.mockResolvedValue([
      {
        card_id: 'card-1',
        version: 1,
        fingerprint: 'fp-card-1',
        approval_status: 'PENDING',
        processing_job_id: jobId,
        category_code: null,
        category_path: null,
        title: 'Товар 1',
        price: null,
      },
      {
        card_id: 'card-2',
        version: 1,
        fingerprint: 'fp-card-2',
        approval_status: 'PENDING',
        processing_job_id: jobId,
        category_code: null,
        category_path: null,
        title: 'Товар 2',
        price: null,
      },
    ]);
    fetchCard.mockImplementation(async (cardId: string) => makeDetail(cardId));
    getMarketplaceStatus.mockResolvedValue({
      provider: 'woocommerce',
      store_url: 'http://localhost:8081',
      admin_url: 'http://localhost:8081/wp-admin/',
      currency: 'RUB',
      credentials: true,
      connected: true,
    });
    getJobPublications.mockResolvedValue([]);
  });

  afterEach(() => {
    window.history.replaceState({}, '', '/');
  });

  it('по deep-link открывает карточку и сразу убирает card_id из URL', async () => {
    window.history.replaceState({}, '', `/?job_id=${jobId}&card_id=card-1`);

    renderWithProviders(<MiniAppPage />);

    await waitFor(() => expect(screen.getByText('1/2')).toBeInTheDocument());
    expect(window.location.search).toContain(`job_id=${jobId}`);
    expect(window.location.search).not.toContain('card_id=');

    // Возврат к списку: карточка закрыта, card_id не возвращается.
    fireEvent.click(screen.getByRole('button', { name: /Назад к списку/ }));
    await waitFor(() => expect(screen.getByText('Товар 1')).toBeInTheDocument());
    expect(window.location.search).not.toContain('card_id=');
  });
});
