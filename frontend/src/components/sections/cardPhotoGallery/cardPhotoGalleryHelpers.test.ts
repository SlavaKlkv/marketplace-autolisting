import { describe, expect, it } from 'vitest';

import type { CardMedia } from '../../../api/client';
import { isSupportedPhoto, orderMedia, resolveDefaultMediaId } from './cardPhotoGalleryHelpers';

describe('cardPhotoGalleryHelpers', () => {
  it('orders primary media first', () => {
    const media = [
      { id: 'b', is_primary: false } as CardMedia,
      { id: 'a', is_primary: true } as CardMedia,
    ];
    expect(orderMedia(media).map((item) => item.id)).toEqual(['a', 'b']);
  });

  it('falls back to first ordered item when primary is excluded', () => {
    const media = [
      { id: 'x', is_primary: true, is_excluded: true } as CardMedia,
      { id: 'y', is_primary: false, is_excluded: false } as CardMedia,
    ];
    expect(resolveDefaultMediaId(media)).toBe('x');
  });

  it('accepts supported photo files', () => {
    expect(isSupportedPhoto(new File([''], 'a.JPG', { type: '' }))).toBe(true);
    expect(isSupportedPhoto(new File([''], 'a.exe', { type: '' }))).toBe(false);
  });
});
