export type PaginationItem =
  | { type: 'page'; page: number }
  | { type: 'edge'; page: number }
  | { type: 'current'; page: number }
  | { type: 'prev'; page: number }
  | { type: 'next'; page: number };

function pageItems(current: number, total: number): PaginationItem[] {
  return Array.from({ length: total }, (_, index) => {
    const n = index + 1;
    return n === current
      ? { type: 'current' as const, page: n }
      : { type: 'page' as const, page: n };
  });
}

/**
 * Полоса пагинации (всегда <= 5 слотов).
 * total <= 5 — все номера;
 * total >= 6 — первая и последняя страницы всегда по краям;
 * total >= 6 и C = T — [1] [<] [T-1] [>] [T/ввод], стрелка вперёд приглушена;
 * иначе — [1] [<] [C/ввод] [>] [T].
 * Подсветка только у текущей цифры; стрелки не подсвечиваются.
 */
export function buildPaginationItems(current: number, total: number): PaginationItem[] {
  if (total <= 0) return [];
  const page = Math.min(Math.max(1, current), total);

  if (total <= 5) {
    return pageItems(page, total);
  }

  if (page === 1) {
    return [
      { type: 'current', page: 1 },
      { type: 'prev', page: 1 },
      { type: 'page', page: 2 },
      { type: 'next', page: 2 },
      { type: 'edge', page: total },
    ];
  }

  // На последней: в центре предпоследняя, текущая справа, «>» приглушена.
  if (page === total) {
    return [
      { type: 'edge', page: 1 },
      { type: 'prev', page: total - 1 },
      { type: 'page', page: total - 1 },
      { type: 'next', page: total },
      { type: 'current', page: total },
    ];
  }

  return [
    { type: 'edge', page: 1 },
    { type: 'prev', page: page - 1 },
    { type: 'current', page },
    { type: 'next', page: page + 1 },
    { type: 'edge', page: total },
  ];
}

/** Оставляет только цифры не длиннее maxDigits; ведущий 0 заменяется следующей цифрой. */
export function sanitizePaginationPageInput(raw: string, maxDigits: number): string {
  let digits = raw.replace(/\D/g, '');
  if (digits.length > 1 && digits.startsWith('0')) {
    digits = digits.replace(/^0+/, '') || '0';
  }
  if (maxDigits > 0 && digits.length > maxDigits) {
    digits = digits.slice(0, maxDigits);
  }
  return digits;
}
