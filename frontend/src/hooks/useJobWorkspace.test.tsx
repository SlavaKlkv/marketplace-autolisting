import { act, renderHook } from '@testing-library/react';
import type { ReactNode } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import {
  JobWorkspaceProvider,
  useJobWorkspace,
  useJobWorkspaceLiveProgress,
} from './useJobWorkspace';

function workspaceWrapper({ children }: { children: ReactNode }) {
  return <JobWorkspaceProvider isActive>{children}</JobWorkspaceProvider>;
}

const fetchJobProgress = vi.fn();
const fetchCards = vi.fn();

vi.mock('../api/client', () => ({
  fetchJobProgress: (...args: unknown[]) => fetchJobProgress(...args),
  fetchCards: (...args: unknown[]) => fetchCards(...args),
}));

describe('useJobWorkspace', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.clearAllMocks();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('загружает прогресс и карточки, не открывая карточку автоматически', async () => {
    fetchJobProgress.mockResolvedValue({
      job_id: 'job-1',
      workflow_status: 'RUNNING',
      processing_outcome: 'NONE',
      stages_total: 3,
      stages_succeeded: 1,
      stages_failed: 0,
      stages_running: 1,
      percent: 33,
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
        processing_job_id: 'job-1',
        category_code: null,
        category_path: null,
        title: 'Item',
        price: null,
      },
    ]);

    const { result } = renderHook(() => useJobWorkspace(), { wrapper: workspaceWrapper });

    await act(async () => {
      await result.current.loadJob(' job-1 ');
    });

    expect(result.current.jobId).toBe('job-1');
    expect(result.current.progress?.percent).toBe(33);
    expect(result.current.cards).toHaveLength(1);
    expect(result.current.activeCardId).toBeNull();
  });

  it('не возвращает в карточку после выхода при обновлении или поллинге', async () => {
    const card = {
      card_id: 'card-1',
      version: 1,
      fingerprint: 'fp',
      approval_status: 'PENDING',
      processing_job_id: 'job-1',
      category_code: null,
      category_path: null,
      title: 'Item',
      price: null,
    };
    fetchJobProgress.mockResolvedValue({
      job_id: 'job-1',
      workflow_status: 'RUNNING',
      processing_outcome: 'NONE',
      stages_total: 3,
      stages_succeeded: 1,
      stages_running: 1,
      stages_failed: 0,
      percent: 50,
      cards_total: 1,
      cards_approved: 0,
      open_clarifications: 0,
      current_clarification_id: null,
      is_terminal: false,
    });
    fetchCards.mockResolvedValue([card]);

    const { result } = renderHook(() => useJobWorkspace(), { wrapper: workspaceWrapper });

    await act(async () => {
      await result.current.loadJob('job-1');
    });
    act(() => {
      result.current.setActiveCardId('card-1');
    });
    expect(result.current.activeCardId).toBe('card-1');

    act(() => {
      result.current.setActiveCardId(null);
    });
    expect(result.current.activeCardId).toBeNull();

    fetchJobProgress.mockResolvedValue({
      job_id: 'job-1',
      workflow_status: 'READY_FOR_REVIEW',
      processing_outcome: 'SUCCEEDED',
      stages_total: 3,
      stages_succeeded: 3,
      stages_failed: 0,
      stages_running: 0,
      percent: 100,
      cards_total: 2,
      cards_approved: 0,
      open_clarifications: 0,
      current_clarification_id: null,
      is_terminal: true,
    });
    fetchCards.mockResolvedValue([card, { ...card, card_id: 'card-2', title: 'Item 2' }]);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(2500);
    });

    expect(result.current.cards).toHaveLength(2);
    expect(result.current.activeCardId).toBeNull();
  });

  it('сохраняет открытую карточку при обновлении списка после загрузки фото', async () => {
    fetchJobProgress.mockResolvedValue({ is_terminal: true, cards_total: 1 });
    fetchCards.mockResolvedValue([{ card_id: 'card-1' }]);
    const { result } = renderHook(() => useJobWorkspace(), { wrapper: workspaceWrapper });

    await act(async () => {
      await result.current.loadJob('job-1');
    });
    act(() => result.current.setActiveCardId('card-1'));
    fetchCards.mockResolvedValue([]);

    await act(async () => {
      await result.current.refreshJobData();
    });

    expect(result.current.activeCardId).toBe('card-1');
  });

  it('перезапрашивает пустой список карточек, если прогресс сообщает о карточках', async () => {
    fetchJobProgress.mockResolvedValue({
      job_id: 'job-1',
      workflow_status: 'READY_FOR_REVIEW',
      processing_outcome: 'COMPLETED',
      stages_total: 4,
      stages_succeeded: 4,
      stages_failed: 0,
      stages_running: 0,
      percent: 100,
      cards_total: 40,
      cards_approved: 0,
      open_clarifications: 0,
      current_clarification_id: null,
      is_terminal: true,
    });
    // Первый ответ списка пуст (воркер ещё не закоммитил карточки), второй — уже с карточками.
    fetchCards.mockResolvedValueOnce([]).mockResolvedValueOnce([
      {
        card_id: 'card-1',
        version: 1,
        fingerprint: 'fp',
        approval_status: 'PENDING',
        processing_job_id: 'job-1',
        category_code: null,
        category_path: null,
        title: 'Item',
        price: null,
      },
    ]);

    const { result } = renderHook(() => useJobWorkspace(), { wrapper: workspaceWrapper });

    await act(async () => {
      await result.current.loadJob('job-1');
    });

    expect(fetchCards).toHaveBeenCalledTimes(2);
    expect(result.current.cards).toHaveLength(1);
  });

  it('игнорирует пустой job id и переключает выбор карточек', async () => {
    const { result } = renderHook(() => useJobWorkspace(), { wrapper: workspaceWrapper });

    await act(async () => {
      await result.current.loadJob('   ');
    });
    expect(fetchJobProgress).not.toHaveBeenCalled();

    act(() => {
      result.current.toggleCardSelection('c1', true);
      result.current.toggleCardSelection('c2', true);
      result.current.toggleCardSelection('c1', false);
    });
    expect(result.current.selectedIds).toEqual(['c2']);
  });

  it('считает READY_FOR_REVIEW терминальным статусом после applyWorkflowStatus', async () => {
    fetchJobProgress.mockResolvedValue({
      job_id: 'job-1',
      workflow_status: 'GENERATING_CARDS',
      processing_outcome: 'IN_PROGRESS',
      stages_total: 3,
      stages_succeeded: 2,
      stages_failed: 0,
      stages_running: 1,
      percent: 50,
      cards_total: 1,
      cards_approved: 0,
      open_clarifications: 0,
      current_clarification_id: null,
      is_terminal: false,
    });
    fetchCards.mockResolvedValue([]);
    const { result } = renderHook(() => useJobWorkspace(), { wrapper: workspaceWrapper });

    await act(async () => {
      await result.current.loadJob('job-1');
    });
    act(() => {
      result.current.applyWorkflowStatus('READY_FOR_REVIEW', 'COMPLETED');
    });

    expect(result.current.progress?.is_terminal).toBe(true);
  });

  it('поллит прогресс по таймеру', async () => {
    fetchJobProgress.mockResolvedValue({ percent: 10 });
    fetchCards.mockResolvedValue([]);

    const { result } = renderHook(
      () => ({
        workspace: useJobWorkspace(),
        liveProgress: useJobWorkspaceLiveProgress(),
      }),
      { wrapper: workspaceWrapper },
    );
    await act(async () => {
      await result.current.workspace.loadJob('job-1');
    });

    const callsAfterLoad = fetchJobProgress.mock.calls.length;
    fetchJobProgress.mockResolvedValue({ percent: 55 });

    await act(async () => {
      await vi.advanceTimersByTimeAsync(2500);
    });

    expect(fetchJobProgress.mock.calls.length).toBeGreaterThan(callsAfterLoad);
    expect(result.current.liveProgress?.percent).toBe(55);
  });
});
