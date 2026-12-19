import { useState } from 'react';
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import type { CardDetail } from '../../api/client';
import { useEscapeBlur } from '../../hooks/useEscapeBlur';
import { renderWithProviders } from '../../test-utils';
import { CardDetailSection } from './CardDetailSection';

vi.mock('../../api/client', async () => {
  const actual = await vi.importActual<typeof import('../../api/client')>('../../api/client');
  return {
    ...actual,
    reviewCard: vi.fn().mockResolvedValue({}),
    editCard: vi.fn().mockResolvedValue({}),
    uploadCardMedia: vi.fn().mockResolvedValue({}),
    deleteCardMedia: vi.fn().mockResolvedValue({}),
    acceptSuitableCandidates: vi.fn().mockResolvedValue({}),
    answerClarification: vi.fn().mockResolvedValue({}),
    moveCardMedia: vi.fn().mockResolvedValue({}),
    regenerateCard: vi.fn().mockResolvedValue({}),
    sendUserRequest: vi.fn().mockResolvedValue({}),
    fetchFxRates: vi.fn().mockRejectedValue(new Error('offline')),
    refreshJobFxSnapshot: vi.fn().mockResolvedValue({
      snapshot_fingerprint: 'fp-fx-0',
      rates: { USD: '0.01' },
      new_versions: 1,
      unchanged: 0,
    }),
  };
});

vi.mock('../../api/meta', () => ({
  fetchMeta: vi.fn().mockResolvedValue({
    app_name: 'MP AutoListing',
    environment: 'test',
    api_version: 'v1',
    default_ui_locale: 'ru',
    supported_locales: ['ru', 'en', 'zh-CN'],
    supported_formats: ['PDF'],
    limits: {
      max_file_size_mib: 256,
      max_task_size_gib: 1,
      max_files_per_task: 20,
      max_pdf_pages: 500,
      multipart_threshold_mib: 20,
    },
    currencies: [
      { code: 'RUB', minor_units: 2 },
      { code: 'USD', minor_units: 2 },
      { code: 'CNY', minor_units: 2 },
      { code: 'EUR', minor_units: 2 },
      { code: 'JPY', minor_units: 0 },
    ],
    locale_currencies: { ru: 'RUB', en: 'USD', 'zh-CN': 'CNY' },
    external_search_enabled: false,
    ai_attribute_generation_enabled: false,
  }),
}));

import {
  acceptSuitableCandidates,
  answerClarification,
  deleteCardMedia,
  editCard,
  fetchFxRates,
  refreshJobFxSnapshot,
  regenerateCard,
  reviewCard,
  sendUserRequest,
  uploadCardMedia,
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
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('перелистывает карточки стрелками и горизонтальным свайпом', () => {
    const onPreviousCard = vi.fn();
    const onNextCard = vi.fn();
    renderWithProviders(
      <CardDetailSection
        cardDetail={cardDetail}
        guard={{ version: 3, fingerprint: 'fp-3' }}
        locale="ru"
        onLocaleChange={vi.fn()}
        activeLocale={cardDetail.locales[0]}
        busy={false}
        clarificationAnswers={{}}
        onClarificationAnswerChange={vi.fn()}
        onClarificationAnswerClear={vi.fn()}
        requestText=""
        onRequestTextChange={vi.fn()}
        onCardAction={vi.fn()}
        onPreviousCard={onPreviousCard}
        onNextCard={onNextCard}
        cardPosition={2}
        cardsTotal={6}
      />,
    );

    expect(screen.getByText('2/6')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Предыдущая карточка' }));
    fireEvent.click(screen.getByRole('button', { name: 'Следующая карточка' }));
    expect(onPreviousCard).toHaveBeenCalledTimes(1);
    expect(onNextCard).toHaveBeenCalledTimes(1);

    const preview = screen.getByLabelText('Название');
    fireEvent.touchStart(preview, { touches: [{ clientX: 220, clientY: 100 }] });
    fireEvent.touchEnd(preview, { changedTouches: [{ clientX: 110, clientY: 105 }] });
    expect(onNextCard).toHaveBeenCalledTimes(2);
    fireEvent.touchStart(preview, { touches: [{ clientX: 110, clientY: 100 }] });
    fireEvent.touchEnd(preview, { changedTouches: [{ clientX: 220, clientY: 105 }] });
    expect(onPreviousCard).toHaveBeenCalledTimes(2);

    fireEvent.change(screen.getByLabelText('Название'), { target: { value: 'Правка' } });
    expect(screen.getByRole('button', { name: 'Следующая карточка' })).toBeDisabled();
    fireEvent.touchStart(preview, { touches: [{ clientX: 220, clientY: 100 }] });
    fireEvent.touchEnd(preview, { changedTouches: [{ clientX: 110, clientY: 105 }] });
    expect(onNextCard).toHaveBeenCalledTimes(2);
  });

  it('показывает редактируемые поля, сравнение и запускает card actions', async () => {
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

    expect(screen.getByLabelText('Название')).toHaveValue('Локаль');
    expect(screen.getByLabelText('Описание')).toHaveValue('Описание');
    expect(screen.getByText('На проверке')).toBeInTheDocument();
    expect(screen.queryByText('WooCommerce')).not.toBeInTheDocument();
    expect(screen.getByText(/media\/1\.jpg/)).toBeInTheDocument();
    expect(screen.getByText('нет цены')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Одобрить карточку' }));
    await waitFor(() =>
      expect(reviewCard).toHaveBeenCalledWith('card-1', {
        version: 3,
        fingerprint: 'fp-3',
        decision: 'APPROVED',
        locale: 'ru',
      }),
    );
    await waitFor(() => expect(onAfterReview).toHaveBeenCalledWith('APPROVED'));

    const rejectButtons = screen.getAllByRole('button', { name: 'Отклонить' });
    fireEvent.click(rejectButtons[rejectButtons.length - 1]);
    await waitFor(() =>
      expect(reviewCard).toHaveBeenCalledWith('card-1', {
        version: 3,
        fingerprint: 'fp-3',
        decision: 'REJECTED',
        locale: 'ru',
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
    await waitFor(() => {
      expect(screen.queryByText('Какой бренд?')).not.toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: 'Отправить правку' }));
    await waitFor(() => {
      expect(sendUserRequest).toHaveBeenCalledWith('card-1', { text: 'проверь цену' });
      expect(onRequestTextChange).toHaveBeenCalledWith('');
      expect(onCardAction).toHaveBeenCalledWith(expect.any(Function), 'requestSent');
    });
  });

  it('снимает фокус по Escape с полей уточнений и свободного запроса, но оставляет выбор', () => {
    function WithEscapeBlur() {
      useEscapeBlur();
      return (
        <CardDetailSection
          cardDetail={cardDetail}
          guard={{ version: 3, fingerprint: 'fp-3' }}
          locale="ru"
          onLocaleChange={vi.fn()}
          activeLocale={cardDetail.locales[0]}
          busy={false}
          clarificationAnswers={{}}
          onClarificationAnswerChange={vi.fn()}
          onClarificationAnswerClear={vi.fn()}
          requestText=""
          onRequestTextChange={vi.fn()}
          onCardAction={vi.fn()}
        />
      );
    }

    renderWithProviders(<WithEscapeBlur />);

    const answerInput = screen.getByPlaceholderText('Напишите ответ');
    answerInput.focus();
    expect(document.activeElement).toBe(answerInput);
    fireEvent.keyDown(answerInput, { key: 'Escape' });
    expect(document.activeElement).not.toBe(answerInput);

    const requestInput = screen.getByLabelText('Что поправить в карточке');
    requestInput.focus();
    expect(document.activeElement).toBe(requestInput);
    fireEvent.keyDown(requestInput, { key: 'Escape' });
    expect(document.activeElement).not.toBe(requestInput);
  });

  it('сохраняет редактируемые поля, валидирует цену и сбрасывает черновик', async () => {
    const onCardAction = vi.fn(async (action: () => Promise<unknown>) => {
      await action();
      return true;
    });

    renderWithProviders(
      <CardDetailSection
        cardDetail={cardDetail}
        guard={{ version: 3, fingerprint: 'fp-3' }}
        locale="ru"
        onLocaleChange={vi.fn()}
        activeLocale={cardDetail.locales[0]}
        busy={false}
        clarificationAnswers={{}}
        onClarificationAnswerChange={vi.fn()}
        onClarificationAnswerClear={vi.fn()}
        requestText=""
        onRequestTextChange={vi.fn()}
        onCardAction={onCardAction}
      />,
    );

    const titleInput = screen.getByLabelText('Название');
    fireEvent.change(titleInput, { target: { value: 'Автомат 16А' } });
    expect(screen.getByRole('button', { name: 'Одобрить карточку' })).toBeDisabled();
    expect(screen.getByText('Сохраните правки перед одобрением карточки')).toBeInTheDocument();

    // Блок сохранения располагается после всех редактируемых полей (включая характеристики)
    const skuInput = screen.getByLabelText('Артикул');
    const saveButton = screen.getByRole('button', { name: 'Сохранить изменения' });
    expect(
      skuInput.compareDocumentPosition(saveButton) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();

    // Сброс возвращает исходное значение и разблокирует одобрение
    fireEvent.click(screen.getByRole('button', { name: 'Сбросить' }));
    expect(titleInput).toHaveValue('Локаль');
    expect(screen.getByRole('button', { name: 'Одобрить карточку' })).toBeEnabled();

    // Невалидная цена показывает ошибку и не отправляет PATCH
    fireEvent.change(screen.getByLabelText('Цена'), { target: { value: '-10' } });
    fireEvent.click(screen.getByRole('button', { name: 'Сохранить изменения' }));
    expect(screen.getByText('Введите корректную неотрицательную сумму')).toBeInTheDocument();
    expect(editCard).not.toHaveBeenCalled();

    // Валидное редактирование всех основных полей
    fireEvent.change(titleInput, { target: { value: 'Автомат дифференциальный' } });
    fireEvent.change(screen.getByLabelText(/^Цена/), { target: { value: '1490.50' } });
    await waitFor(() => {
      expect(screen.getByRole('option', { name: 'USD' })).toBeInTheDocument();
    });
    fireEvent.change(screen.getByLabelText('Валюта'), { target: { value: 'USD' } });
    fireEvent.change(screen.getByLabelText('Описание'), { target: { value: 'Белый корпус 16А' } });
    fireEvent.change(screen.getByLabelText('Категория'), {
      target: { value: 'Электрика / Автоматы' },
    });
    fireEvent.change(screen.getByLabelText('Бренд'), { target: { value: 'Chint' } });
    fireEvent.change(screen.getByLabelText('Артикул'), { target: { value: 'DZ47-16' } });

    fireEvent.click(screen.getByRole('button', { name: 'Сохранить изменения' }));
    await waitFor(() =>
      expect(editCard).toHaveBeenCalledWith('card-1', {
        expected_version: 3,
        expected_fingerprint: 'fp-3',
        fields: {
          title: 'Автомат дифференциальный',
          description: 'Белый корпус 16А',
          attributes: { brand: 'Chint', sku: 'DZ47-16' },
        },
        locale_edits: {
          ru: {
            title: 'Автомат дифференциальный',
            description: 'Белый корпус 16А',
          },
        },
        price: { amount: '1490.50', currency: 'USD' },
        category: { code: 'MANUAL', path: 'Электрика / Автоматы' },
      }),
    );
  });

  it('позволяет выбрать одно или несколько фото по тапу и управлять галереей', async () => {
    const onCardAction = vi.fn(async (action: () => Promise<unknown>) => {
      await action();
      return true;
    });

    const multiMediaCard: CardDetail = {
      ...cardDetail,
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
          content_url: '/api/v1/cards/card-1/media/m1/content',
        },
        {
          id: 'm2',
          storage_key: 'media/2.png',
          mime_type: 'image/png',
          width: 200,
          height: 200,
          is_exact_duplicate: false,
          is_primary: false,
          is_excluded: false,
          content_url: '/api/v1/cards/card-1/media/m2/content',
        },
      ],
    };

    const { rerender } = renderWithProviders(
      <CardDetailSection
        cardDetail={{ ...cardDetail, media: [] }}
        guard={{ version: 3, fingerprint: 'fp-3' }}
        locale="ru"
        onLocaleChange={vi.fn()}
        activeLocale={cardDetail.locales[0]}
        busy={false}
        clarificationAnswers={{}}
        onClarificationAnswerChange={vi.fn()}
        onClarificationAnswerClear={vi.fn()}
        requestText=""
        onRequestTextChange={vi.fn()}
        onCardAction={onCardAction}
      />,
    );

    expect(screen.getByText('Нажмите, чтобы выбрать фото')).toBeInTheDocument();
    expect(
      screen.getByText(
        'Можно выбрать одно или несколько фото (JPEG, PNG, WEBP, TIFF). Карточка — 3:4',
      ),
    ).toBeInTheDocument();

    const fileInput = screen.getByLabelText('Выбрать фотографии товара', {
      selector: 'input',
    }) as HTMLInputElement;
    expect(fileInput).toHaveAttribute('multiple');
    const clickSpy = vi.spyOn(fileInput, 'click');
    fireEvent.click(screen.getByRole('button', { name: 'Выбрать фотографии товара' }));
    expect(clickSpy).toHaveBeenCalledTimes(1);

    const fileA = new File(['a'], 'a.png', { type: 'image/png' });
    const fileB = new File(['b'], 'b.jpg', { type: 'image/jpeg' });
    fireEvent.change(fileInput, { target: { files: [fileA, fileB] } });

    await waitFor(() => {
      expect(uploadCardMedia).toHaveBeenCalledTimes(2);
      expect(uploadCardMedia).toHaveBeenNthCalledWith(1, 'card-1', fileA);
      expect(uploadCardMedia).toHaveBeenNthCalledWith(2, 'card-1', fileB);
    });

    // После загрузки переключаемся на второе фото и назначаем его главным / удаляем
    rerender(
      <CardDetailSection
        cardDetail={multiMediaCard}
        guard={{ version: 3, fingerprint: 'fp-3' }}
        locale="ru"
        onLocaleChange={vi.fn()}
        activeLocale={cardDetail.locales[0]}
        busy={false}
        clarificationAnswers={{}}
        onClarificationAnswerChange={vi.fn()}
        onClarificationAnswerClear={vi.fn()}
        requestText=""
        onRequestTextChange={vi.fn()}
        onCardAction={onCardAction}
      />,
    );

    expect(screen.queryByText('+ Добавить фото')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Добавить фото' })).toBeInTheDocument();
    // После загрузки выбирается последнее добавленное фото; метка главного остаётся на #1.
    expect(screen.getByRole('button', { name: 'Фотографии товара #2' })).toHaveAttribute(
      'data-active',
      'true',
    );
    expect(
      screen.getByRole('button', { name: 'Фотографии товара #1, главное фото' }),
    ).toHaveAttribute('data-primary', 'true');

    fireEvent.click(screen.getByRole('button', { name: 'Фотографии товара #2' }));
    expect(screen.getByRole('button', { name: 'Фотографии товара #2' })).toHaveAttribute(
      'data-active',
      'true',
    );

    fireEvent.click(screen.getByRole('button', { name: 'Сделать главным' }));
    await waitFor(() =>
      expect(editCard).toHaveBeenCalledWith('card-1', {
        expected_version: 3,
        expected_fingerprint: 'fp-3',
        media: { primary: 'm2', excluded: [] },
      }),
    );

    fireEvent.click(screen.getByRole('button', { name: 'Удалить' }));
    await waitFor(() => expect(deleteCardMedia).toHaveBeenCalledWith('card-1', 'm2'));
  });

  it('открывает lightbox, листает фото и сохраняет выбор после закрытия', () => {
    const onCardAction = vi.fn(async (action: () => Promise<unknown>) => {
      await action();
      return true;
    });

    const unorderedMediaCard: CardDetail = {
      ...cardDetail,
      media: [
        {
          id: 'm2',
          storage_key: 'media/2.png',
          mime_type: 'image/png',
          width: 200,
          height: 200,
          is_exact_duplicate: false,
          is_primary: false,
          is_excluded: false,
          content_url: '/api/v1/cards/card-1/media/m2/content',
        },
        {
          id: 'm1',
          storage_key: 'media/1.jpg',
          mime_type: 'image/jpeg',
          width: 100,
          height: 100,
          is_exact_duplicate: false,
          is_primary: true,
          is_excluded: false,
          content_url: '/api/v1/cards/card-1/media/m1/content',
        },
      ],
    };

    renderWithProviders(
      <CardDetailSection
        cardDetail={unorderedMediaCard}
        guard={{ version: 3, fingerprint: 'fp-3' }}
        locale="ru"
        onLocaleChange={vi.fn()}
        activeLocale={cardDetail.locales[0]}
        busy={false}
        clarificationAnswers={{}}
        onClarificationAnswerChange={vi.fn()}
        onClarificationAnswerClear={vi.fn()}
        requestText=""
        onRequestTextChange={vi.fn()}
        onCardAction={onCardAction}
      />,
    );

    // Главное фото всегда первым в галерее, даже если API отдал его вторым.
    const thumbs = screen.getAllByRole('button', { name: /Фотографии товара #/ });
    expect(thumbs[0]).toHaveAccessibleName('Фотографии товара #1, главное фото');
    expect(thumbs[0]).toHaveAttribute('data-active', 'true');

    fireEvent.click(screen.getByRole('button', { name: 'Открыть увеличенный просмотр' }));
    const dialog = screen.getByRole('dialog', { name: 'Увеличенный просмотр фотографий' });
    expect(dialog).toBeInTheDocument();

    fireEvent.keyDown(window, { key: 'ArrowRight' });
    expect(within(dialog).getByRole('button', { name: 'Фотографии товара #2' })).toHaveAttribute(
      'data-active',
      'true',
    );

    fireEvent.click(within(dialog).getByRole('button', { name: 'Закрыть просмотр' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Фотографии товара #2' })).toHaveAttribute(
      'data-active',
      'true',
    );
    // Выбор миниатюры сохраняется, но фокус с большой превью снимается.
    expect(screen.getByRole('button', { name: 'Открыть увеличенный просмотр' })).not.toHaveFocus();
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

    expect(screen.getAllByText(/^Показаны 1–5 из /)).toHaveLength(2);
    expect(screen.getByText('attr_1: cand_1')).toBeInTheDocument();
    expect(screen.queryByText('attr_6: cand_6')).not.toBeInTheDocument();
    fireEvent.click(
      within(screen.getByLabelText('Предложения по улучшению')).getByRole('button', {
        name: 'Страница 2',
      }),
    );
    expect(screen.getByText('attr_6: cand_6')).toBeInTheDocument();
    expect(screen.queryByText('attr_1: cand_1')).not.toBeInTheDocument();

    expect(screen.getByText('Вопрос 1?')).toBeInTheDocument();
    expect(screen.queryByText('Вопрос 6?')).not.toBeInTheDocument();
    fireEvent.click(
      within(screen.getByLabelText('Вопросы и правки')).getByRole('button', { name: 'Страница 2' }),
    );
    expect(screen.getByText('Вопрос 6?')).toBeInTheDocument();
    expect(screen.queryByText('Вопрос 1?')).not.toBeInTheDocument();

    // Список «Вопросы и правки» сворачивается заголовком-кнопкой со счётчиком.
    const listToggle = screen.getByRole('button', { name: /Вопросы и правки/ });
    expect(listToggle).toHaveAttribute('aria-expanded', 'true');
    fireEvent.click(listToggle);
    expect(listToggle).toHaveAttribute('aria-expanded', 'false');
    // Collapse держит элементы в DOM, но помечает скрытыми.
    expect(screen.getByText('Вопрос 6?').closest('[aria-hidden="true"]')).not.toBeNull();
    fireEvent.click(listToggle);
    expect(screen.getByText('Вопрос 6?').closest('[aria-hidden="true"]')).toBeNull();
  });

  it('ограничивает длинный список вариантов уточнения и разворачивает его по кнопке', () => {
    const manyOptions = Array.from({ length: 12 }, (_, idx) => ({
      label: `Catalog thumbnail of a spiral CFL bulb variant ${idx + 1}.`,
      product_id: `prod-${idx + 1}`,
    }));
    renderWithProviders(
      <CardDetailSection
        cardDetail={{
          ...cardDetail,
          clarifications: [
            {
              ...cardDetail.clarifications[0],
              question_id: 'media-many',
              scope_type: 'media',
              target_field: 'media',
              question_text: 'К какому товару относится это изображение?',
              answer_options: manyOptions,
            },
          ],
        }}
        guard={{ version: 3, fingerprint: 'fp-3' }}
        locale="ru"
        onLocaleChange={vi.fn()}
        activeLocale={cardDetail.locales[0]}
        busy={false}
        clarificationAnswers={{}}
        onClarificationAnswerChange={vi.fn()}
        onClarificationAnswerClear={vi.fn()}
        requestText=""
        onRequestTextChange={vi.fn()}
        onCardAction={vi.fn()}
      />,
    );

    expect(
      screen.getByRole('button', { name: 'Catalog thumbnail of a spiral CFL bulb variant 1.' }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole('button', { name: 'Catalog thumbnail of a spiral CFL bulb variant 6.' }),
    ).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Показать ещё/ }));
    expect(
      screen.getByRole('button', { name: 'Catalog thumbnail of a spiral CFL bulb variant 12.' }),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Свернуть' }));
    expect(
      screen.queryByRole('button', { name: 'Catalog thumbnail of a spiral CFL bulb variant 6.' }),
    ).not.toBeInTheDocument();
  });

  it('показывает секцию публикации в WooCommerce и итоговый результат со ссылкой', () => {
    const onCheckMarketplaceReadiness = vi.fn();
    const onPublishToMarketplace = vi.fn();
    const onRefreshMarketplacePublication = vi.fn();

    renderWithProviders(
      <CardDetailSection
        cardDetail={{ ...cardDetail, approval_status: 'APPROVED' }}
        guard={{ version: 3, fingerprint: 'fp-3' }}
        locale="ru"
        onLocaleChange={vi.fn()}
        activeLocale={cardDetail.locales[0]}
        busy={false}
        clarificationAnswers={{}}
        onClarificationAnswerChange={vi.fn()}
        onClarificationAnswerClear={vi.fn()}
        requestText=""
        onRequestTextChange={vi.fn()}
        onCardAction={vi.fn()}
        marketplaceStatus={{
          provider: 'woocommerce',
          store_url: 'http://localhost:8081',
          admin_url: 'http://localhost:8081/wp-admin/',
          currency: 'RUB',
          credentials: true,
          connected: true,
        }}
        marketplaceReadiness={{
          ready: true,
          issues: [],
          computed_fingerprint: 'fp',
          checked_remote: false,
        }}
        marketplacePublication={{
          card_id: 'card-1',
          title: 'Локаль',
          status: 'PUBLISHED',
          confirmed_via_readback: true,
          listing_id: '42',
          listing_url: 'http://localhost:8081/product/lokal/',
          admin_url: 'http://localhost:8081/wp-admin/post.php?post=42&action=edit',
          sku: 'SKU-1',
          marketplace_id: 'WOOCOMMERCE',
          error_code: null,
          error_message: null,
          issues: [],
          warnings: [],
          updated_at: null,
        }}
        onCheckMarketplaceReadiness={onCheckMarketplaceReadiness}
        onPublishToMarketplace={onPublishToMarketplace}
        onRefreshMarketplacePublication={onRefreshMarketplacePublication}
      />,
    );

    expect(screen.getByText('Публикация в WooCommerce')).toBeInTheDocument();
    expect(screen.getByText('Карточка готова к публикации в магазин')).toBeInTheDocument();
    expect(screen.getByText('ID товара: 42')).toBeInTheDocument();
    expect(screen.getByText(/Подтверждено магазином/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Открыть в магазине' })).toHaveAttribute(
      'href',
      'http://localhost:8081/product/lokal/',
    );
    expect(screen.getByRole('link', { name: 'Открыть в админке' })).toHaveAttribute(
      'href',
      'http://localhost:8081/wp-admin/post.php?post=42&action=edit',
    );

    fireEvent.click(screen.getByRole('button', { name: 'Проверить готовность' }));
    expect(onCheckMarketplaceReadiness).toHaveBeenCalledOnce();

    fireEvent.click(screen.getByRole('button', { name: 'Опубликовать в магазин' }));
    expect(onPublishToMarketplace).toHaveBeenCalledOnce();

    fireEvent.click(screen.getByRole('button', { name: 'Проверить статус' }));
    expect(onRefreshMarketplacePublication).toHaveBeenCalledOnce();
  });
  it('открывает увеличенное превью изображения уточнения и закрывает его по Escape', () => {
    renderWithProviders(
      <CardDetailSection
        cardDetail={{
          ...cardDetail,
          clarifications: [
            {
              ...cardDetail.clarifications[0],
              question_id: 'media-q',
              scope_type: 'media',
              target_field: 'media',
              question_text: 'К какому товару относится это изображение?',
            },
          ],
        }}
        guard={{ version: 3, fingerprint: 'fp-3' }}
        locale="ru"
        onLocaleChange={vi.fn()}
        activeLocale={cardDetail.locales[0]}
        busy={false}
        clarificationAnswers={{}}
        onClarificationAnswerChange={vi.fn()}
        onClarificationAnswerClear={vi.fn()}
        requestText=""
        onRequestTextChange={vi.fn()}
        onCardAction={vi.fn()}
      />,
    );

    fireEvent.click(
      screen.getByRole('button', {
        name: 'Открыть изображение: К какому товару относится это изображение?',
      }),
    );
    const dialog = screen.getByRole('dialog', { name: 'Увеличенное изображение' });
    expect(dialog).toBeInTheDocument();
    expect(
      within(dialog).getByAltText('К какому товару относится это изображение?'),
    ).toHaveAttribute('src', '/api/v1/cards/clarifications/media-q/preview');

    fireEvent.keyDown(window, { key: 'Escape' });
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('показывает действия уточнения как кнопки и убирает вопрос после ответа', async () => {
    const onCardAction = vi.fn(async (action: () => Promise<unknown>) => {
      await action();
      return true;
    });
    renderWithProviders(
      <CardDetailSection
        cardDetail={{
          ...cardDetail,
          clarifications: [
            {
              ...cardDetail.clarifications[0],
              question_id: 'merge-q',
              target_field: 'product_merge',
              question_text: 'Это один товар?',
              answer_options: [
                { label: 'Объединить в один товар', action: 'merge' },
                { label: 'Оставить разными товарами', action: 'keep_separate' },
              ],
            },
          ],
        }}
        guard={{ version: 3, fingerprint: 'fp-3' }}
        locale="ru"
        onLocaleChange={vi.fn()}
        activeLocale={cardDetail.locales[0]}
        busy={false}
        clarificationAnswers={{}}
        onClarificationAnswerChange={vi.fn()}
        onClarificationAnswerClear={vi.fn()}
        requestText=""
        onRequestTextChange={vi.fn()}
        onCardAction={onCardAction}
      />,
    );

    expect(screen.getByText('Это один товар?')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Объединить в один товар' }));
    await waitFor(() =>
      expect(answerClarification).toHaveBeenCalledWith('merge-q', {
        answer_text: 'merge',
        question_version: 1,
      }),
    );
    expect(onCardAction).toHaveBeenCalledWith(expect.any(Function), 'clarificationMerged');
    await waitFor(() => {
      expect(screen.queryByText('Это один товар?')).not.toBeInTheDocument();
      expect(
        screen.queryByRole('button', { name: 'Объединить в один товар' }),
      ).not.toBeInTheDocument();
    });
  });

  it('ставит регенерацию текста и историю сразу после описания, до характеристик', () => {
    renderWithProviders(
      <CardDetailSection
        cardDetail={cardDetail}
        guard={{ version: 3, fingerprint: 'fp-3' }}
        locale="ru"
        onLocaleChange={vi.fn()}
        activeLocale={cardDetail.locales[0]}
        busy={false}
        clarificationAnswers={{}}
        onClarificationAnswerChange={vi.fn()}
        onClarificationAnswerClear={vi.fn()}
        requestText=""
        onRequestTextChange={vi.fn()}
        onCardAction={vi.fn()}
      />,
    );

    const description = screen.getByLabelText('Описание');
    const regen = screen.getByRole('button', { name: 'Перегенерировать текст' });
    const history = screen.getByRole('button', { name: 'Показать историю' });
    const specs = screen.getByText('Характеристики');

    expect(
      description.compareDocumentPosition(regen) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(regen.compareDocumentPosition(history) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(history.compareDocumentPosition(specs) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it('перегенерирует всю карточку и отдельные текстовые поля', async () => {
    const onCardAction = vi.fn(async (action: () => Promise<unknown>) => {
      await action();
      return true;
    });

    renderWithProviders(
      <CardDetailSection
        cardDetail={cardDetail}
        guard={{ version: 3, fingerprint: 'fp-3' }}
        locale="ru"
        onLocaleChange={vi.fn()}
        activeLocale={cardDetail.locales[0]}
        busy={false}
        clarificationAnswers={{}}
        onClarificationAnswerChange={vi.fn()}
        onClarificationAnswerClear={vi.fn()}
        requestText=""
        onRequestTextChange={vi.fn()}
        onCardAction={onCardAction}
      />,
    );

    fireEvent.click(screen.getByRole('button', { name: 'Перегенерировать текст' }));
    await waitFor(() =>
      expect(regenerateCard).toHaveBeenCalledWith('card-1', {
        expected_version: 3,
        expected_fingerprint: 'fp-3',
        fields: ['title', 'short_description', 'description', 'bullets'],
        locale: 'ru',
      }),
    );
    expect(await screen.findByText('Карточка перегенерирована')).toBeInTheDocument();
    expect(onCardAction).toHaveBeenLastCalledWith(expect.any(Function));

    fireEvent.click(screen.getByRole('button', { name: 'Перегенерировать название' }));
    await waitFor(() =>
      expect(regenerateCard).toHaveBeenCalledWith('card-1', {
        expected_version: 3,
        expected_fingerprint: 'fp-3',
        fields: ['title'],
        locale: 'ru',
      }),
    );
    const titleNotice = await screen.findByText('Поле перегенерировано');
    expect(titleNotice.closest('.mp-status-banner')).toHaveAttribute('role', 'status');
    expect(titleNotice.closest('.mp-status-banner')).toHaveAttribute('data-floating', 'true');
    expect(onCardAction).toHaveBeenLastCalledWith(expect.any(Function));

    fireEvent.click(screen.getByRole('button', { name: 'Перегенерировать описание' }));
    await waitFor(() =>
      expect(regenerateCard).toHaveBeenCalledWith('card-1', {
        expected_version: 3,
        expected_fingerprint: 'fp-3',
        fields: ['description'],
        locale: 'ru',
      }),
    );
    const descriptionNotice = await screen.findByText('Поле перегенерировано');
    expect(descriptionNotice.closest('.mp-status-banner')).toHaveAttribute('role', 'status');
    expect(onCardAction).toHaveBeenLastCalledWith(expect.any(Function));
  });

  it('при перегенерации поля крутит спиннер и дизейблит только его, не затрагивая общий и остальные поля', async () => {
    let resolveAction = () => {};
    let setBusyExternal: (next: boolean) => void = () => {};
    const onCardAction = vi.fn((action: () => Promise<unknown>) => {
      setBusyExternal(true);
      void action();
      return new Promise<boolean>((resolve) => {
        resolveAction = () => {
          setBusyExternal(false);
          resolve(true);
        };
      });
    });

    function Wrapper() {
      const [busy, setBusy] = useState(false);
      setBusyExternal = setBusy;
      return (
        <CardDetailSection
          cardDetail={cardDetail}
          guard={{ version: 3, fingerprint: 'fp-3' }}
          locale="ru"
          onLocaleChange={vi.fn()}
          activeLocale={cardDetail.locales[0]}
          busy={busy}
          clarificationAnswers={{}}
          onClarificationAnswerChange={vi.fn()}
          onClarificationAnswerClear={vi.fn()}
          requestText=""
          onRequestTextChange={vi.fn()}
          onCardAction={onCardAction}
        />
      );
    }

    renderWithProviders(<Wrapper />);

    const fullRegenBtn = screen.getByRole('button', { name: 'Перегенерировать текст' });
    const titleRegenBtn = screen.getByRole('button', { name: 'Перегенерировать название' });
    const descRegenBtn = screen.getByRole('button', { name: 'Перегенерировать описание' });
    const titleInput = screen.getByLabelText(/Название/);
    const descInput = screen.getByLabelText(/Описание/);
    const priceInput = screen.getByLabelText(/Цена/);

    fireEvent.click(titleRegenBtn);
    expect(titleRegenBtn).toHaveAttribute('data-loading', 'true');
    expect(titleInput).toBeDisabled();
    expect(descRegenBtn).not.toHaveAttribute('data-loading', 'true');
    expect(descRegenBtn).not.toBeDisabled();
    expect(descInput).not.toBeDisabled();
    expect(priceInput).not.toBeDisabled();
    expect(fullRegenBtn).not.toHaveAttribute('data-loading', 'true');
    expect(fullRegenBtn).not.toBeDisabled();

    resolveAction();
    await waitFor(() => expect(titleRegenBtn).not.toHaveAttribute('data-loading', 'true'));
    expect(titleInput).not.toBeDisabled();
  });

  it('при общей перегенерации дизейблит все поля и крутит только общий спиннер', async () => {
    let resolveAction = () => {};
    const onCardAction = vi.fn((action: () => Promise<unknown>) => {
      void action();
      return new Promise<boolean>((resolve) => {
        resolveAction = () => resolve(true);
      });
    });

    renderWithProviders(
      <CardDetailSection
        cardDetail={cardDetail}
        guard={{ version: 3, fingerprint: 'fp-3' }}
        locale="ru"
        onLocaleChange={vi.fn()}
        activeLocale={cardDetail.locales[0]}
        busy={false}
        clarificationAnswers={{}}
        onClarificationAnswerChange={vi.fn()}
        onClarificationAnswerClear={vi.fn()}
        requestText=""
        onRequestTextChange={vi.fn()}
        onCardAction={onCardAction}
      />,
    );

    const fullRegenBtn = screen.getByRole('button', { name: 'Перегенерировать текст' });
    const titleRegenBtn = screen.getByRole('button', { name: 'Перегенерировать название' });
    const descRegenBtn = screen.getByRole('button', { name: 'Перегенерировать описание' });
    const titleInput = screen.getByLabelText(/Название/);
    const descInput = screen.getByLabelText(/Описание/);
    const priceInput = screen.getByLabelText(/Цена/);
    const approveBtn = screen.getByRole('button', { name: /Одобрить/ });

    fireEvent.click(fullRegenBtn);
    expect(fullRegenBtn).toHaveAttribute('data-loading', 'true');
    expect(titleRegenBtn).not.toHaveAttribute('data-loading', 'true');
    expect(titleRegenBtn).toBeDisabled();
    expect(descRegenBtn).not.toHaveAttribute('data-loading', 'true');
    expect(descRegenBtn).toBeDisabled();
    expect(titleInput).toBeDisabled();
    expect(descInput).toBeDisabled();
    expect(priceInput).toBeDisabled();
    expect(approveBtn).toBeDisabled();
    expect(approveBtn).not.toHaveAttribute('data-loading', 'true');

    resolveAction();
    await waitFor(() => expect(fullRegenBtn).not.toHaveAttribute('data-loading', 'true'));
    expect(titleInput).not.toBeDisabled();
    expect(descInput).not.toBeDisabled();
    expect(priceInput).not.toBeDisabled();
  });

  it('меняет бейдж origin на USER_INPUT при правке и возвращает предыдущий статус при возврате к baseline', () => {
    const detailWithOrigins: CardDetail = {
      ...cardDetail,
      field_origins: {
        title: 'GENERATED',
        description: 'USER_INPUT',
      },
      payload: {
        ...cardDetail.payload,
        field_origin_baselines: {
          description: { value: 'Исходное описание', origin: 'DETERMINISTIC' },
        },
      },
    };

    renderWithProviders(
      <CardDetailSection
        cardDetail={detailWithOrigins}
        guard={{ version: 3, fingerprint: 'fp-3' }}
        locale="ru"
        onLocaleChange={vi.fn()}
        activeLocale={detailWithOrigins.locales[0]}
        busy={false}
        clarificationAnswers={{}}
        onClarificationAnswerChange={vi.fn()}
        onClarificationAnswerClear={vi.fn()}
        requestText=""
        onRequestTextChange={vi.fn()}
        onCardAction={vi.fn()}
      />,
    );

    // Изначально у title — Сгенерировано ИИ, у description — Вручную.
    const titleInput = screen.getByLabelText(/Название/);
    expect(screen.getByText('Сгенерировано ИИ')).toBeInTheDocument();

    // Редактируем title → статус сразу переключается на Вручную.
    fireEvent.change(titleInput, { target: { value: 'Новое название' } });
    expect(screen.queryByText('Сгенерировано ИИ')).not.toBeInTheDocument();

    // Возвращаем title к исходному значению (с пробелами) → статус возвращается в Сгенерировано ИИ.
    fireEvent.change(titleInput, { target: { value: '  Локаль  ' } });
    expect(screen.getByText('Сгенерировано ИИ')).toBeInTheDocument();

    // Возвращаем ранее сохранённое description к сохранённому baseline → статус возвращается в «По правилу».
    const descInput = screen.getByLabelText(/Описание/);
    fireEvent.change(descInput, { target: { value: 'Исходное описание' } });
    expect(screen.getByText('По правилу')).toBeInTheDocument();
  });

  it('после выбора варианта категории с origin GENERATED сворачивает список и оставляет статус ИИ', () => {
    const paths = {
      input: 'Оборудование для бизнеса / Рекламные конструкции / LED-экраны',
      generated: 'Оборудование для бизнеса / Рекламные конструкции / LED-экраны с шагом P8',
    };
    const detailWithSuggestions: CardDetail = {
      ...cardDetail,
      payload: {
        ...cardDetail.payload,
        category: {
          path: paths.input,
          suggestions: [
            { code: 'GENERATED', path: paths.generated, origin: 'GENERATED' },
            {
              code: 'EXTERNAL_WEB',
              path: 'Электроника / Дисплеи и экраны / Наружные LED-экраны',
              origin: 'EXTERNAL_WEB',
            },
          ],
        },
      },
    };

    renderWithProviders(
      <CardDetailSection
        cardDetail={detailWithSuggestions}
        guard={{ version: 3, fingerprint: 'fp-3' }}
        locale="ru"
        onLocaleChange={vi.fn()}
        activeLocale={detailWithSuggestions.locales[0]}
        busy={false}
        clarificationAnswers={{}}
        onClarificationAnswerChange={vi.fn()}
        onClarificationAnswerClear={vi.fn()}
        requestText=""
        onRequestTextChange={vi.fn()}
        onCardAction={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole('button', { name: /Варианты \(2\)/ }));
    expect(screen.getByRole('button', { name: /Скрыть варианты/ })).toHaveAttribute(
      'aria-expanded',
      'true',
    );

    const generatedButton = screen
      .getAllByRole('button')
      .find((node) => node.textContent?.includes(paths.generated));
    expect(generatedButton).toBeTruthy();
    fireEvent.click(generatedButton!);

    // Список вариантов свернулся.
    expect(screen.getByRole('button', { name: /Варианты \(2\)/ })).toHaveAttribute(
      'aria-expanded',
      'false',
    );
    // Значение категории подставилось, а статус остался «Сгенерировано ИИ», не «Вручную».
    const categoryInput = screen.getByLabelText(/Категория/) as HTMLInputElement;
    expect(categoryInput.value).toBe(paths.generated);
    const originBadge = categoryInput
      .closest('div')
      ?.parentElement?.querySelector('.mantine-Badge-root');
    expect(originBadge?.textContent).toBe('Сгенерировано ИИ');
  });

  it('показывает варианты категории на языке активной локали карточки', () => {
    const detailWithLocalizedSuggestions: CardDetail = {
      ...cardDetail,
      locales: [
        {
          ...cardDetail.locales[0],
          locale: 'en',
          fields: {
            category_suggestions: {
              '0': '[en] Electronics / Headphones',
              '1': '[en] Audio / Wireless headphones',
            },
          },
        },
      ],
      payload: {
        ...cardDetail.payload,
        category: {
          path: 'Электроника / Наушники',
          suggestions: [
            { code: 'GENERATED', path: 'Электроника / Наушники', origin: 'GENERATED' },
            {
              code: 'EXTERNAL_WEB',
              path: 'Аудиотехника / Беспроводные наушники',
              origin: 'EXTERNAL_WEB',
            },
          ],
        },
      },
    };

    renderWithProviders(
      <CardDetailSection
        cardDetail={detailWithLocalizedSuggestions}
        guard={{ version: 3, fingerprint: 'fp-3' }}
        locale="en"
        onLocaleChange={vi.fn()}
        activeLocale={detailWithLocalizedSuggestions.locales[0]}
        busy={false}
        clarificationAnswers={{}}
        onClarificationAnswerChange={vi.fn()}
        onClarificationAnswerClear={vi.fn()}
        requestText=""
        onRequestTextChange={vi.fn()}
        onCardAction={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole('button', { name: /Варианты \(2\)/ }));
    expect(screen.getByText('[en] Electronics / Headphones')).toBeInTheDocument();
    expect(screen.getByText('[en] Audio / Wireless headphones')).toBeInTheDocument();
    expect(screen.queryByText('Электроника / Наушники')).not.toBeInTheDocument();
  });

  it('показывает уведомление о результате обновления курсов валют в карточке', async () => {
    vi.mocked(refreshJobFxSnapshot).mockResolvedValueOnce({
      snapshot_fingerprint: 'fp-fx-1',
      rates: { USD: '0.011' },
      new_versions: 1,
      unchanged: 2,
    });
    vi.mocked(fetchFxRates)
      .mockResolvedValueOnce({ base: 'RUB', source: 'cbr', rates: { USD: '0.01' } })
      .mockResolvedValueOnce({ base: 'RUB', source: 'cbr', rates: { USD: '0.011' } })
      .mockRejectedValueOnce(new Error('fx offline'));

    const onCardAction = vi.fn().mockResolvedValue(true);
    renderWithProviders(
      <CardDetailSection
        cardDetail={cardDetail}
        guard={{ version: 3, fingerprint: 'fp-3' }}
        locale="ru"
        onLocaleChange={vi.fn()}
        activeLocale={cardDetail.locales[0]}
        busy={false}
        clarificationAnswers={{}}
        onClarificationAnswerChange={vi.fn()}
        onClarificationAnswerClear={vi.fn()}
        requestText=""
        onRequestTextChange={vi.fn()}
        onCardAction={onCardAction}
      />,
    );

    const refreshFxBtn = screen.getByRole('button', { name: 'Обновить курсы' });
    fireEvent.click(refreshFxBtn);

    await waitFor(() => {
      expect(
        screen.getByText('Курсы обновлены (новых версий: 1, без изменений: 2)'),
      ).toBeInTheDocument();
    });
    expect(onCardAction).toHaveBeenCalledOnce();

    vi.mocked(refreshJobFxSnapshot).mockRejectedValueOnce(new Error('fx error'));
    fireEvent.click(refreshFxBtn);

    await waitFor(() => {
      expect(screen.getByText('Не удалось обновить курсы валют')).toBeInTheDocument();
    });
  });

  it('автоматически скрывает подробное уведомление об обновлении курсов через 6 секунд', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      vi.mocked(refreshJobFxSnapshot).mockResolvedValueOnce({
        snapshot_fingerprint: 'fp-fx-2',
        rates: { USD: '0.011' },
        new_versions: 2,
        unchanged: 0,
      });
      vi.mocked(fetchFxRates)
        .mockResolvedValueOnce({ base: 'RUB', source: 'cbr', rates: { USD: '0.01' } })
        .mockResolvedValueOnce({ base: 'RUB', source: 'cbr', rates: { USD: '0.011' } });

      renderWithProviders(
        <CardDetailSection
          cardDetail={cardDetail}
          guard={{ version: 3, fingerprint: 'fp-3' }}
          locale="ru"
          onLocaleChange={vi.fn()}
          activeLocale={cardDetail.locales[0]}
          busy={false}
          clarificationAnswers={{}}
          onClarificationAnswerChange={vi.fn()}
          onClarificationAnswerClear={vi.fn()}
          requestText=""
          onRequestTextChange={vi.fn()}
          onCardAction={vi.fn().mockResolvedValue(true)}
        />,
      );

      fireEvent.click(screen.getByRole('button', { name: 'Обновить курсы' }));

      await waitFor(() => {
        expect(
          screen.getByText('Курсы обновлены (новых версий: 2, без изменений: 0)'),
        ).toBeInTheDocument();
      });

      await act(async () => {
        await vi.advanceTimersByTimeAsync(5000);
      });

      expect(
        screen.getByText('Курсы обновлены (новых версий: 2, без изменений: 0)'),
      ).toBeInTheDocument();

      await act(async () => {
        await vi.advanceTimersByTimeAsync(1000);
      });

      expect(
        screen.queryByText('Курсы обновлены (новых версий: 2, без изменений: 0)'),
      ).not.toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it('показывает индикатор обработки при первом переводе на выбранную локаль', () => {
    renderWithProviders(
      <CardDetailSection
        cardDetail={cardDetail}
        guard={{ version: 3, fingerprint: 'fp-3' }}
        locale="zh-CN"
        onLocaleChange={vi.fn()}
        activeLocale={cardDetail.locales[0]}
        translatingLocales={['zh-CN']}
        busy={false}
        clarificationAnswers={{}}
        onClarificationAnswerChange={vi.fn()}
        onClarificationAnswerClear={vi.fn()}
        requestText=""
        onRequestTextChange={vi.fn()}
        onCardAction={vi.fn().mockResolvedValue(true)}
      />,
    );

    expect(screen.getByRole('status')).toHaveTextContent('Переводим…');
    expect(screen.getByText('中文')).toBeInTheDocument();
    expect(screen.getByLabelText('Название')).toBeDisabled();
    expect(screen.getByLabelText('Описание')).toBeDisabled();
    expect(screen.getByLabelText('Категория')).toBeDisabled();
  });

  it('не показывает панель сохранения и не блокирует одобрение при переключении карточек', () => {
    const secondCard: CardDetail = {
      ...cardDetail,
      card_id: 'card-2',
      version: 1,
      fingerprint: 'fp-card-2',
      payload: {
        ...cardDetail.payload,
        title: 'Другой товар',
      },
      locales: [
        {
          ...cardDetail.locales[0],
          title: 'Другая локаль',
        },
      ],
    };

    const { rerender } = renderWithProviders(
      <CardDetailSection
        cardDetail={cardDetail}
        guard={{ version: 3, fingerprint: 'fp-3' }}
        locale="ru"
        onLocaleChange={vi.fn()}
        activeLocale={cardDetail.locales[0]}
        busy={false}
        clarificationAnswers={{}}
        onClarificationAnswerChange={vi.fn()}
        onClarificationAnswerClear={vi.fn()}
        requestText=""
        onRequestTextChange={vi.fn()}
        onCardAction={vi.fn().mockResolvedValue(true)}
      />,
    );

    expect(screen.queryByRole('button', { name: 'Сохранить изменения' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Одобрить карточку' })).toBeEnabled();

    rerender(
      <CardDetailSection
        cardDetail={secondCard}
        guard={{ version: 1, fingerprint: 'fp-card-2' }}
        locale="ru"
        onLocaleChange={vi.fn()}
        activeLocale={secondCard.locales[0]}
        busy={false}
        clarificationAnswers={{}}
        onClarificationAnswerChange={vi.fn()}
        onClarificationAnswerClear={vi.fn()}
        requestText=""
        onRequestTextChange={vi.fn()}
        onCardAction={vi.fn().mockResolvedValue(true)}
      />,
    );

    expect(screen.getByLabelText('Название')).toHaveValue('Другая локаль');
    expect(screen.queryByRole('button', { name: 'Сохранить изменения' })).not.toBeInTheDocument();
    expect(
      screen.queryByText('Сохраните правки перед одобрением карточки'),
    ).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Одобрить карточку' })).toBeEnabled();
  });

  it('скрывает устаревший текст и показывает спиннер в полях с pending_translations', () => {
    const pendingLocale = {
      ...cardDetail.locales[0],
      locale: 'en' as const,
      title: 'Old English Title',
      description: 'Kept English Description',
      fields: {
        pending_translations: {
          title: { text: 'Новое название', source_locale: 'ru' },
        },
      },
    };
    const pendingCard = {
      ...cardDetail,
      locales: [cardDetail.locales[0], pendingLocale],
    };

    renderWithProviders(
      <CardDetailSection
        cardDetail={pendingCard}
        guard={{ version: 1, fingerprint: 'fp-1' }}
        locale="en"
        onLocaleChange={vi.fn()}
        activeLocale={pendingLocale}
        translatingLocales={['en']}
        busy={false}
        clarificationAnswers={{}}
        onClarificationAnswerChange={vi.fn()}
        onClarificationAnswerClear={vi.fn()}
        requestText=""
        onRequestTextChange={vi.fn()}
        onCardAction={vi.fn().mockResolvedValue(true)}
      />,
    );

    const titleInput = screen.getByLabelText('Название');
    expect(titleInput).toHaveValue('');
    expect(titleInput).toBeDisabled();
    expect(screen.queryByRole('status')).not.toBeInTheDocument();
    expect(screen.getByLabelText('Описание')).toHaveValue('Kept English Description');
    expect(screen.getByLabelText('Описание')).toBeEnabled();
  });

  it('при сохранении правок спиннер только на «Сохранить изменения», а одобрение/отклонение — просто дизейбл', async () => {
    let resolveAction = () => {};
    let setBusyExternal: (next: boolean) => void = () => {};
    const onCardAction = vi.fn((action: () => Promise<unknown>) => {
      setBusyExternal(true);
      void action();
      return new Promise<boolean>((resolve) => {
        resolveAction = () => {
          setBusyExternal(false);
          resolve(true);
        };
      });
    });

    function Wrapper() {
      const [busy, setBusy] = useState(false);
      setBusyExternal = setBusy;
      return (
        <CardDetailSection
          cardDetail={cardDetail}
          guard={{ version: 3, fingerprint: 'fp-3' }}
          locale="ru"
          onLocaleChange={vi.fn()}
          activeLocale={cardDetail.locales[0]}
          busy={busy}
          clarificationAnswers={{}}
          onClarificationAnswerChange={vi.fn()}
          onClarificationAnswerClear={vi.fn()}
          requestText=""
          onRequestTextChange={vi.fn()}
          onCardAction={onCardAction}
        />
      );
    }

    renderWithProviders(<Wrapper />);
    fireEvent.change(screen.getByLabelText('Название'), { target: { value: 'Новое название' } });
    const saveBtn = screen.getByRole('button', { name: 'Сохранить изменения' });
    const approveBtn = screen.getByRole('button', { name: 'Одобрить карточку' });
    const rejectButtons = screen.getAllByRole('button', { name: 'Отклонить' });
    const rejectBtn = rejectButtons[rejectButtons.length - 1];

    fireEvent.click(saveBtn);

    expect(saveBtn).toHaveAttribute('data-loading', 'true');
    expect(approveBtn).not.toHaveAttribute('data-loading', 'true');
    expect(rejectBtn).not.toHaveAttribute('data-loading', 'true');
    expect(approveBtn).toBeDisabled();
    expect(rejectBtn).toBeDisabled();

    resolveAction();
    await waitFor(() => expect(saveBtn).not.toHaveAttribute('data-loading', 'true'));
  });

  it('дизейблит кнопку одобрения, если подтверждение текущей версии уже действует', () => {
    renderWithProviders(
      <CardDetailSection
        cardDetail={{ ...cardDetail, approval_status: 'APPROVED', approval_current: true }}
        guard={{ version: 3, fingerprint: 'fp-3' }}
        locale="ru"
        onLocaleChange={vi.fn()}
        activeLocale={cardDetail.locales[0]}
        busy={false}
        clarificationAnswers={{}}
        onClarificationAnswerChange={vi.fn()}
        onClarificationAnswerClear={vi.fn()}
        requestText=""
        onRequestTextChange={vi.fn()}
        onCardAction={vi.fn()}
      />,
    );

    const approveBtn = screen.getByRole('button', { name: 'Одобрить карточку' });
    expect(approveBtn).toBeDisabled();
    fireEvent.click(approveBtn);
    expect(reviewCard).not.toHaveBeenCalled();
  });

  it('оставляет кнопку одобрения активной, если одобрение устарело после правок', () => {
    renderWithProviders(
      <CardDetailSection
        cardDetail={{ ...cardDetail, approval_status: 'APPROVED', approval_current: false }}
        guard={{ version: 4, fingerprint: 'fp-4' }}
        locale="ru"
        onLocaleChange={vi.fn()}
        activeLocale={cardDetail.locales[0]}
        busy={false}
        clarificationAnswers={{}}
        onClarificationAnswerChange={vi.fn()}
        onClarificationAnswerClear={vi.fn()}
        requestText=""
        onRequestTextChange={vi.fn()}
        onCardAction={vi.fn()}
      />,
    );

    expect(screen.getByRole('button', { name: 'Одобрить карточку' })).toBeEnabled();
  });

  it('дизейблит кнопку отклонения, если карточка уже отклонена', () => {
    renderWithProviders(
      <CardDetailSection
        cardDetail={{ ...cardDetail, approval_status: 'REJECTED', approval_current: false }}
        guard={{ version: 3, fingerprint: 'fp-3' }}
        locale="ru"
        onLocaleChange={vi.fn()}
        activeLocale={cardDetail.locales[0]}
        busy={false}
        clarificationAnswers={{}}
        onClarificationAnswerChange={vi.fn()}
        onClarificationAnswerClear={vi.fn()}
        requestText=""
        onRequestTextChange={vi.fn()}
        onCardAction={vi.fn()}
      />,
    );

    const rejectButtons = screen.getAllByRole('button', { name: 'Отклонить' });
    const rejectBtn = rejectButtons[rejectButtons.length - 1];
    expect(rejectBtn).toBeDisabled();
    fireEvent.click(rejectBtn);
    expect(reviewCard).not.toHaveBeenCalled();
  });

  it('при одобрении спиннер только на кнопке одобрения, отклонение остаётся дизейблом', async () => {
    let resolveAction = () => {};
    let setBusyExternal: (next: boolean) => void = () => {};
    const onCardAction = vi.fn((action: () => Promise<unknown>) => {
      setBusyExternal(true);
      void action();
      return new Promise<boolean>((resolve) => {
        resolveAction = () => {
          setBusyExternal(false);
          resolve(true);
        };
      });
    });

    function Wrapper() {
      const [busy, setBusy] = useState(false);
      setBusyExternal = setBusy;
      return (
        <CardDetailSection
          cardDetail={cardDetail}
          guard={{ version: 3, fingerprint: 'fp-3' }}
          locale="ru"
          onLocaleChange={vi.fn()}
          activeLocale={cardDetail.locales[0]}
          busy={busy}
          clarificationAnswers={{}}
          onClarificationAnswerChange={vi.fn()}
          onClarificationAnswerClear={vi.fn()}
          requestText=""
          onRequestTextChange={vi.fn()}
          onCardAction={onCardAction}
        />
      );
    }

    renderWithProviders(<Wrapper />);
    const approveBtn = screen.getByRole('button', { name: 'Одобрить карточку' });
    const rejectButtons = screen.getAllByRole('button', { name: 'Отклонить' });
    const rejectBtn = rejectButtons[rejectButtons.length - 1];

    fireEvent.click(approveBtn);

    expect(approveBtn).toHaveAttribute('data-loading', 'true');
    expect(rejectBtn).not.toHaveAttribute('data-loading', 'true');
    expect(rejectBtn).toBeDisabled();

    resolveAction();
    await waitFor(() => expect(approveBtn).not.toHaveAttribute('data-loading', 'true'));
  });
});
