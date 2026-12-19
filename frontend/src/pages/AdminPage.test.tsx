import { fireEvent, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { renderWithProviders } from '../test-utils';
import { AdminPage } from './AdminPage';

const fetchAdminJobs = vi.fn();
const fetchAdminJob = vi.fn();
const fetchAdminEvidence = vi.fn();
const fetchAdminPrices = vi.fn();
const fetchAdminPages = vi.fn();
const fetchAdminBlocks = vi.fn();
const restoreAdminJob = vi.fn();

vi.mock('../api/client', async () => {
  const actual = await vi.importActual<typeof import('../api/client')>('../api/client');
  return {
    ...actual,
    fetchAdminJobs: (...args: unknown[]) => fetchAdminJobs(...args),
    fetchAdminJob: (...args: unknown[]) => fetchAdminJob(...args),
    fetchAdminEvidence: (...args: unknown[]) => fetchAdminEvidence(...args),
    fetchAdminPrices: (...args: unknown[]) => fetchAdminPrices(...args),
    fetchAdminPages: (...args: unknown[]) => fetchAdminPages(...args),
    fetchAdminBlocks: (...args: unknown[]) => fetchAdminBlocks(...args),
    restoreAdminJob: (...args: unknown[]) => restoreAdminJob(...args),
    restartFailedScope: vi.fn(),
  };
});

/** AdminPage грузит список сразу — активный admin-провайдер из test-utils. */
function renderAdminPage() {
  return renderWithProviders(<AdminPage />, { adminActive: true });
}

const FAILED_JOB = {
  id: 'job-7',
  workflow_status: 'FAILED',
  processing_outcome: 'ERROR',
  external_user_id: null,
  error_summary: null,
  created_at: null,
  updated_at: null,
};

describe('AdminPage', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    fetchAdminPages.mockResolvedValue([]);
    fetchAdminBlocks.mockResolvedValue([]);
    fetchAdminJobs.mockResolvedValue({ items: [], total: 0 });
  });

  it('рендерит диагностическую панель без поля токена и кнопки «Показать загрузки»', async () => {
    renderAdminPage();
    expect(screen.getByText('Мониторинг обработок')).toBeInTheDocument();
    expect(screen.queryByLabelText('Токен доступа')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Показать загрузки' })).not.toBeInTheDocument();
    await waitFor(() => expect(fetchAdminJobs).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(screen.getByText('Загрузок пока нет')).toBeInTheDocument());
  });

  it('загружает список задач сразу и открывает детали', async () => {
    fetchAdminJobs.mockResolvedValue({ items: [FAILED_JOB], total: 1 });
    fetchAdminJob.mockResolvedValue({
      job: FAILED_JOB,
      task_description: null,
      counts: { cards: 1 },
      ai_usage_calls: 0,
      stages: [],
      issues: [],
    });
    fetchAdminEvidence.mockResolvedValue([]);
    fetchAdminPrices.mockResolvedValue([]);

    renderAdminPage();

    await waitFor(() => expect(screen.getByText('job-7')).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: /job-7/ }));
    await waitFor(() => expect(screen.getByText('Детали загрузки')).toBeInTheDocument());
    expect(fetchAdminJob).toHaveBeenCalledWith('job-7', {});

    fireEvent.click(screen.getByRole('button', { name: /Назад к загрузкам/ }));
    await waitFor(() => expect(screen.queryByText('Детали загрузки')).not.toBeInTheDocument());
  });

  it('передаёт фильтры, сортировку и архив в серверный запрос', async () => {
    renderAdminPage();
    await waitFor(() => expect(fetchAdminJobs).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(screen.getByText('Загрузок пока нет')).toBeInTheDocument());

    fireEvent.change(screen.getByLabelText('Статус'), { target: { value: 'FAILED' } });
    await waitFor(() =>
      expect(fetchAdminJobs).toHaveBeenLastCalledWith(
        {},
        expect.objectContaining({ workflow_status: 'FAILED', offset: 0 }),
      ),
    );

    fireEvent.click(screen.getByLabelText('Показывать архив'));
    await waitFor(() =>
      expect(fetchAdminJobs).toHaveBeenLastCalledWith(
        {},
        expect.objectContaining({ archived: 'all' }),
      ),
    );

    fireEvent.click(screen.getByRole('button', { name: 'По убыванию' }));
    await waitFor(() =>
      expect(fetchAdminJobs).toHaveBeenLastCalledWith(
        {},
        expect.objectContaining({ order: 'asc' }),
      ),
    );
  });

  it('разархивирует загрузку из деталей', async () => {
    const archivedJob = { ...FAILED_JOB, archived_at: '2026-01-01T00:00:00Z' };
    fetchAdminJobs.mockResolvedValue({ items: [archivedJob], total: 1 });
    fetchAdminJob.mockResolvedValue({
      job: archivedJob,
      task_description: null,
      counts: {},
      ai_usage_calls: 0,
      stages: [],
      issues: [],
    });
    fetchAdminEvidence.mockResolvedValue([]);
    fetchAdminPrices.mockResolvedValue([]);
    restoreAdminJob.mockResolvedValue({ ...archivedJob, archived_at: null });

    renderAdminPage();
    await waitFor(() => expect(screen.getByText('job-7')).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: /job-7/ }));
    await waitFor(() =>
      expect(screen.getByRole('button', { name: 'Разархивировать' })).toBeInTheDocument(),
    );

    fireEvent.click(screen.getByRole('button', { name: 'Разархивировать' }));
    await waitFor(() => expect(restoreAdminJob).toHaveBeenCalledWith('job-7', {}));
  });
});
