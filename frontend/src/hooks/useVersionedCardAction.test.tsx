import { act, renderHook } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import '../i18n';
import { useVersionedCardAction } from './useVersionedCardAction';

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
}));

describe('useVersionedCardAction', () => {
  const refreshJob = vi.fn().mockResolvedValue(undefined);
  const reloadCard = vi.fn().mockResolvedValue(undefined);

  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('выполняет действие и обновляет job/card', async () => {
    const { result } = renderHook(() => useVersionedCardAction({ refreshJob, reloadCard }));
    const action = vi.fn().mockResolvedValue(undefined);

    let ok = false;
    await act(async () => {
      ok = await result.current.runCardAction(action);
    });

    expect(ok).toBe(true);
    expect(action).toHaveBeenCalledOnce();
    expect(refreshJob).toHaveBeenCalledOnce();
    expect(reloadCard).toHaveBeenCalledOnce();
    expect(result.current.busy).toBe(false);
  });

  it('показывает successMessage после успешного действия', async () => {
    const { result } = renderHook(() => useVersionedCardAction({ refreshJob, reloadCard }));

    await act(async () => {
      await result.current.runCardAction(async () => undefined, 'Правка применена');
    });

    expect(result.current.status).toBe('Правка применена');
    expect(result.current.statusTone).toBe('success');
  });

  it('показывает staleApproval для STALE_APPROVAL', async () => {
    const { ApiError } = await import('../api/client');
    const { result } = renderHook(() => useVersionedCardAction({ refreshJob, reloadCard }));

    await act(async () => {
      await result.current.runCardAction(async () => {
        throw new ApiError(409, 'STALE_APPROVAL', 'stale');
      });
    });

    expect(result.current.status).toMatch(/устарел|stale|обнови/i);
    expect(result.current.statusTone).toBe('error');
    expect(refreshJob).toHaveBeenCalledOnce();
    expect(reloadCard).toHaveBeenCalledOnce();
  });

  it('перезагружает карточку при CLARIFICATION_STALE', async () => {
    const { ApiError } = await import('../api/client');
    const { result } = renderHook(() => useVersionedCardAction({ refreshJob, reloadCard }));

    await act(async () => {
      await result.current.runCardAction(async () => {
        throw new ApiError(409, 'CLARIFICATION_STALE', 'Товары изменились. Обновите страницу.');
      });
    });

    expect(result.current.status).toMatch(/изменились/i);
    expect(result.current.statusTone).toBe('error');
    expect(refreshJob).toHaveBeenCalledOnce();
    expect(reloadCard).toHaveBeenCalledOnce();
  });

  it('показывает сообщение обычной ошибки', async () => {
    const { result } = renderHook(() => useVersionedCardAction({ refreshJob, reloadCard }));

    await act(async () => {
      await result.current.runCardAction(async () => {
        throw new Error('сеть недоступна');
      });
    });

    expect(result.current.status).toBe('сеть недоступна');
    expect(result.current.statusTone).toBe('error');
    expect(refreshJob).not.toHaveBeenCalled();
  });
});
