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
  it('рендерит dropzone, форматы/лимиты и отключает отправку без файлов', () => {
    const onInstructionsChange = vi.fn();

    renderWithProviders(
      <MiniAppUploadSection
        formats={['PDF', 'CSV']}
        limits={limits}
        files={[]}
        onFilesChange={vi.fn()}
        instructions=""
        onInstructionsChange={onInstructionsChange}
        busy={false}
        onSubmit={vi.fn()}
        recentUploads={[]}
        onOpenRecent={vi.fn()}
        jobInput=""
        onJobInputChange={vi.fn()}
        onLoadJob={vi.fn()}
      />,
    );

    expect(screen.getByText(/PDF, CSV/)).toBeInTheDocument();
    expect(screen.getByText(/100/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Создать карточки' })).toBeDisabled();

    fireEvent.click(screen.getByText('Добавить пожелания к карточкам (необязательно)'));
    fireEvent.change(screen.getByLabelText('Пожелания к карточкам'), {
      target: { value: 'без OCR' },
    });
    expect(onInstructionsChange).toHaveBeenCalledWith('без OCR');
  });

  it('показывает выбранные файлы списком, позволяет убрать и отправить', () => {
    const onFilesChange = vi.fn();
    const onSubmit = vi.fn();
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
        onSubmit={onSubmit}
        recentUploads={[
          {
            jobId: 'job-99',
            label: 'old-catalog.pdf',
            fileCount: 1,
            createdAt: '2026-12-09T10:00:00Z',
          },
        ]}
        onOpenRecent={vi.fn()}
        jobInput=""
        onJobInputChange={vi.fn()}
        onLoadJob={vi.fn()}
      />,
    );

    expect(screen.getByText('catalog-a.pdf')).toBeInTheDocument();
    expect(screen.getByText('catalog-b.pdf')).toBeInTheDocument();
    expect(screen.getByText('1 B')).toBeInTheDocument();
    expect(screen.getByText('2 B')).toBeInTheDocument();
    expect(screen.getByText('old-catalog.pdf')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Убрать файл catalog-a.pdf' }));
    expect(onFilesChange).toHaveBeenCalledWith([files[1]]);

    fireEvent.click(screen.getByRole('button', { name: 'Очистить список' }));
    expect(onFilesChange).toHaveBeenCalledWith([]);

    fireEvent.click(screen.getByRole('button', { name: 'Создать карточки' }));
    expect(onSubmit).toHaveBeenCalledOnce();
  });
});
