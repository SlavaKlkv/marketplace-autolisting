import { MantineProvider } from '@mantine/core';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import type { CardDetail, CardVersion } from '../../api/client';
import { CardVersionsPanel } from './CardVersionsPanel';

const fetchCardVersionsMock = vi.fn<() => Promise<CardVersion[]>>();
const fetchCardMock = vi.fn<(cardId: string, version?: number) => Promise<CardDetail>>();
const restoreCardVersionMock = vi.fn();

vi.mock('../../api/client', async () => {
  const actual = await vi.importActual<typeof import('../../api/client')>('../../api/client');
  return {
    ...actual,
    fetchCardVersions: () => fetchCardVersionsMock(),
    fetchCard: (cardId: string, version?: number) => fetchCardMock(cardId, version),
    restoreCardVersion: (...args: unknown[]) => restoreCardVersionMock(...args),
  };
});

function makeCardDetail(overrides: Partial<CardDetail> = {}): CardDetail {
  return {
    card_id: 'card-1',
    version: 3,
    fingerprint: 'fp33333333',
    approval_status: 'PENDING',
    processing_job_id: 'job-1',
    category_code: 'chairs',
    category_path: 'Мебель / Стулья',
    title: 'Кресло текущее',
    price: { amount: '12000', currency: 'RUB' },
    payload: {
      title: 'Кресло текущее',
      description: 'Текущее описание',
      price: { amount: '12000', currency: 'RUB' },
      fx: { base: 'RUB', rates: { USD: '0.012', CNY: '0.085' } },
      category: { code: 'chairs', path: 'Мебель / Стулья' },
    },
    field_origins: {},
    locales: [
      {
        locale: 'ru',
        title: 'Кресло текущее',
        description: 'Текущее описание',
        original_title: null,
        original_description: null,
        original_language: 'ru',
        is_original: true,
        origin_label: 'Оригинал',
        fields: {},
      },
    ],
    review_items: [],
    media: [],
    clarifications: [],
    readiness: { ready: true, checks: [] },
    approval_current: false,
    ...overrides,
  };
}

describe('CardVersionsPanel', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    fetchCardVersionsMock.mockResolvedValue([
      {
        from_version: null,
        to_version: 1,
        change_source: 'GENERATION',
        from_fingerprint: null,
        to_fingerprint: 'fp11111111',
        created_at: '2026-12-10T10:00:00Z',
      },
      {
        from_version: 1,
        to_version: 2,
        change_source: 'FX_CHANGE',
        from_fingerprint: 'fp11111111',
        to_fingerprint: 'fp22222222',
        created_at: '2026-12-11T12:30:00Z',
      },
      {
        from_version: 2,
        to_version: 3,
        change_source: 'FX_CHANGE',
        from_fingerprint: 'fp22222222',
        to_fingerprint: 'fp25252525',
        created_at: '2026-12-11T14:30:00Z',
      },
      {
        from_version: 3,
        to_version: 4,
        change_source: 'USER_EDIT',
        from_fingerprint: 'fp25252525',
        to_fingerprint: 'fp33333333',
        created_at: '2026-12-12T15:45:00Z',
      },
    ]);
    fetchCardMock.mockImplementation(async (_cardId, version) => {
      if (version === 1) {
        return makeCardDetail({
          version: 1,
          fingerprint: 'fp11111111',
          title: 'Кресло старое',
          payload: {
            title: 'Кресло старое',
            description: 'Старое описание',
            price: { amount: '10000', currency: 'RUB' },
            fx: { base: 'RUB', rates: { USD: '0.011', CNY: '0.080' } },
          },
          locales: [
            {
              locale: 'ru',
              title: 'Кресло старое',
              description: 'Старое описание',
              original_title: null,
              original_description: null,
              original_language: 'ru',
              is_original: true,
              origin_label: 'Оригинал',
              fields: {},
            },
          ],
        });
      }
      return makeCardDetail({
        version: 2,
        fingerprint: 'fp22222222',
        payload: {
          title: 'Кресло текущее',
          description: 'Текущее описание',
          price: { amount: '12000', currency: 'RUB' },
          fx: { base: 'RUB', rates: { USD: '0.010', CNY: '0.075' } },
        },
      });
    });
    restoreCardVersionMock.mockResolvedValue({ created_new_version: true });
  });

  it('shows creation dates, expands version fields, and restores single field, FX, or whole version', async () => {
    const onCardAction = vi.fn(async (action: () => Promise<unknown>) => {
      await action();
      return true;
    });

    render(
      <MantineProvider>
        <CardVersionsPanel
          cardId="card-1"
          cardVersion={4}
          cardDetail={makeCardDetail({ version: 4 })}
          guard={{ version: 4, fingerprint: 'fp33333333' }}
          locale="ru"
          busy={false}
          onCardAction={onCardAction}
        />
      </MantineProvider>,
    );

    fireEvent.click(screen.getByRole('button', { name: 'Показать историю' }));

    await waitFor(() => {
      expect(screen.getAllByText('v1').length).toBeGreaterThan(0);
    });

    // Дата создания отображается в списке, USER_EDIT переведён в «Правка»
    expect(screen.getAllByText(/2026/).length).toBeGreaterThan(0);
    expect(screen.getByText('Правка')).toBeInTheDocument();
    expect(screen.queryByText('USER_EDIT')).not.toBeInTheDocument();

    // Разворачиваем все версии сразу
    fireEvent.click(screen.getByRole('button', { name: 'Развернуть все' }));

    await waitFor(() => {
      expect(screen.getByText('Кресло старое')).toBeInTheDocument();
    });

    // Для FX_CHANGE показывается «Подставить курсы», а не «Подставить всю версию»
    expect(screen.getByRole('button', { name: 'Подставить курсы' })).toBeInTheDocument();
    // Для редактируемой версии есть кнопка «Применить редактируемые поля» и кнопки «Копировать»
    expect(
      screen.getByRole('button', { name: 'Применить редактируемые поля' }),
    ).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: 'Копировать' }).length).toBeGreaterThan(0);

    // Подстановка одного поля (например, первого отличающегося поля)
    const applyButtons = screen.getAllByRole('button', { name: 'Подставить' });
    expect(applyButtons.length).toBeGreaterThan(0);
    fireEvent.click(applyButtons[0]);

    await waitFor(() => {
      expect(restoreCardVersionMock).toHaveBeenCalledWith(
        'card-1',
        2,
        expect.objectContaining({
          expected_version: 4,
          expected_fingerprint: 'fp33333333',
          fields: ['fx'],
        }),
      );
    });

    // Подстановка всех редактируемых полей версии v1 (без курсов FX)
    const restoreEditableButtons = screen.getAllByRole('button', {
      name: 'Применить редактируемые поля',
    });
    fireEvent.click(restoreEditableButtons[restoreEditableButtons.length - 1]);

    await waitFor(() => {
      expect(restoreCardVersionMock).toHaveBeenCalledWith(
        'card-1',
        1,
        expect.objectContaining({
          expected_version: 4,
          expected_fingerprint: 'fp33333333',
          fields: ['title', 'description', 'price'],
        }),
      );
    });
  });
});
