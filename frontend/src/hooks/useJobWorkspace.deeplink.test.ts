import { describe, expect, it } from 'vitest';

import { readMiniAppDeepLink } from './useJobWorkspace';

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
});
