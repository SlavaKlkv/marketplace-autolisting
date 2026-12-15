import { describe, expect, it } from 'vitest';

import { formatDateTime } from './formatDateTime';

describe('formatDateTime', () => {
  it('возвращает пустую строку для пустого значения', () => {
    expect(formatDateTime(null, 'ru')).toBe('');
    expect(formatDateTime(undefined, 'ru')).toBe('');
    expect(formatDateTime('', 'ru')).toBe('');
  });

  it('форматирует ISO-дату с временем для локали', () => {
    const iso = '2026-12-15T12:34:00Z';
    const expected = new Intl.DateTimeFormat('ru', {
      day: '2-digit',
      month: '2-digit',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    }).format(new Date(iso));

    expect(formatDateTime(iso, 'ru')).toBe(expected);
  });

  it('возвращает исходную строку при невалидной дате', () => {
    expect(formatDateTime('not-a-date', 'ru')).toBe('not-a-date');
  });
});
