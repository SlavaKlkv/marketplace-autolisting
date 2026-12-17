import { act, renderHook } from '@testing-library/react';
import type { ReactNode } from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import i18n from '../i18n';
import { adminNoticeMessage, AdminWorkspaceProvider, useAdminWorkspace } from './useAdminWorkspace';

function adminWrapper({ children }: { children: ReactNode }) {
  return <AdminWorkspaceProvider>{children}</AdminWorkspaceProvider>;
}

const fetchAdminJobs = vi.fn();
const fetchAdminJob = vi.fn();
const fetchAdminEvidence = vi.fn();
const fetchAdminPrices = vi.fn();
const fetchAdminPages = vi.fn();
const fetchAdminBlocks = vi.fn();
const fetchQualityReport = vi.fn();
const restartFailedScope = vi.fn();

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
}));

describe('useAdminWorkspace', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    fetchAdminPages.mockResolvedValue([]);
    fetchAdminBlocks.mockResolvedValue([]);
    fetchQualityReport.mockResolvedValue(null);
  });

  it('загружает список задач', async () => {
    fetchAdminJobs.mockResolvedValue([
      { id: 'job-1', workflow_status: 'DONE', processing_outcome: 'OK' },
    ]);
    const { result } = renderHook(() => useAdminWorkspace(), { wrapper: adminWrapper });

    act(() => {
      result.current.setActor('ops');
    });
    await act(async () => {
      await result.current.loadJobs();
    });

    expect(fetchAdminJobs).toHaveBeenCalledWith({ actor: 'ops' });
    expect(result.current.jobs).toHaveLength(1);
    expect(adminNoticeMessage(result.current.jobsStatus!)).toContain('1');
    expect(result.current.jobsStatus?.tone).toBe('success');
    await i18n.changeLanguage('en');
    expect(adminNoticeMessage(result.current.jobsStatus!)).toBe('Uploads found: 1');
    await i18n.changeLanguage('zh-CN');
    expect(adminNoticeMessage(result.current.jobsStatus!)).toBe('找到上传：1');
    await i18n.changeLanguage('ru');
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
        <AdminWorkspaceProvider onOpenInWizard={onOpenInWizard}>{children}</AdminWorkspaceProvider>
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
