import { describe, expect, it } from 'vitest';

import type { CardSource } from '../../../api/cards';
import {
  extractRowNumber,
  getRouteBadgeMeta,
  isImagePreview,
  isPdfPreview,
  toDownloadUrl,
  toStructuredDataUrl,
} from './cardSourcesHelpers';

describe('cardSourcesHelpers', () => {
  it('maps extraction routes to badge metadata', () => {
    expect(getRouteBadgeMeta('DETERMINISTIC')).toBeNull();
    expect(getRouteBadgeMeta('OCR_LAYOUT')?.labelKey).toBe('extractionRouteOcr');
    expect(getRouteBadgeMeta('LLM')?.labelKey).toBe('extractionRouteLlm');
  });

  it('detects preview modes from source metadata', () => {
    const pdfSource = { mime_type: 'application/pdf', source_format: 'PDF' } as CardSource;
    expect(isPdfPreview(pdfSource)).toBe(true);
    expect(isImagePreview(pdfSource, '/preview')).toBe(false);
    expect(isImagePreview(pdfSource, '/preview?page=2')).toBe(true);
  });

  it('builds download and structured preview URLs', () => {
    expect(toDownloadUrl('/files/doc.pdf?token=1')).toBe('/files/doc.pdf?download=true');
    expect(toStructuredDataUrl('/api/preview?x=1', 'Sheet1', 5)).toBe(
      '/api/preview-data?sheet=Sheet1&row=5',
    );
    expect(extractRowNumber('loc row=12')).toBe(12);
  });
});
