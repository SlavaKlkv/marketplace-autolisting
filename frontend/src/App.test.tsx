import { fireEvent, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import i18n from './i18n';
import { App } from './App';

const fetchMeta = vi.fn();
const fetchJobProgress = vi.fn();
const fetchCards = vi.fn();
const fetchAdminJobs = vi.fn();
const fetchAdminJob = vi.fn();
const fetchAdminEvidence = vi.fn();
const fetchAdminPrices = vi.fn();
const fetchAdminPages = vi.fn();
const fetchAdminBlocks = vi.fn();
const getMarketplaceStatus = vi.fn();
const getJobPublications = vi.fn();

vi.mock('./api/client', async () => {
  const actual = await vi.importActual<typeof import('./api/client')>('./api/client');
  return {
    ...actual,
    fetchMeta: (...args: unknown[]) => fetchMeta(...args),
    fetchJobProgress: (...args: unknown[]) => fetchJobProgress(...args),
    fetchCards: (...args: unknown[]) => fetchCards(...args),
    fetchAdminJobs: (...args: unknown[]) => fetchAdminJobs(...args),
    fetchAdminJob: (...args: unknown[]) => fetchAdminJob(...args),
    fetchAdminEvidence: (...args: unknown[]) => fetchAdminEvidence(...args),
    fetchAdminPrices: (...args: unknown[]) => fetchAdminPrices(...args),
    fetchAdminPages: (...args: unknown[]) => fetchAdminPages(...args),
    fetchAdminBlocks: (...args: unknown[]) => fetchAdminBlocks(...args),
    getMarketplaceStatus: (...args: unknown[]) => getMarketplaceStatus(...args),
    getJobPublications: (...args: unknown[]) => getJobPublications(...args),
  };
});

vi.mock('./adapters/telegram', () => ({
  getTelegramContext: () => ({
    isTelegramEnvironment: false,
    initData: '',
    languageCode: null,
  }),
  isTelegramEnvironment: () => false,
}));

describe('App shell', () => {
  beforeEach(async () => {
    vi.clearAllMocks();
    window.localStorage.clear();
    window.history.pushState({}, '', '/');
    await i18n.changeLanguage('ru');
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
      job_id: 'job-77',
      workflow_status: 'READY_FOR_REVIEW',
      processing_outcome: 'COMPLETED',
      stages_total: 3,
      stages_succeeded: 3,
      stages_failed: 0,
      stages_running: 0,
      percent: 100,
      cards_total: 0,
      cards_approved: 0,
      open_clarifications: 0,
      current_clarification_id: null,
      is_terminal: true,
    });
    fetchCards.mockResolvedValue([]);
    fetchAdminJobs.mockResolvedValue({
      items: [
        {
          id: 'job-77',
          workflow_status: 'READY_FOR_REVIEW',
          processing_outcome: 'COMPLETED',
          external_user_id: null,
          error_summary: null,
          created_at: null,
          updated_at: null,
        },
      ],
      total: 1,
    });
    fetchAdminJob.mockResolvedValue({
      job: {
        id: 'job-77',
        workflow_status: 'READY_FOR_REVIEW',
        processing_outcome: 'COMPLETED',
        external_user_id: null,
        error_summary: null,
        created_at: null,
        updated_at: null,
      },
      task_description: null,
      counts: { cards: 0 },
      ai_usage_calls: 0,
      stages: [],
      issues: [],
    });
    fetchAdminEvidence.mockResolvedValue([]);
    fetchAdminPrices.mockResolvedValue([]);
    fetchAdminPages.mockResolvedValue([]);
    fetchAdminBlocks.mockResolvedValue([]);
    fetchMeta.mockResolvedValue({
      app_name: 'MP AutoListing',
      environment: 'test',
      api_version: 'v1',
      default_ui_locale: 'ru',
      supported_locales: ['ru', 'en', 'zh-CN'],
      supported_formats: ['PDF'],
      limits: {
        max_file_size_mib: 256,
        max_task_size_gib: 1,
        max_files_per_task: 20,
        max_pdf_pages: 500,
        multipart_threshold_mib: 20,
      },
      currencies: [
        { code: 'USD', minor_units: 2 },
        { code: 'RUB', minor_units: 2 },
        { code: 'JPY', minor_units: 0 },
      ],
      locale_currencies: { ru: 'RUB', en: 'USD', 'zh-CN': 'CNY' },
      external_search_enabled: false,
      ai_attribute_generation_enabled: false,
    });
  });

  it('отображает Mini App, переключает вкладку, локаль и тему оформления', async () => {
    const { render } = await import('@testing-library/react');
    render(<App />);

    expect(screen.getByRole('heading', { name: 'MP AutoListing' })).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.getByText('Загрузите каталог или прайс-лист')).toBeInTheDocument(),
    );

    fireEvent.click(screen.getByRole('button', { name: 'Светлая тема' }));
    expect(document.documentElement.getAttribute('data-theme')).toBe('light');

    fireEvent.click(screen.getByText('Дашборд'));
    await waitFor(() => expect(screen.getByText('Мониторинг обработок')).toBeInTheDocument());

    fireEvent.click(screen.getByText('EN'));
    expect(screen.getByText('Processing monitor')).toBeInTheDocument();

    fireEvent.click(screen.getByText('中文'));
    expect(screen.getByText('处理监控')).toBeInTheDocument();
  });

  it('открывает admin-маршрут по pathname /admin', async () => {
    window.history.pushState({}, '', '/admin');
    const { render } = await import('@testing-library/react');
    render(<App />);
    await waitFor(() => expect(screen.getByText('Мониторинг обработок')).toBeVisible());
  });

  it('сохраняет состояние вкладок при переключении между Мастером и Дашбордом', async () => {
    const { render } = await import('@testing-library/react');
    render(<App />);

    fireEvent.click(screen.getByText('Дашборд'));
    await waitFor(() => expect(screen.getByText('Мониторинг обработок')).toBeInTheDocument());
    const actorInput = screen.getByLabelText('Оператор (опционально)');
    fireEvent.change(actorInput, { target: { value: 'ops-1' } });

    fireEvent.click(screen.getByText('Мастер'));
    await waitFor(() => expect(screen.getByText('Загрузите каталог или прайс-лист')).toBeVisible());
    expect(screen.queryByText('Мониторинг обработок')).not.toBeInTheDocument();

    fireEvent.click(screen.getByText('Дашборд'));
    await waitFor(() =>
      expect(screen.getByLabelText('Оператор (опционально)')).toHaveValue('ops-1'),
    );
  });

  it('возвращает на главную начальную страницу при нажатии на бренд', async () => {
    window.history.pushState({}, '', '/admin');
    const { render } = await import('@testing-library/react');
    render(<App />);

    await waitFor(() => expect(screen.getByText('Мониторинг обработок')).toBeVisible());

    const brandLink = screen.getByRole('link', { name: /MP AutoListing/i });
    fireEvent.click(brandLink);

    expect(window.location.pathname).toBe('/');
    await waitFor(() => expect(screen.getByText('Загрузите каталог или прайс-лист')).toBeVisible());
    expect(screen.queryByText('Мониторинг обработок')).not.toBeInTheDocument();
  });

  it('в Telegram-окружении оставляет у ссылки-бренда доступное имя при скрытом тексте', async () => {
    document.documentElement.setAttribute('data-tg-webapp', 'true');
    try {
      const { render } = await import('@testing-library/react');
      render(<App />);

      const brandLink = screen.getByRole('link', { name: 'MP AutoListing' });
      expect(brandLink).toHaveAttribute('aria-label', 'MP AutoListing');
      expect(brandLink.querySelector('.mp-shell-brand-text')).not.toBeNull();
    } finally {
      document.documentElement.removeAttribute('data-tg-webapp');
    }
  });

  it('открывает загрузку из дашборда в Мастере', async () => {
    window.history.pushState({}, '', '/admin');
    const { render } = await import('@testing-library/react');
    render(<App />);

    await waitFor(() => expect(screen.getByText('Мониторинг обработок')).toBeVisible());
    await waitFor(() => expect(screen.getByText('job-77')).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: /job-77/ }));
    await waitFor(() => expect(screen.getByText('Детали загрузки')).toBeInTheDocument());

    const scrollToSpy = vi.spyOn(window, 'scrollTo').mockImplementation(() => {});
    try {
      fireEvent.click(screen.getByRole('button', { name: 'Открыть в мастере' }));

      await waitFor(() => expect(window.location.pathname).toBe('/'));
      expect(window.location.search).toContain('job_id=job-77');
      await waitFor(() => expect(fetchJobProgress).toHaveBeenCalledWith('job-77'));
      // Мастер открывается с самого верха: прокрутка дашборда не наследуется.
      expect(scrollToSpy).toHaveBeenCalledWith({ top: 0 });
    } finally {
      scrollToSpy.mockRestore();
    }
  });
});
