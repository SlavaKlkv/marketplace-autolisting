import { act, renderHook, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import '../i18n';
import { useCardDetail } from './useCardDetail';

const fetchCard = vi.fn();
const ensureCardLocale = vi.fn();

vi.mock('../api/client', () => ({
  fetchCard: (...args: unknown[]) => fetchCard(...args),
  ensureCardLocale: (...args: unknown[]) => ensureCardLocale(...args),
}));

const cardDetail = {
  card_id: 'card-1',
  version: 2,
  fingerprint: 'fp-2',
  approval_status: 'PENDING' as const,
  processing_job_id: 'job-1',
  category_code: null,
  category_path: null,
  title: 'Title',
  price: null,
  payload: {},
  field_origins: {},
  locales: [
    {
      locale: 'ru' as const,
      title: 'RU',
      description: 'd',
      original_title: 'orig',
      original_description: 'od',
      original_language: 'zh',
      is_original: false,
      origin_label: '',
      fields: {},
    },
    {
      locale: 'en' as const,
      title: 'EN',
      description: 'd',
      original_title: 'orig',
      original_description: 'od',
      original_language: 'zh',
      is_original: false,
      origin_label: '',
      fields: {},
    },
  ],
  review_items: [],
  media: [],
  clarifications: [],
  readiness: { ready: true, checks: [] },
  approval_current: true,
};

describe('useCardDetail', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('загружает карточку и выбирает локаль', async () => {
    fetchCard.mockResolvedValue(cardDetail);
    const { result } = renderHook(() => useCardDetail('card-1'));

    await waitFor(() => expect(result.current.cardDetail?.card_id).toBe('card-1'));
    expect(result.current.guard).toEqual({ version: 2, fingerprint: 'fp-2' });
    expect(result.current.activeLocale?.title).toBe('RU');

    act(() => {
      result.current.setLocale('en');
    });
    expect(result.current.activeLocale?.title).toBe('EN');
  });

  it('пишет loadError при ошибке загрузки', async () => {
    fetchCard.mockRejectedValue(new Error('boom'));
    const { result } = renderHook(() => useCardDetail('card-1'));

    await waitFor(() => expect(result.current.loadError).toBe('boom'));
  });

  it('сбрасывает состояние без activeCardId и управляет ответами clarification', async () => {
    fetchCard.mockResolvedValue(cardDetail);
    const { result, rerender } = renderHook(({ id }: { id: string | null }) => useCardDetail(id), {
      initialProps: { id: 'card-1' as string | null },
    });
    await waitFor(() => expect(result.current.cardDetail).not.toBeNull());

    act(() => {
      result.current.setClarificationAnswer('q1', 'да');
      result.current.clearClarificationAnswer('q1');
    });
    expect(result.current.clarificationAnswers).toEqual({});

    rerender({ id: null });
    await waitFor(() => expect(result.current.cardDetail).toBeNull());
  });

  it('отслеживает translatingLocales при первом переводе на отсутствующую локаль', async () => {
    fetchCard.mockResolvedValue(cardDetail);
    let resolveEnsure: ((value: unknown) => void) | null = null;
    ensureCardLocale.mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveEnsure = resolve;
        }),
    );

    const { result } = renderHook(() => useCardDetail('card-1'));
    await waitFor(() => expect(result.current.cardDetail?.card_id).toBe('card-1'));
    expect(result.current.translatingLocales).toEqual([]);

    act(() => {
      result.current.setLocale('zh-CN');
    });

    await waitFor(() => expect(ensureCardLocale).toHaveBeenCalledWith('card-1', 'zh-CN'));
    expect(result.current.translatingLocales).toEqual(['zh-CN']);

    await act(async () => {
      resolveEnsure?.({
        ...cardDetail,
        locales: [
          ...cardDetail.locales,
          {
            locale: 'zh-CN',
            title: '中文标题',
            description: 'd',
            original_title: 'orig',
            original_description: 'od',
            original_language: 'zh',
            is_original: false,
            origin_label: '',
            fields: {},
          },
        ],
      });
    });

    await waitFor(() => expect(result.current.translatingLocales).toEqual([]));
    expect(result.current.activeLocale?.title).toBe('中文标题');
  });

  it('вызывает ensureCardLocale для существующей локали, если есть pending_translations', async () => {
    const detailWithPending = {
      ...cardDetail,
      version: 2,
      locales: [
        cardDetail.locales[0],
        {
          ...cardDetail.locales[1],
          fields: {
            pending_translations: {
              title: { text: 'Новое название', source_locale: 'ru' },
            },
          },
        },
      ],
    };
    fetchCard.mockResolvedValue(detailWithPending);
    ensureCardLocale.mockResolvedValue({
      ...detailWithPending,
      locales: [
        detailWithPending.locales[0],
        {
          ...cardDetail.locales[1],
          title: 'New Title',
          fields: {},
        },
      ],
    });

    const { result } = renderHook(() => useCardDetail('card-1'));
    await waitFor(() => expect(result.current.cardDetail?.version).toBe(2));

    act(() => {
      result.current.setLocale('en');
    });

    await waitFor(() => expect(ensureCardLocale).toHaveBeenCalledWith('card-1', 'en'));
    await waitFor(() => expect(result.current.activeLocale?.title).toBe('New Title'));
  });
});
