import type { Page, Route } from '@playwright/test';

const JOB_ID = '11111111-1111-1111-1111-111111111111';
const CARD_ID = '22222222-2222-2222-2222-222222222222';

export const fixtures = {
  jobId: JOB_ID,
  cardId: CARD_ID,
} as const;

async function json(route: Route, body: unknown, status = 200) {
  await route.fulfill({
    status,
    contentType: 'application/json',
    body: JSON.stringify(body),
  });
}

export interface MockCoreApiOptions {
  /** Переопределение лимитов из `/api/v1/meta` (например, уменьшенный лимит на файл). */
  limits?: Partial<{
    max_file_size_mib: number;
    max_task_size_gib: number;
    max_files_per_task: number;
    max_pdf_pages: number;
    multipart_threshold_mib: number;
  }>;
}

/** Ставит маршруты API так, чтобы e2e не зависел от живого backend. */
export async function mockCoreApi(page: Page, options: MockCoreApiOptions = {}) {
  await page.route('**/api/v1/**', async (route) => {
    const url = new URL(route.request().url());
    const { pathname } = url;
    const method = route.request().method();

    if (pathname === '/api/v1/meta' && method === 'GET') {
      await json(route, {
        app_name: 'MP AutoListing',
        environment: 'test',
        api_version: 'v1',
        default_ui_locale: 'ru',
        supported_locales: ['ru', 'en', 'zh-CN'],
        supported_formats: ['PDF', 'CSV'],
        limits: {
          max_file_size_mib: 256,
          max_task_size_gib: 1,
          max_files_per_task: 20,
          max_pdf_pages: 500,
          multipart_threshold_mib: 20,
          ...options.limits,
        },
        currencies: [
          { code: 'USD', minor_units: 2 },
          { code: 'EUR', minor_units: 2 },
          { code: 'CNY', minor_units: 2 },
          { code: 'RUB', minor_units: 2 },
          { code: 'KZT', minor_units: 2 },
        ],
        locale_currencies: { ru: 'RUB', en: 'USD', 'zh-CN': 'CNY' },
        external_search_enabled: false,
        ai_attribute_generation_enabled: false,
      });
      return;
    }

    if (pathname === `/api/v1/jobs/${JOB_ID}/progress` && method === 'GET') {
      await json(route, {
        job_id: JOB_ID,
        workflow_status: 'READY_FOR_REVIEW',
        processing_outcome: 'NONE',
        stages_total: 4,
        stages_succeeded: 4,
        stages_failed: 0,
        stages_running: 0,
        percent: 100,
        cards_total: 1,
        cards_approved: 0,
        open_clarifications: 0,
        current_clarification_id: null,
        is_terminal: false,
      });
      return;
    }

    if (
      pathname === '/api/v1/cards' &&
      method === 'GET' &&
      url.searchParams.get('job_id') === JOB_ID
    ) {
      await json(route, [
        {
          card_id: CARD_ID,
          version: 1,
          fingerprint: 'fp-e2e',
          approval_status: 'PENDING',
          processing_job_id: JOB_ID,
          category_code: null,
          category_path: null,
          title: 'E2E Товар',
          price: { amount: '10.00', currency: 'USD' },
        },
      ]);
      return;
    }

    if (pathname === `/api/v1/cards/${CARD_ID}` && method === 'GET') {
      await json(route, {
        card_id: CARD_ID,
        version: 1,
        fingerprint: 'fp-e2e',
        approval_status: 'PENDING',
        processing_job_id: JOB_ID,
        category_code: null,
        category_path: null,
        title: 'E2E Товар',
        price: { amount: '10.00', currency: 'USD' },
        payload: {},
        field_origins: { brand: 'catalog' },
        locales: [
          {
            locale: 'ru',
            title: 'E2E Товар',
            description: 'Описание e2e',
            original_title: 'E2E Product',
            original_description: 'Original description',
            original_language: 'en',
            is_original: false,
            origin_label: '',
            fields: {},
          },
        ],
        review_items: [],
        media: [],
        sources: [
          {
            document_id: '00000000-0000-0000-0000-000000000099',
            filename: 'catalog_e2e.pdf',
            source_format: 'PDF',
            mime_type: 'application/pdf',
            extraction_routes: ['LLM'],
            total_pages: 3,
            locations: [
              {
                locator: 'page=2',
                page_number: 2,
                sheet_name: null,
                preview_url: `/api/v1/cards/${fixtures.cardId}/sources/00000000-0000-0000-0000-000000000099/preview?page=2`,
              },
            ],
            preview_url: `/api/v1/cards/${fixtures.cardId}/sources/00000000-0000-0000-0000-000000000099/preview`,
            can_preview: true,
          },
        ],
        clarifications: [],
        readiness: {
          ready: true,
          checks: [{ code: 'PRICE', ok: true, message: 'ok' }],
        },
        approval_current: true,
      });
      return;
    }

    if (pathname === '/api/v1/admin/jobs' && method === 'GET') {
      // Несколько загрузок нужны, чтобы левая колонка master-detail переполнялась
      // и e2e мог проверить её собственный скролл. Серверная пагинация: отдаём
      // запрошенный срез и общее количество.
      const all = [
        {
          id: JOB_ID,
          workflow_status: 'FAILED',
          processing_outcome: 'ERROR',
          external_user_id: null,
          error_summary: 'stage timeout',
          created_at: null,
          updated_at: null,
          archived_at: null,
        },
        ...Array.from({ length: 14 }, (_, index) => ({
          id: `${String(index + 2).padStart(8, '0')}-0000-0000-0000-000000000000`,
          workflow_status: 'READY_FOR_REVIEW',
          processing_outcome: 'NONE',
          external_user_id: null,
          error_summary: null,
          created_at: null,
          updated_at: null,
          archived_at: null,
        })),
      ];
      const limit = Number(url.searchParams.get('limit') ?? '50');
      const offset = Number(url.searchParams.get('offset') ?? '0');
      const archivedMode = url.searchParams.get('archived') ?? 'exclude';
      const workflowStatus = url.searchParams.get('workflow_status');
      const workflowStatuses = workflowStatus
        ? new Set(
            workflowStatus
              .split(',')
              .map((value) => value.trim())
              .filter(Boolean),
          )
        : null;
      const processingOutcome = url.searchParams.get('processing_outcome');
      const filtered = all.filter((job) => {
        if (archivedMode === 'exclude' && job.archived_at) return false;
        if (archivedMode === 'only' && !job.archived_at) return false;
        if (workflowStatuses && !workflowStatuses.has(job.workflow_status)) return false;
        if (processingOutcome && job.processing_outcome !== processingOutcome) return false;
        return true;
      });
      await json(route, { items: filtered.slice(offset, offset + limit), total: filtered.length });
      return;
    }

    if (pathname === `/api/v1/admin/jobs/${JOB_ID}` && method === 'GET') {
      await json(route, {
        job: {
          id: JOB_ID,
          workflow_status: 'FAILED',
          processing_outcome: 'ERROR',
          external_user_id: null,
          error_summary: 'stage timeout',
          created_at: null,
          updated_at: null,
        },
        task_description: null,
        counts: { cards: 1, documents: 1 },
        ai_usage_calls: 2,
        stages: [
          {
            id: 'stage-1',
            stage_name: 'parse',
            status: 'FAILED',
            attempt: 1,
            source_document_id: null,
            page_id: null,
            cache_hit: false,
            error_code: 'TIMEOUT',
            error_message: 'slow',
          },
        ],
        issues: [],
      });
      return;
    }

    if (pathname === `/api/v1/admin/jobs/${JOB_ID}/evidence` && method === 'GET') {
      await json(route, []);
      return;
    }

    if (pathname === `/api/v1/admin/jobs/${JOB_ID}/prices` && method === 'GET') {
      await json(route, [
        {
          id: 'price-1',
          amount: '10.00',
          currency_code: 'USD',
          scope_confirmed: true,
          raw_text: '$10',
        },
      ]);
      return;
    }

    if (pathname === `/api/v1/admin/jobs/${JOB_ID}/pages` && method === 'GET') {
      await json(route, []);
      return;
    }

    if (pathname === `/api/v1/admin/jobs/${JOB_ID}/blocks` && method === 'GET') {
      await json(route, []);
      return;
    }

    await json(route, { error: { code: 'UNMOCKED', message: pathname } }, 404);
  });
}
