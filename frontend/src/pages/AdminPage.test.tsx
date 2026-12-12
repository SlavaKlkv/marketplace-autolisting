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
    restartFailedScope: vi.fn(),
  };
});

describe('AdminPage', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    fetchAdminPages.mockResolvedValue([]);
    fetchAdminBlocks.mockResolvedValue([]);
  });

  it('рендерит диагностическую панель и поле токена', () => {
    renderWithProviders(<AdminPage />);
    expect(screen.getByText('Панель оператора')).toBeInTheDocument();
    expect(screen.getByLabelText('Токен доступа')).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Токен доступа'), { target: { value: 'secret' } });
    expect(screen.getByDisplayValue('secret')).toBeInTheDocument();
  });

  it('загружает список задач и открывает детали', async () => {
    fetchAdminJobs.mockResolvedValue([
      {
        id: 'job-7',
        workflow_status: 'FAILED',
        processing_outcome: 'ERROR',
        external_user_id: null,
        error_summary: null,
        created_at: null,
        updated_at: null,
      },
    ]);
    fetchAdminJob.mockResolvedValue({
      job: {
        id: 'job-7',
        workflow_status: 'FAILED',
        processing_outcome: 'ERROR',
        external_user_id: null,
        error_summary: null,
        created_at: null,
        updated_at: null,
      },
      task_description: null,
      counts: { cards: 1 },
      ai_usage_calls: 0,
      stages: [],
      issues: [],
    });
    fetchAdminEvidence.mockResolvedValue([]);
    fetchAdminPrices.mockResolvedValue([]);

    renderWithProviders(<AdminPage />);
    fireEvent.change(screen.getByLabelText('Токен доступа'), { target: { value: 'tok' } });
    fireEvent.click(screen.getByRole('button', { name: 'Показать загрузки' }));

    await waitFor(() => expect(screen.getByText('job-7')).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: 'job-7' }));
    await waitFor(() => expect(screen.getByText('Детали загрузки')).toBeInTheDocument());
    expect(fetchAdminJob).toHaveBeenCalledWith('job-7', { token: 'tok' });

    fireEvent.click(screen.getByRole('button', { name: 'Свернуть' }));
    await waitFor(() => expect(screen.queryByText('Детали загрузки')).not.toBeInTheDocument());
  });
});
