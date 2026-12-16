import { act, fireEvent, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import * as client from '../../api/client';
import { renderWithProviders } from '../../test-utils';
import { JobToolsPanel, QUALITY_REFRESH_FEEDBACK_MS } from './JobToolsPanel';

vi.mock('../../api/client', () => ({
  createExport: vi.fn(),
  fetchExports: vi.fn(),
  fetchQualityReport: vi.fn(),
  getExportDownloadUrl: vi.fn(),
  refreshJobFxSnapshot: vi.fn(),
  updateJobInstructions: vi.fn(),
}));

const makeArtifact = (id: string, format: string, createdAt: string) => ({
  id,
  processing_job_id: 'job-1',
  template_code: 'default_woocommerce',
  template_version: '1.0',
  template_fingerprint: 'fp',
  format,
  storage_key: `exports/job-1/${id}.${format.toLowerCase()}`,
  content_sha256: `sha-${id}`,
  locale: 'ru',
  currency_code: 'RUB',
  metadata: {},
  created_at: createdAt,
  reused: false,
});

describe('JobToolsPanel', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('показывает «Экспортировать» без файлов и «Обновить экспорт» после создания, подгружая новые файлы', async () => {
    const firstJson = makeArtifact('a-1', 'JSON', '2026-12-13T10:00:00Z');
    const secondJson = makeArtifact('a-2', 'JSON', '2026-12-13T11:00:00Z');

    vi.mocked(client.fetchExports)
      .mockResolvedValueOnce([])
      .mockResolvedValueOnce([firstJson])
      .mockResolvedValueOnce([secondJson, firstJson]);

    vi.mocked(client.createExport)
      .mockResolvedValueOnce({ job_id: 'job-1', artifacts: [firstJson], reused: false })
      .mockResolvedValueOnce({ job_id: 'job-1', artifacts: [secondJson], reused: false });

    renderWithProviders(<JobToolsPanel jobId="job-1" isTerminal={false} busy={false} />);

    const initialBtn = await screen.findByRole('button', { name: 'Экспортировать' });
    fireEvent.click(initialBtn);

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Обновить экспорт' })).toBeInTheDocument();
      expect(screen.getByText('Экспорт создан')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: 'Обновить экспорт' }));

    await waitFor(() => {
      expect(screen.getByText('Новые файлы экспорта созданы')).toBeInTheDocument();
      expect(screen.getAllByRole('button', { name: 'Скачать' })).toHaveLength(2);
    });
    expect(client.fetchExports).toHaveBeenCalledTimes(3);
  });

  it('сообщает об актуальности экспорта, если сервер переиспользовал артефакты', async () => {
    const existing = makeArtifact('a-1', 'JSON', '2026-12-13T10:00:00Z');
    vi.mocked(client.fetchExports).mockResolvedValue([existing]);
    vi.mocked(client.createExport).mockResolvedValueOnce({
      job_id: 'job-1',
      artifacts: [existing],
      reused: true,
    });

    renderWithProviders(<JobToolsPanel jobId="job-1" isTerminal={false} busy={false} />);

    const refreshBtn = await screen.findByRole('button', { name: 'Обновить экспорт' });
    fireEvent.click(refreshBtn);

    await waitFor(() => {
      expect(
        screen.getByText('Экспорт уже актуален — изменений в карточках нет'),
      ).toBeInTheDocument();
    });
  });

  it('показывает уведомление об успехе и ошибке при обновлении курсов', async () => {
    vi.mocked(client.fetchExports).mockResolvedValue([]);
    vi.mocked(client.refreshJobFxSnapshot)
      .mockResolvedValueOnce({
        snapshot_fingerprint: 'fp-fx-1',
        rates: { USD: '0.01' },
        new_versions: 2,
        unchanged: 1,
      })
      .mockRejectedValueOnce(new Error('network error'));

    renderWithProviders(<JobToolsPanel jobId="job-1" isTerminal={false} busy={false} />);

    const fxBtn = screen.getByRole('button', { name: 'Обновить курсы' });
    fireEvent.click(fxBtn);

    await waitFor(() => {
      expect(
        screen.getByText('Курсы обновлены (новых версий: 2, без изменений: 1)'),
      ).toBeInTheDocument();
    });

    fireEvent.click(fxBtn);

    await waitFor(() => {
      expect(screen.getByText('Не удалось обновить курсы валют')).toBeInTheDocument();
    });
  });

  it('во время обработки оставляет кнопку «Обновить» активной и подгружает свежие данные', async () => {
    vi.mocked(client.fetchExports).mockResolvedValue([]);
    vi.mocked(client.fetchQualityReport)
      .mockResolvedValueOnce({
        job_id: 'job-1',
        persisted: false,
        approved_cards_count: 0,
        ai_cost_actual: null,
        ai_cost_estimated: null,
        ai_cost_unknown: true,
        ai_cost_currency: 'USD',
        metrics: {
          coverage: {},
          conflicts: {},
          cards: { total: 2, approved: 0, rejected: 0, pending: 2 },
          ai: {
            input_tokens: 1200,
            output_tokens: 800,
            cost_per_approved_card: { value: null, basis: 'unknown', currency: 'USD' },
          },
        },
      })
      .mockResolvedValueOnce({
        job_id: 'job-1',
        persisted: false,
        approved_cards_count: 1,
        ai_cost_actual: '0.00120',
        ai_cost_estimated: null,
        ai_cost_unknown: false,
        ai_cost_currency: 'USD',
        metrics: {
          coverage: {},
          conflicts: {},
          cards: { total: 3, approved: 1, rejected: 0, pending: 2 },
          ai: {
            input_tokens: 3400,
            output_tokens: 1500,
            cost_per_approved_card: { value: '0.00120', basis: 'actual', currency: 'USD' },
          },
        },
      });

    renderWithProviders(<JobToolsPanel jobId="job-1" isTerminal={false} busy={false} />);

    expect(screen.getByText('Сводка по обработке')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Загрузить' }));

    await waitFor(() => {
      expect(screen.getByText('Токены: 1200 / 800')).toBeInTheDocument();
      expect(screen.getByText('Стоимость ИИ: —')).toBeInTheDocument();
      expect(screen.getByRole('button', { name: 'Данные обновлены' })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: 'Данные обновлены' }));

    await waitFor(() => {
      expect(screen.getByText('Одобрено карточек: 1')).toBeInTheDocument();
      expect(screen.getByText('Токены: 3400 / 1500')).toBeInTheDocument();
      expect(screen.getByText('Стоимость ИИ: 0.00120 USD')).toBeInTheDocument();
      expect(screen.getByRole('button', { name: 'Данные обновлены' })).toBeInTheDocument();
    });
    expect(client.fetchQualityReport).toHaveBeenCalledTimes(2);
  });

  it('после ручного обновления кратко показывает статус и возвращает «Обновить»', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.mocked(client.fetchExports).mockResolvedValue([]);
    vi.mocked(client.fetchQualityReport)
      .mockResolvedValueOnce({
        job_id: 'job-1',
        persisted: true,
        approved_cards_count: 3,
        ai_cost_actual: null,
        ai_cost_estimated: null,
        ai_cost_unknown: true,
        ai_cost_currency: 'USD',
        metrics: {
          coverage: {},
          conflicts: {},
          cards: { total: 5, approved: 3, rejected: 2, pending: 0 },
          ai: {
            input_tokens: 1200,
            output_tokens: 800,
            cost_per_approved_card: { value: null, basis: 'unknown', currency: 'USD' },
          },
        },
      })
      .mockResolvedValueOnce({
        job_id: 'job-1',
        persisted: true,
        approved_cards_count: 4,
        ai_cost_actual: null,
        ai_cost_estimated: null,
        ai_cost_unknown: true,
        ai_cost_currency: 'USD',
        metrics: {
          coverage: {},
          conflicts: {},
          cards: { total: 5, approved: 4, rejected: 1, pending: 0 },
          ai: {
            input_tokens: 1200,
            output_tokens: 800,
            cost_per_approved_card: { value: null, basis: 'unknown', currency: 'USD' },
          },
        },
      })
      .mockResolvedValueOnce({
        job_id: 'job-1',
        persisted: true,
        approved_cards_count: 4,
        ai_cost_actual: null,
        ai_cost_estimated: null,
        ai_cost_unknown: true,
        ai_cost_currency: 'USD',
        metrics: {
          coverage: {},
          conflicts: {},
          cards: { total: 5, approved: 4, rejected: 1, pending: 0 },
          ai: {
            input_tokens: 1200,
            output_tokens: 800,
            cost_per_approved_card: { value: null, basis: 'unknown', currency: 'USD' },
          },
        },
      });

    renderWithProviders(
      <JobToolsPanel jobId="job-1" isTerminal={true} busy={false} dataSignature="v1" />,
    );

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Обновить' })).toBeInTheDocument();
      expect(screen.getByText('Одобрено карточек: 3')).toBeInTheDocument();
      expect(screen.getByText('Отклонено: 2')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: 'Обновить' }));

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Данные обновлены' })).toBeInTheDocument();
      expect(screen.getByText('Одобрено карточек: 4')).toBeInTheDocument();
      expect(screen.getByText('Отклонено: 1')).toBeInTheDocument();
    });

    await act(async () => {
      await vi.advanceTimersByTimeAsync(QUALITY_REFRESH_FEEDBACK_MS + 50);
    });

    expect(screen.getByRole('button', { name: 'Обновить' })).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Обновить' }));

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Данные актуальны' })).toBeInTheDocument();
    });

    await act(async () => {
      await vi.advanceTimersByTimeAsync(QUALITY_REFRESH_FEEDBACK_MS + 50);
    });

    expect(screen.getByRole('button', { name: 'Обновить' })).toBeInTheDocument();
  });

  it('скачивает артефакт через download-ссылку, не открывая сырой JSON в новой вкладке', async () => {
    const json = makeArtifact('a-1', 'JSON', '2026-12-13T10:00:00Z');
    vi.mocked(client.fetchExports).mockResolvedValue([json]);
    vi.mocked(client.getExportDownloadUrl).mockResolvedValue({
      artifact_id: json.id,
      format: 'JSON',
      content_sha256: json.content_sha256,
      download_url: 'https://s3.test/exports/job-1/x.json?sig=1',
    });

    const created: HTMLAnchorElement[] = [];
    const originalCreateElement = document.createElement.bind(document);
    const createElement = vi.spyOn(document, 'createElement').mockImplementation((tag, options) => {
      const element = originalCreateElement(tag, options);
      if (tag === 'a') {
        created.push(element as HTMLAnchorElement);
        vi.spyOn(element as HTMLAnchorElement, 'click').mockImplementation(() => undefined);
      }
      return element;
    });
    const open = vi.spyOn(window, 'open').mockImplementation(() => null);

    renderWithProviders(<JobToolsPanel jobId="job-1" isTerminal={false} busy={false} />);

    fireEvent.click(await screen.findByRole('button', { name: 'Скачать' }));

    await waitFor(() => {
      expect(client.getExportDownloadUrl).toHaveBeenCalledWith('a-1');
      expect(created.length).toBe(1);
    });
    const anchor = created[0];
    await waitFor(() => {
      expect(anchor.href).toBe('https://s3.test/exports/job-1/x.json?sig=1');
      expect(anchor.download).toBe('export-default_woocommerce.json');
    });
    expect(anchor.click).toHaveBeenCalledTimes(1);
    expect(anchor.isConnected).toBe(false);
    expect(open).not.toHaveBeenCalled();

    createElement.mockRestore();
    open.mockRestore();
  });
});
