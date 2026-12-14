import { describe, expect, it } from 'vitest';

import {
  formatFromFilename,
  isSupportedSourceFormat,
  resolveSourceContentType,
  sourceFormatsAcceptAttribute,
} from './sourceFormats';

describe('sourceFormats', () => {
  it('нормализует расширения и проверяет allowlist', () => {
    expect(formatFromFilename('a.JPG')).toBe('JPEG');
    expect(formatFromFilename('x.svg')).toBeNull();
    expect(
      isSupportedSourceFormat(new File(['x'], 'a.pdf', { type: 'application/pdf' }), ['PDF']),
    ).toBe(true);
    expect(
      isSupportedSourceFormat(new File(['x'], 'a.svg', { type: 'image/svg+xml' }), ['PDF']),
    ).toBe(false);
  });

  it('подставляет MIME по расширению, если браузер не заполняет type', () => {
    expect(resolveSourceContentType(new File(['hi'], 'notes.txt'))).toBe('text/plain');
    expect(resolveSourceContentType(new File(['a,b'], 'p.csv'))).toBe('text/csv');
    expect(resolveSourceContentType(new File(['x'], 'a.pdf', { type: 'application/pdf' }))).toBe(
      'application/pdf',
    );
  });

  it('собирает accept для file input', () => {
    const accept = sourceFormatsAcceptAttribute(['PDF', 'JPEG', 'TXT']);
    expect(accept).toContain('application/pdf');
    expect(accept).toContain('image/jpeg');
    expect(accept).toContain('.jpg');
    expect(accept).toContain('text/plain');
    expect(accept).toContain('.txt');
  });
});
