import { describe, expect, it, vi } from 'vitest';

import {
  clearMiniAppDeepLinkCard,
  readMiniAppDeepLink,
  writeMiniAppDeepLinkJob,
} from './useJobWorkspace';

describe('readMiniAppDeepLink', () => {
  it('читает job_id, view и card_id', () => {
    const result = readMiniAppDeepLink(
      '?job_id=00000000-0000-0000-0000-000000000001&view=upload&card_id=aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee',
    );
    expect(result.jobId).toBe('00000000-0000-0000-0000-000000000001');
    expect(result.view).toBe('upload');
    expect(result.cardId).toBe('aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee');
  });

  it('возвращает null без параметров', () => {
    expect(readMiniAppDeepLink('')).toEqual({ jobId: null, view: null, cardId: null });
  });

  it('очищает card_id и view, сохраняя job_id и другие параметры', () => {
    window.history.replaceState({}, '', '/?job_id=job-1&card_id=card-1&view=upload&utm=keep');
    clearMiniAppDeepLinkCard();
    const params = new URLSearchParams(window.location.search);
    expect(params.get('card_id')).toBeNull();
    expect(params.get('view')).toBeNull();
    expect(params.get('job_id')).toBe('job-1');
    expect(params.get('utm')).toBe('keep');
  });

  it('не трогает URL, когда deep-link параметров карточки нет', () => {
    window.history.replaceState({}, '', '/?job_id=job-1');
    const replaceState = vi.spyOn(window.history, 'replaceState');
    try {
      clearMiniAppDeepLinkCard();
      expect(replaceState).not.toHaveBeenCalled();
    } finally {
      replaceState.mockRestore();
    }
  });

  it('writeMiniAppDeepLinkJob оставляет card_id как есть (его чистит уход с карточки)', () => {
    window.history.replaceState({}, '', '/?job_id=job-old&card_id=card-1');
    writeMiniAppDeepLinkJob('job-new');
    const params = new URLSearchParams(window.location.search);
    expect(params.get('job_id')).toBe('job-new');
    expect(params.get('card_id')).toBe('card-1');
  });
});
