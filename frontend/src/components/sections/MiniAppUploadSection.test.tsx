import { fireEvent, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { renderWithProviders } from '../../test-utils';
import { MiniAppUploadSection } from './MiniAppUploadSection';

const limits = {
  max_file_size_mib: 100,
  max_task_size_gib: 1,
  max_files_per_task: 10,
  max_pdf_pages: 200,
  multipart_threshold_mib: 50,
};

describe('MiniAppUploadSection', () => {
  it('рендерит форматы/лимиты и вызывает колбэки', () => {
    const onFilesChange = vi.fn();
    const onInstructionsChange = vi.fn();
    const onSubmit = vi.fn();

    renderWithProviders(
      <MiniAppUploadSection
        formats={['PDF', 'CSV']}
        limits={limits}
        files={[]}
        onFilesChange={onFilesChange}
        instructions=""
        onInstructionsChange={onInstructionsChange}
        busy={false}
        onSubmit={onSubmit}
      />,
    );

    expect(screen.getByText('PDF')).toBeInTheDocument();
    expect(screen.getByText('CSV')).toBeInTheDocument();
    expect(screen.getByText(/100/)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('Пояснения к обработке'), {
      target: { value: 'без OCR' },
    });
    expect(onInstructionsChange).toHaveBeenCalledWith('без OCR');

    fireEvent.click(screen.getByRole('button', { name: 'Отправить файлы' }));
    expect(onSubmit).toHaveBeenCalledOnce();
  });

  it('показывает выбранные файлы списком и позволяет убрать один', () => {
    const onFilesChange = vi.fn();
    const files = [
      new File(['a'], 'catalog-a.pdf', { type: 'application/pdf' }),
      new File(['bb'], 'catalog-b.pdf', { type: 'application/pdf' }),
    ];

    renderWithProviders(
      <MiniAppUploadSection
        formats={['PDF']}
        limits={limits}
        files={files}
        onFilesChange={onFilesChange}
        instructions=""
        onInstructionsChange={vi.fn()}
        busy={false}
        onSubmit={vi.fn()}
      />,
    );

    expect(screen.getByText('catalog-a.pdf')).toBeInTheDocument();
    expect(screen.getByText('catalog-b.pdf')).toBeInTheDocument();
    expect(screen.getByText('1 B')).toBeInTheDocument();
    expect(screen.getByText('2 B')).toBeInTheDocument();
    expect(screen.getByLabelText('Файлы каталога')).toBeInTheDocument();
    expect(screen.getByText('Добавить ещё файлы')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Убрать файл catalog-a.pdf' }));
    expect(onFilesChange).toHaveBeenCalledWith([files[1]]);

    fireEvent.click(screen.getByRole('button', { name: 'Очистить список' }));
    expect(onFilesChange).toHaveBeenCalledWith([]);
  });
});
