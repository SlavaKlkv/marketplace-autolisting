import { describe, expect, it } from 'vitest';

import type { CardSummary } from '../api/client';
import { countSelectedCards, pageForCard } from './cardSelection';

function card(id: string): CardSummary {
  return { card_id: id } as CardSummary;
}

describe('countSelectedCards', () => {
  it('считает только выбранные карточки', () => {
    const cards = [card('a'), card('b'), card('c')];
    expect(countSelectedCards(cards, ['a', 'c'])).toBe(2);
  });

  it('возвращает 0 при пустом выборе', () => {
    expect(countSelectedCards([card('a')], [])).toBe(0);
  });
});

describe('pageForCard', () => {
  const cards = Array.from({ length: 25 }, (_, index) => card(`c${index}`));

  it('вычисляет страницу по индексу активной карточки', () => {
    expect(pageForCard(cards, 'c12', 10)).toBe(2);
  });

  it('возвращает 1 без активной карточки', () => {
    expect(pageForCard(cards, null, 10)).toBe(1);
  });

  it('возвращает 1, если карточка отсутствует', () => {
    expect(pageForCard(cards, 'missing', 10)).toBe(1);
  });
});
