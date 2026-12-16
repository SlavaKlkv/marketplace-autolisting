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

  it('разбивает длинный список источников на страницы по 5 элементов', () => {
    const manySources: CardSource[] = Array.from({ length: 7 }, (_, index) => ({
      document_id: `doc-${index + 1}`,
      filename: `source_${index + 1}.pdf`,
      source_format: 'PDF',
      mime_type: 'application/pdf',
      extraction_routes: ['DETERMINISTIC'],
      total_pages: 1,
      locations: [],
      preview_url: null,
      file_url: `/api/v1/cards/c1/sources/doc-${index + 1}/preview`,
      can_preview: false,
    }));

    renderWithProviders(<CardSourcesPanel sources={manySources} />);
    fireEvent.click(screen.getByRole('button', { name: /Источники \(7\)/ }));

    expect(screen.getByText('source_1.pdf')).toBeInTheDocument();
    expect(screen.getByText('source_5.pdf')).toBeInTheDocument();
    expect(screen.queryByText('source_6.pdf')).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Страница 2' }));
    expect(screen.getByText('source_6.pdf')).toBeInTheDocument();
    expect(screen.getByText('source_7.pdf')).toBeInTheDocument();
    expect(screen.queryByText('source_1.pdf')).not.toBeInTheDocument();
  });

  it('сворачивает и разворачивает длинный список локаций у источника', () => {
    const sourceWithManyLocations: CardSource[] = [
      {
        document_id: 'doc-xlsx',
        filename: 'supplier_workbook_v0.5.xlsx',
        source_format: 'XLSX',
        mime_type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        extraction_routes: ['DETERMINISTIC'],
        total_pages: 0,
        locations: [
          {
            locator: 'cell=B2',
            page_number: null,
            sheet_name: 'Components:cell=B2',
            preview_url: null,
          },
          {
            locator: 'cell=B3',
            page_number: null,
            sheet_name: 'Components:cell=B3',
            preview_url: null,
          },
          {
            locator: 'cell=A10',
            page_number: null,
            sheet_name: 'Price List:cell=A10',
            preview_url: null,
          },
          {
            locator: 'cell=A11',
            page_number: null,
            sheet_name: 'Price List:cell=A11',
            preview_url: null,
          },
        ],
        preview_url: null,
        file_url: '/api/v1/cards/c1/sources/doc-xlsx/preview',
        can_preview: false,
      },
    ];

    renderWithProviders(<CardSourcesPanel sources={sourceWithManyLocations} />);
    fireEvent.click(screen.getByRole('button', { name: /Источник/ }));

    expect(screen.getByText('лист «Components:cell=B2»')).toBeInTheDocument();
    expect(screen.getByText('лист «Components:cell=B3»')).toBeInTheDocument();
    expect(screen.queryByText('лист «Price List:cell=A10»')).not.toBeInTheDocument();

    const expandButton = screen.getByRole('button', { name: 'Ещё 2' });
    expect(expandButton).toHaveAttribute('aria-expanded', 'false');
    fireEvent.click(expandButton);

    expect(screen.getByText('лист «Price List:cell=A10»')).toBeInTheDocument();
    expect(screen.getByText('лист «Price List:cell=A11»')).toBeInTheDocument();

    const collapseButton = screen.getByRole('button', { name: 'Свернуть' });
    expect(collapseButton).toHaveAttribute('aria-expanded', 'true');
    fireEvent.click(collapseButton);

    expect(screen.queryByText('лист «Price List:cell=A10»')).not.toBeInTheDocument();
  });
});
