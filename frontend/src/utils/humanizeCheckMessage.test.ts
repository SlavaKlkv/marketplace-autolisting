import type { TFunction } from 'i18next';
import { describe, expect, it } from 'vitest';

import { humanizeCheckMessage } from './humanizeCheckMessage';

const t = ((key: string) => `[${key}]`) as unknown as TFunction;

describe('humanizeCheckMessage', () => {
  it('заменяет технические имена полей на локализованные подписи', () => {
    expect(humanizeCheckMessage('Поле "title" не заполнено', t)).toBe(
      'Поле «[factLabelTitle]» не заполнено',
    );
  });

  it('обрабатывает разные виды кавычек', () => {
    expect(humanizeCheckMessage("«price» и 'sku'", t)).toBe(
      '«[factLabelPrice]» и «[factLabelSku]»',
    );
  });

  it('оставляет незнакомые имена полей как есть', () => {
    expect(humanizeCheckMessage('Поле "unknown_field"', t)).toBe('Поле "unknown_field"');
  });
});
