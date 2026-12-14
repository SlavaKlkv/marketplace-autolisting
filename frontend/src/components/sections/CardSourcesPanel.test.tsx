import { fireEvent, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import type { CardSource } from '../../api/cards';
import { renderWithProviders } from '../../test-utils';
import { CardSourcesPanel } from './CardSourcesPanel';

const sampleSources: CardSource[] = [
  {
    document_id: 'doc-1',
    filename: 'qixin_2025.pdf',
    source_format: 'PDF',
    mime_type: 'application/pdf',
    extraction_routes: ['LLM'],
    total_pages: 12,
    locations: [
      {
        locator: 'page=4',
        page_number: 4,
        sheet_name: null,
        preview_url: '/api/v1/cards/c1/sources/doc-1/preview?page=4',
      },
    ],
    preview_url: '/api/v1/cards/c1/sources/doc-1/preview',
    can_preview: true,
  },
  {
    document_id: 'doc-2',
    filename: 'price_list.xlsx',
    source_format: 'XLSX',
    mime_type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    extraction_routes: ['DETERMINISTIC'],
    total_pages: 0,
    locations: [
      {
        locator: 'sheet=Цены!row=10',
        page_number: null,
        sheet_name: 'Цены',
        preview_url: null,
      },
    ],
    preview_url: null,
    file_url: '/api/v1/cards/c1/sources/doc-2/preview',
    can_preview: false,
  },
];

describe('CardSourcesPanel', () => {
  it('свёрнут по умолчанию, раскрывается по клику и открывает модалку предпросмотра', async () => {
    renderWithProviders(<CardSourcesPanel sources={sampleSources} />);

    const toggle = screen.getByRole('button', { name: /Источники \(2\)/ });
    expect(toggle).toHaveAttribute('aria-expanded', 'false');

    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute('aria-expanded', 'true');

    expect(screen.getByText('qixin_2025.pdf')).toBeInTheDocument();
    const xlsxLink = screen.getByRole('link', { name: /price_list\.xlsx/ });
    expect(xlsxLink).toHaveAttribute(
      'href',
      '/api/v1/cards/c1/sources/doc-2/preview?download=true',
    );
    expect(screen.getByText('стр. 4')).toBeInTheDocument();
    expect(screen.getByText('лист «Цены»')).toBeInTheDocument();
    expect(screen.getByText('Распознано ИИ')).toBeInTheDocument();
    expect(screen.queryByText('Извлечено напрямую')).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'стр. 4' }));
    expect(await screen.findByText('qixin_2025.pdf · стр. 4')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Скачать оригинал/ })).toHaveAttribute(
      'href',
      '/api/v1/cards/c1/sources/doc-1/preview?download=true',
    );
  });

  it('не рендерится при пустом списке источников', () => {
    renderWithProviders(<CardSourcesPanel sources={[]} />);
    expect(screen.queryByText(/Источник/)).not.toBeInTheDocument();
  });
});
