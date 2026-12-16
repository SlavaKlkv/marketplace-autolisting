import type { CardSummary } from '../api/client';

/** Число карточек, чьи id есть в `selectedIds` (O(n), без includes-цикла). */
export function countSelectedCards(
  cards: readonly CardSummary[],
  selectedIds: readonly string[],
): number {
  const selected = new Set(selectedIds);
  return cards.reduce((count, card) => (selected.has(card.card_id) ? count + 1 : count), 0);
}

/** Страница (1-based) с активной карточкой; 1, если карточки нет в списке. */
export function pageForCard(
  cards: readonly CardSummary[],
  activeCardId: string | null,
  pageSize: number,
): number {
  if (!activeCardId || cards.length === 0 || pageSize <= 0) {
    return 1;
  }
  const index = cards.findIndex((card) => card.card_id === activeCardId);
  return index >= 0 ? Math.floor(index / pageSize) + 1 : 1;
}
