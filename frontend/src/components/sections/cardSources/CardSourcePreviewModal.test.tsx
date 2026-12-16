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

describe('CardSourcePreviewModal PDF', () => {
  const pdfPreview: PreviewTarget = {
    title: 'QX-YC2025.pdf',
    url: '/api/v1/cards/c1/sources/doc-1/preview',
    downloadUrl: '/api/v1/cards/c1/sources/doc-1/preview?download=true',
    mode: 'pdf',
    sheetName: null,
    rowNumber: null,
  };

  it('на десктопе показывает PDF во встроенном iframe', () => {
    renderWithProviders(
      <CardSourcePreviewModal
        preview={pdfPreview}
        onClose={vi.fn()}
        previewExpired={false}
        previewFailed={false}
        structuredLoading={false}
        structuredData={null}
        onPreviewImageError={vi.fn()}
        onSheetChange={vi.fn()}
      />,
    );

    const iframe = document.querySelector('iframe');
    expect(iframe).toHaveAttribute('src', pdfPreview.url);
  });

  it('на мобильном даёт ссылки открыть в новой вкладке и скачать вместо iframe', () => {
    const originalMatchMedia = window.matchMedia;
    window.matchMedia = vi.fn().mockImplementation((query: string) => ({
      matches: query === '(max-width: 768px)',
      media: query,
      onchange: null,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }));

    try {
      renderWithProviders(
        <CardSourcePreviewModal
          preview={pdfPreview}
          onClose={vi.fn()}
          previewExpired={false}
          previewFailed={false}
          structuredLoading={false}
          structuredData={null}
          onPreviewImageError={vi.fn()}
          onSheetChange={vi.fn()}
        />,
      );

      expect(document.querySelector('iframe')).toBeNull();
      const openLink = screen.getByRole('link', { name: /Открыть PDF в новом окне/ });
      expect(openLink).toHaveAttribute('href', pdfPreview.url);
      expect(openLink).toHaveAttribute('target', '_blank');
    } finally {
      window.matchMedia = originalMatchMedia;
    }
  });
});
