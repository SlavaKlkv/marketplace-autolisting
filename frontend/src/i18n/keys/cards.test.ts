import { describe, expect, it } from 'vitest';

import { cardKeys } from './cards';

describe('cardKeys barrel', () => {
  it('includes representative keys from each domain', () => {
    expect(cardKeys.cardsListLabel.ru).toBeTruthy();
    expect(cardKeys.cardSourcePreviewHint.ru).toBeTruthy();
    expect(cardKeys.mediaHeading.ru).toBeTruthy();
    expect(cardKeys.cardVersionsHeading.ru).toBeTruthy();
    expect(cardKeys.bulkEdit.ru).toBeTruthy();
  });
});
