import { describe, expect, it } from 'vitest';

import type { JobProgress } from '../api/client';
import { resolveMiniAppStep } from './miniAppStep';

function progress(overrides: Partial<JobProgress> = {}): JobProgress {
  return {
    job_id: 'job-1',
    workflow_status: 'PROCESSING',
    is_terminal: false,
    ...overrides,
  } as JobProgress;
}

describe('resolveMiniAppStep', () => {
  it('возвращает 1 без активной задачи', () => {
    expect(resolveMiniAppStep({ progress: null, cardsCount: 0, forceUploadView: false })).toBe(1);
  });

  it('возвращает 1 при принудительной форме загрузки даже с задачей', () => {
    expect(resolveMiniAppStep({ progress: progress(), cardsCount: 2, forceUploadView: true })).toBe(
      1,
    );
  });

  it('возвращает 1 при статусе AWAITING_UPLOAD', () => {
    expect(
      resolveMiniAppStep({
        progress: progress({ workflow_status: 'AWAITING_UPLOAD' }),
        cardsCount: 0,
        forceUploadView: false,
      }),
    ).toBe(1);
  });

  it('возвращает 2 при CANCELLED', () => {
    expect(
      resolveMiniAppStep({
        progress: progress({ workflow_status: 'CANCELLED', is_terminal: true }),
        cardsCount: 3,
        forceUploadView: false,
      }),
    ).toBe(2);
  });

  it('возвращает 3, когда есть карточки', () => {
    expect(
      resolveMiniAppStep({ progress: progress(), cardsCount: 2, forceUploadView: false }),
    ).toBe(3);
  });

  it('возвращает 3 при терминальном статусе без карточек', () => {
    expect(
      resolveMiniAppStep({
        progress: progress({ is_terminal: true }),
        cardsCount: 0,
        forceUploadView: false,
      }),
    ).toBe(3);
  });

  it('возвращает 2, пока идёт обработка и карточек ещё нет', () => {
    expect(
      resolveMiniAppStep({ progress: progress(), cardsCount: 0, forceUploadView: false }),
    ).toBe(2);
  });
});
