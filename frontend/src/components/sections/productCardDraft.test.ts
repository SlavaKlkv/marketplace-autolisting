import { describe, expect, it } from 'vitest';

import type { CardDetail } from '../../api/client';

import { buildInitialDraft } from './productCardDraft';

function baseDetail(attributes: Record<string, string>): CardDetail {
  return {
    card_id: 'card-1',
    version: 1,
    fingerprint: 'fp-1',
    approval_status: 'PENDING',
    processing_job_id: 'job-1',
    category_code: 'CAT',
    category_path: 'Category',
    title: 'Title',
    price: null,
    payload: {
      fields: { attributes },
      facts: {},
    },
    field_origins: {},
    locales: [],
    review_items: [],
    media: [],
    clarifications: [],
    readiness: {
      ready: false,
      checks: [],
    },
    approval_current: false,
  };
}

describe('buildInitialDraft', () => {
  it('hides internal pipeline attribute keys from editable specs', () => {
    const draft = buildInitialDraft(
      baseDetail({
        color: 'red',
        _sheet_role: 'неизвестно',
        sheet_role_hint: 'catalog',
      }),
      'ru',
      undefined,
    );

    expect(draft.extraAttributes).toEqual({ color: 'red' });
    expect(draft.extraAttributes).not.toHaveProperty('_sheet_role');
    expect(draft.extraAttributes).not.toHaveProperty('sheet_role_hint');
  });
});
