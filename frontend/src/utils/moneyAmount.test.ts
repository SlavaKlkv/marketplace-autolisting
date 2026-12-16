import { describe, expect, it } from 'vitest';

import { formatMoneyAmount } from './moneyAmount';

describe('formatMoneyAmount', () => {
  it('убирает хвостовые нули после запятой у валют с 2 знаками', () => {
    expect(formatMoneyAmount('100000.000000', 'RUB', { RUB: 2 })).toBe('100000');
    expect(formatMoneyAmount('100000.50', 'RUB', { RUB: 2 })).toBe('100000.5');
    expect(formatMoneyAmount('1490.50', 'USD', { USD: 2 })).toBe('1490.5');
    expect(formatMoneyAmount('0.10', 'USD', { USD: 2 })).toBe('0.1');
  });

  it('для валют без копеек округляет до целого', () => {
    expect(formatMoneyAmount('1500.00', 'JPY', { JPY: 0 })).toBe('1500');
    expect(formatMoneyAmount('1500.56', 'JPY', { JPY: 0 })).toBe('1501');
    expect(formatMoneyAmount('1500.56', 'KRW', { KRW: 0 })).toBe('1501');
  });

  it('неизвестную валюту трактует как 2 знака', () => {
    expect(formatMoneyAmount('10.500000', 'XXX', {})).toBe('10.5');
  });

  it('пустую и невалидную строку возвращает как есть', () => {
    expect(formatMoneyAmount('', 'RUB', { RUB: 2 })).toBe('');
    expect(formatMoneyAmount('  ', 'RUB', { RUB: 2 })).toBe('');
    expect(formatMoneyAmount('abc', 'RUB', { RUB: 2 })).toBe('abc');
  });
});
