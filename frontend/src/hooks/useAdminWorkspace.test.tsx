import { act, renderHook, waitFor } from '@testing-library/react';
import type { ReactNode } from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import i18n from '../i18n';
import { adminNoticeMessage, AdminWorkspaceProvider, useAdminWorkspace } from './useAdminWorkspace';

function adminWrapper({ children }: { children: ReactNode }) {
  return <AdminWorkspaceProvider isActive={false}>{children}</AdminWorkspaceProvider>;
}

const fetchAdminJobs = vi.fn();
const fetchAdminJob = vi.fn();
const fetchAdminEvidence = vi.fn();
const fetchAdminPrices = vi.fn();
const fetchAdminPages = vi.fn();
const fetchAdminBlocks = vi.fn();
const fetchQualityReport = vi.fn();
const restartFailedScope = vi.fn();
const restoreAdminJob = vi.fn();

vi.mock('../api/client', () => ({
  ApiError: class ApiError extends Error {
    status: number;
    code: string | null;
    constructor(status: number, code: string | null, message: string) {
      super(message);
      this.name = 'ApiError';
      this.status = status;
      this.code = code;
    }
  },
  fetchAdminJobs: (...args: unknown[]) => fetchAdminJobs(...args),
  fetchAdminJob: (...args: unknown[]) => fetchAdminJob(...args),
  fetchAdminEvidence: (...args: unknown[]) => fetchAdminEvidence(...args),
  fetchAdminPrices: (...args: unknown[]) => fetchAdminPrices(...args),
  fetchAdminPages: (...args: unknown[]) => fetchAdminPages(...args),
  fetchAdminBlocks: (...args: unknown[]) => fetchAdminBlocks(...args),
  fetchQualityReport: (...args: unknown[]) => fetchQualityReport(...args),
  restartFailedScope: (...args: unknown[]) => restartFailedScope(...args),
  restoreAdminJob: (...args: unknown[]) => restoreAdminJob(...args),
}));

function page(items: unknown[], total = items.length) {
  return { items, total };
}

describe('useAdminWorkspace', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    fetchAdminJobs.mockResolvedValue(page([]));
    fetchAdminPages.mockResolvedValue([]);
    fetchAdminBlocks.mockResolvedValue([]);
    fetchQualityReport.mockResolvedValue(null);
  });

  it('загружает список задач с пагинацией и отдаёт total', async () => {
    fetchAdminJobs.mockResolvedValue(
      page([{ id: 'job-1', workflow_status: 'DONE', processing_outcome: 'OK' }], 7),
    );
    const { result } = renderHook(() => useAdminWorkspace(), { wrapper: adminWrapper });

    act(() => {
      result.current.setActor('ops');
    });
    await act(async () => {
      await result.current.loadJobs();
    });

    expect(fetchAdminJobs).toHaveBeenCalledWith(
      { actor: 'ops' },
      expect.objectContaining({
        limit: 10,
        offset: 0,
        archived: 'exclude',
        sort: 'created_at',
        order: 'desc',
      }),
    );
    expect(result.current.jobs).toHaveLength(1);
    expect(result.current.jobsTotal).toBe(7);
    expect(adminNoticeMessage(result.current.jobsStatus!)).toContain('7');
    expect(result.current.jobsStatus?.tone).toBe('success');
    await i18n.changeLanguage('en');
    expect(adminNoticeMessage(result.current.jobsStatus!)).toBe('Uploads found: 7');
    await i18n.changeLanguage('zh-CN');
    expect(adminNoticeMessage(result.current.jobsStatus!)).toBe('找到上传：7');
    await i18n.changeLanguage('ru');
  });

  it('автоматически грузит список на активной панели и перезапрашивает при смене фильтров/страницы', async () => {
    const wrapper = ({ children }: { children: ReactNode }) => (
      <AdminWorkspaceProvider isActive>{children}</AdminWorkspaceProvider>
    );
    const { result } = renderHook(() => useAdminWorkspace(), { wrapper });

    await waitFor(() => expect(fetchAdminJobs).toHaveBeenCalledTimes(1));
    expect(fetchAdminJobs).toHaveBeenLastCalledWith(
      {},
      expect.objectContaining({ offset: 0, limit: 10 }),
    );
    // Авто-загрузка тихая: баннера «Найдено загрузок» нет (иначе тулбар дёргается),
    // и кнопка «Обновить» не получает спиннер.
    expect(result.current.jobsStatus).toBeNull();
    expect(result.current.refreshingJobs).toBe(false);

    act(() => {
      result.current.setFilters({
        workflow_status: 'FAILED',
        showArchived: true,
        sort: 'updated_at',
        order: 'asc',
      });
    });
    await waitFor(() => expect(fetchAdminJobs).toHaveBeenCalledTimes(2));
    expect(fetchAdminJobs).toHaveBeenLastCalledWith(
      {},
      expect.objectContaining({
        workflow_status: 'FAILED',
        archived: 'all',
        sort: 'updated_at',
        order: 'asc',
        offset: 0,
      }),
    );

    act(() => {
      result.current.setPage(3);
    });
    await waitFor(() => expect(fetchAdminJobs).toHaveBeenCalledTimes(3));
    expect(fetchAdminJobs).toHaveBeenLastCalledWith({}, expect.objectContaining({ offset: 20 }));

    act(() => {
      result.current.setPageSize(50);
    });
    await waitFor(() => expect(fetchAdminJobs).toHaveBeenCalledTimes(4));
    expect(fetchAdminJobs).toHaveBeenLastCalledWith(
      {},
      expect.objectContaining({ limit: 50, offset: 0 }),
    );
    expect(result.current.page).toBe(1);
    expect(result.current.jobsStatus).toBeNull();

    // Явное «Обновить» показывает баннер результата и спиннер кнопки на время запроса.
    let resolveRefresh!: (value: unknown) => void;
    fetchAdminJobs.mockReturnValueOnce(
      new Promise((resolve) => {
        resolveRefresh = resolve;
      }),
    );
    act(() => {
      result.current.reloadJobs();
    });
    await waitFor(() => expect(result.current.refreshingJobs).toBe(true));
    await act(async () => {
      resolveRefresh(page([], 3));
      await Promise.resolve();
    });
    await waitFor(() => expect(result.current.jobsStatus?.tone).toBe('success'));
    expect(result.current.refreshingJobs).toBe(false);
  });

  it('открывает задачу и перезапускает failed scope', async () => {
    fetchAdminJob.mockResolvedValue({
      job: { id: 'job-1' },
      task_description: null,
      counts: {},
      ai_usage_calls: 0,
      stages: [],
      issues: [],
    });
    fetchAdminEvidence.mockResolvedValue([]);
    fetchAdminPrices.mockResolvedValue([
      { id: 'p1', amount: '10', currency_code: 'USD', scope_confirmed: true, raw_text: null },
    ]);
    restartFailedScope.mockResolvedValue({
      restarted: [{ id: 's1', stage_name: 'parse', attempt: 2 }],
    });

    const { result } = renderHook(() => useAdminWorkspace(), { wrapper: adminWrapper });
    await act(async () => {
      await result.current.openJob('job-1');
    });

    expect(result.current.selectedJobId).toBe('job-1');
    expect(result.current.prices).toHaveLength(1);

    await act(async () => {
      await result.current.restart();
    });

    expect(restartFailedScope).toHaveBeenCalledWith('job-1', { scope: 'failed' }, {});
    expect(fetchAdminJob).toHaveBeenCalledTimes(2);
    expect(result.current.selectedJobId).toBe('job-1');
    expect(adminNoticeMessage(result.current.detailStatus!)).toContain('1');
    expect(result.current.detailStatus?.tone).toBe('success');

    act(() => {
      result.current.closeJob();
    });
    expect(result.current.selectedJobId).toBeNull();
    expect(result.current.detail).toBeNull();
    expect(result.current.detailStatus).toBeNull();
  });

  it('разархивирует загрузку: снимает archived_at в деталях и перезагружает список', async () => {
    const archived = {
      id: 'job-1',
      workflow_status: 'DONE',
      processing_outcome: 'COMPLETED',
      archived_at: '2026-01-01T00:00:00Z',
    };
    fetchAdminJob.mockResolvedValue({
      job: archived,
      task_description: null,
      counts: {},
      ai_usage_calls: 0,
      stages: [],
      issues: [],
    });
    fetchAdminEvidence.mockResolvedValue([]);
    fetchAdminPrices.mockResolvedValue([]);
    restoreAdminJob.mockResolvedValue({ ...archived, archived_at: null });
    fetchAdminJobs.mockResolvedValue(page([{ ...archived, archived_at: null }], 1));

    const { result } = renderHook(() => useAdminWorkspace(), { wrapper: adminWrapper });
    await act(async () => {
      await result.current.openJob('job-1');
    });
    await act(async () => {
      await result.current.restoreJob('job-1');
    });

    expect(restoreAdminJob).toHaveBeenCalledWith('job-1', {});
    expect(result.current.detail?.job.archived_at).toBeNull();
    expect(result.current.detailStatus?.messageKey).toBe('adminJobRestored');
    expect(fetchAdminJobs).toHaveBeenCalledTimes(1);
  });

  it('пишет статус при ApiError', async () => {
    const { ApiError } = await import('../api/client');
    fetchAdminJobs.mockRejectedValue(new ApiError(401, 'UNAUTHORIZED', 'нет доступа'));

    const { result } = renderHook(() => useAdminWorkspace(), { wrapper: adminWrapper });
    await act(async () => {
      await result.current.loadJobs();
    });
    expect(result.current.jobsStatus?.tone).toBe('error');
    expect(adminNoticeMessage(result.current.jobsStatus!)).toBe('нет доступа');
  });

  it('loadingJobs остаётся false во время openJob', async () => {
    let resolveJob!: (value: unknown) => void;
    fetchAdminJob.mockReturnValue(
      new Promise((resolve) => {
        resolveJob = resolve;
      }),
    );
    fetchAdminEvidence.mockResolvedValue([]);
    fetchAdminPrices.mockResolvedValue([]);

    const { result } = renderHook(() => useAdminWorkspace(), { wrapper: adminWrapper });

    let openPromise!: Promise<void>;
    act(() => {
      openPromise = result.current.openJob('job-1');
    });

    expect(result.current.loadingJob).toBe(true);
    expect(result.current.loadingJobs).toBe(false);

    await act(async () => {
      resolveJob({
        job: { id: 'job-1' },
        task_description: null,
        counts: {},
        ai_usage_calls: 0,
        stages: [],
        issues: [],
      });
      await openPromise;
    });

    expect(result.current.loadingJob).toBe(false);
    expect(result.current.loadingJobs).toBe(false);
  });

  it('openInWizard запоминает загрузку и вызывает колбэк перехода в мастер', () => {
    const onOpenInWizard = vi.fn();
    const { result } = renderHook(() => useAdminWorkspace(), {
      wrapper: ({ children }: { children: ReactNode }) => (
        <AdminWorkspaceProvider isActive={false} onOpenInWizard={onOpenInWizard}>
          {children}
        </AdminWorkspaceProvider>
      ),
    });

    act(() => {
      result.current.openInWizard(' job-7 ');
    });
    expect(onOpenInWizard).toHaveBeenCalledWith('job-7');

    act(() => {
      result.current.openInWizard('   ');
    });
    expect(onOpenInWizard).toHaveBeenCalledTimes(1);
  });
});
