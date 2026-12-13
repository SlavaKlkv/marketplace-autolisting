import { fireEvent, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import * as client from '../../api/client';
import { renderWithProviders } from '../../test-utils';
import { JobToolsPanel } from './JobToolsPanel';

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

  it('показывает «Сводка по обработке», кнопку «Загрузить», а после загрузки — «Данные актуальны», отклонённые и стоимость ИИ', async () => {
    vi.mocked(client.fetchExports).mockResolvedValue([]);
    vi.mocked(client.fetchQualityReport).mockResolvedValueOnce({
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
    });

    renderWithProviders(<JobToolsPanel jobId="job-1" isTerminal={false} busy={false} />);

    expect(screen.getByText('Сводка по обработке')).toBeInTheDocument();
    const loadBtn = screen.getByRole('button', { name: 'Загрузить' });
    fireEvent.click(loadBtn);

    await waitFor(() => {
      expect(screen.getByText('Данные актуальны')).toBeInTheDocument();
      expect(screen.queryByRole('button', { name: 'Загрузить' })).not.toBeInTheDocument();
      expect(screen.getByText('Одобрено карточек: 3')).toBeInTheDocument();
      expect(screen.getByText('Отклонено: 2')).toBeInTheDocument();
      expect(screen.getByText('Токены: 1200 / 800')).toBeInTheDocument();
      expect(screen.getByText('Стоимость ИИ: —')).toBeInTheDocument();
    });
  });
});
