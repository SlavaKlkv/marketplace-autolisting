import { fireEvent, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { renderWithProviders } from '../../../test-utils';
import { CardSourcePreviewModal } from './CardSourcePreviewModal';
import type { PreviewTarget, StructuredPreviewData } from './cardSourcesHelpers';

const docxPreview: PreviewTarget = {
  title: 'shoes.docx',
  url: '/api/v1/cards/c1/sources/doc-1/preview',
  downloadUrl: '/api/v1/cards/c1/sources/doc-1/preview?download=true',
  mode: 'structured',
  sheetName: null,
  rowNumber: null,
};

const docxData: StructuredPreviewData = {
  kind: 'document',
  filename: 'shoes.docx',
  source_format: 'DOCX',
  download_url: '/api/v1/cards/c1/sources/doc-1/preview?download=true',
  media_url: '/api/v1/cards/c1/sources/doc-1/preview',
  sheets: [],
  active_sheet: null,
  headers: [],
  rows: [],
  total_rows: 0,
  highlight_row: null,
  lines: [],
  total_lines: 0,
  sections: [
    {
      title: null,
      paragraphs: ['Артикул: T-001'],
      tables: [],
      blocks: [
        { kind: 'paragraph', text: 'Артикул: T-001' },
        { kind: 'image', image_index: 0 },
      ],
    },
  ],
  images: ['/api/v1/cards/c1/sources/doc-1/images/0'],
  truncated: false,
};

describe('CardSourcePreviewModal', () => {
  it('показывает картинки документа между абзацами', () => {
    renderWithProviders(
      <CardSourcePreviewModal
        preview={docxPreview}
        onClose={vi.fn()}
        previewExpired={false}
        previewFailed={false}
        structuredLoading={false}
        structuredData={docxData}
        onPreviewImageError={vi.fn()}
        onSheetChange={vi.fn()}
      />,
    );

    expect(screen.getByText('Артикул: T-001')).toBeInTheDocument();
    const image = screen.getByAltText('Изображение 1 из документа shoes.docx');
    expect(image).toHaveAttribute('src', '/api/v1/cards/c1/sources/doc-1/images/0');
  });

  it('заменяет упавшую картинку заглушкой', () => {
    renderWithProviders(
      <CardSourcePreviewModal
        preview={docxPreview}
        onClose={vi.fn()}
        previewExpired={false}
        previewFailed={false}
        structuredLoading={false}
        structuredData={docxData}
        onPreviewImageError={vi.fn()}
        onSheetChange={vi.fn()}
      />,
    );

    fireEvent.error(screen.getByAltText('Изображение 1 из документа shoes.docx'));
    expect(screen.getByText('Изображение недоступно')).toBeInTheDocument();
  });
});
