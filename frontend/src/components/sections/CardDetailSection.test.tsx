import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import type { CardDetail } from '../../api/client';
import { renderWithProviders } from '../../test-utils';
import { CardDetailSection } from './CardDetailSection';

vi.mock('../../api/client', async () => {
  const actual = await vi.importActual<typeof import('../../api/client')>('../../api/client');
  return {
    ...actual,
    reviewCard: vi.fn().mockResolvedValue({}),
    acceptSuitableCandidates: vi.fn().mockResolvedValue({}),
    answerClarification: vi.fn().mockResolvedValue({}),
    sendUserRequest: vi.fn().mockResolvedValue({}),
  };
});

import {
  acceptSuitableCandidates,
  answerClarification,
  reviewCard,
  sendUserRequest,
} from '../../api/client';

const cardDetail: CardDetail = {
  card_id: 'card-1',
  version: 3,
  fingerprint: 'fp-3',
  approval_status: 'PENDING',
  processing_job_id: 'job-1',
  category_code: null,
  category_path: null,
  title: 'Localized',
  price: null,
  payload: {},
  field_origins: { brand: 'catalog' },
  locales: [
    {
      locale: 'ru',
      title: 'Локаль',
      description: 'Описание',
      original_title: '原文',
      original_description: '描述',
      original_language: 'zh',
      is_original: false,
      origin_label: '',
      fields: {},
    },
  ],
  review_items: [
    {
      id: 'ri-1',
      target_field: 'brand',
      status: 'PENDING',
      reason: null,
      candidate_value: 'Acme',
      evidence_id: null,
      source_type: 'web',
      publisher_domain: null,
      canonical_url: null,
    },
  ],
  media: [
    {
      id: 'm1',
      storage_key: 'media/1.jpg',
      mime_type: 'image/jpeg',
      width: 100,
      height: 100,
      is_exact_duplicate: false,
      is_primary: true,
      is_excluded: false,
    },
  ],
  clarifications: [
    {
      id: 'cl-1',
      question_id: 'q-1',
      question_version: 1,
      scope_type: 'CARD',
      target_field: 'brand',
      reason: null,
      question_text: 'Какой бренд?',
      is_blocking: true,
      answer_options: [],
      answer_text: null,
      status: 'OPEN',
    },
  ],
  readiness: {
    ready: false,
    checks: [{ code: 'PRICE', ok: false, message: 'нет цены' }],
  },
  approval_current: true,
};

describe('CardDetailSection', () => {
  it('показывает сравнение без тех-идентификаторов и запускает card actions', async () => {
    const onCardAction = vi.fn(async (action: () => Promise<unknown>) => {
      await action();
      return true;
    });
    const onAfterReview = vi.fn();
    const onClarificationAnswerChange = vi.fn();
    const onClarificationAnswerClear = vi.fn();
    const onRequestTextChange = vi.fn();

    renderWithProviders(
      <CardDetailSection
        cardDetail={cardDetail}
        guard={{ version: 3, fingerprint: 'fp-3' }}
        locale="ru"
        onLocaleChange={vi.fn()}
        activeLocale={cardDetail.locales[0]}
        busy={false}
        clarificationAnswers={{ 'q-1': 'Acme' }}
        onClarificationAnswerChange={onClarificationAnswerChange}
        onClarificationAnswerClear={onClarificationAnswerClear}
        requestText="проверь цену"
        onRequestTextChange={onRequestTextChange}
        onCardAction={onCardAction}
        onAfterReview={onAfterReview}
      />,
    );

    expect(screen.getByText('原文')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Локаль' })).toBeInTheDocument();
    expect(screen.getByText('На проверке')).toBeInTheDocument();
    expect(screen.queryByText('eBay')).not.toBeInTheDocument();
    expect(screen.getByText(/media\/1\.jpg/)).toBeInTheDocument();
    expect(screen.getByText('нет цены')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Одобрить карточку' }));
    await waitFor(() =>
      expect(reviewCard).toHaveBeenCalledWith('card-1', {
        version: 3,
        fingerprint: 'fp-3',
        decision: 'APPROVED',
      }),
    );
    await waitFor(() => expect(onAfterReview).toHaveBeenCalledWith('APPROVED'));

    fireEvent.click(screen.getByRole('button', { name: 'Отклонить' }));
    await waitFor(() =>
      expect(reviewCard).toHaveBeenCalledWith('card-1', {
        version: 3,
        fingerprint: 'fp-3',
        decision: 'REJECTED',
      }),
    );

    fireEvent.click(screen.getByRole('button', { name: 'Применить подходящие' }));
    await waitFor(() =>
      expect(acceptSuitableCandidates).toHaveBeenCalledWith('card-1', {
        version: 3,
        fingerprint: 'fp-3',
      }),
    );

    fireEvent.click(screen.getByRole('button', { name: 'Отправить' }));
    await waitFor(() => {
      expect(answerClarification).toHaveBeenCalledWith('q-1', {
        answer_text: 'Acme',
        question_version: 1,
      });
      expect(onClarificationAnswerClear).toHaveBeenCalledWith('q-1');
    });

    fireEvent.click(screen.getByRole('button', { name: 'Отправить правку' }));
    await waitFor(() => {
      expect(sendUserRequest).toHaveBeenCalledWith('card-1', { text: 'проверь цену' });
      expect(onRequestTextChange).toHaveBeenCalledWith('');
      expect(onCardAction).toHaveBeenCalledWith(
        expect.any(Function),
        'Правка применена — карточка обновлена',
      );
    });
  });

  it('пагинирует review_items и clarifications по 5 элементов', () => {
    const richCard: CardDetail = {
      ...cardDetail,
      review_items: Array.from({ length: 7 }, (_, idx) => ({
        id: `ri-${idx + 1}`,
        target_field: `attr_${idx + 1}`,
        status: 'PENDING',
        reason: null,
        candidate_value: `cand_${idx + 1}`,
        evidence_id: null,
        source_type: 'web',
        publisher_domain: null,
        canonical_url: null,
      })),
      clarifications: Array.from({ length: 6 }, (_, idx) => ({
        id: `cl-${idx + 1}`,
        question_id: `q-${idx + 1}`,
        question_version: 1,
        scope_type: 'CARD',
        target_field: 'brand',
        reason: null,
        question_text: `Вопрос ${idx + 1}?`,
        is_blocking: true,
        answer_options: [],
        answer_text: null,
        status: 'OPEN',
      })),
    };

    renderWithProviders(
      <CardDetailSection
        cardDetail={richCard}
        guard={{ version: 3, fingerprint: 'fp-3' }}
        locale="ru"
        onLocaleChange={vi.fn()}
        activeLocale={richCard.locales[0]}
        busy={false}
        clarificationAnswers={{}}
        onClarificationAnswerChange={vi.fn()}
        onClarificationAnswerClear={vi.fn()}
        requestText=""
        onRequestTextChange={vi.fn()}
        onCardAction={vi.fn()}
      />,
    );

    expect(screen.getAllByText('Страница 1 из 2 · по 5 на странице')).toHaveLength(2);
    expect(screen.getByText('attr_1: cand_1')).toBeInTheDocument();
    expect(screen.queryByText('attr_6: cand_6')).not.toBeInTheDocument();
    fireEvent.click(
      within(screen.getByLabelText('Предложения по улучшению')).getByRole('button', { name: '2' }),
    );
    expect(screen.getByText('attr_6: cand_6')).toBeInTheDocument();
    expect(screen.queryByText('attr_1: cand_1')).not.toBeInTheDocument();

    expect(screen.getByText('Вопрос 1?')).toBeInTheDocument();
    expect(screen.queryByText('Вопрос 6?')).not.toBeInTheDocument();
    fireEvent.click(
      within(screen.getByLabelText('Вопросы и правки')).getByRole('button', { name: '2' }),
    );
    expect(screen.getByText('Вопрос 6?')).toBeInTheDocument();
    expect(screen.queryByText('Вопрос 1?')).not.toBeInTheDocument();
  });
});
