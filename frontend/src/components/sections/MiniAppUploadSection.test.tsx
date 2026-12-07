import { fireEvent, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { renderWithProviders } from '../../test-utils';
import { MiniAppUploadSection } from './MiniAppUploadSection';

describe('MiniAppUploadSection', () => {
  it('рендерит форматы/лимиты и вызывает колбэки', () => {
    const onFilesChange = vi.fn();
    const onInstructionsChange = vi.fn();
    const onSubmit = vi.fn();

    renderWithProviders(
      <MiniAppUploadSection
        formats={['PDF', 'CSV']}
        limits={{
          max_file_size_mib: 100,
          max_task_size_gib: 1,
          max_files_per_task: 10,
          max_pdf_pages: 200,
          multipart_threshold_mib: 50,
        }}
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

    fireEvent.change(screen.getByLabelText('Дополнительные инструкции'), {
      target: { value: 'без OCR' },
    });
    expect(onInstructionsChange).toHaveBeenCalledWith('без OCR');

    fireEvent.click(screen.getByRole('button', { name: 'Отправить файлы' }));
    expect(onSubmit).toHaveBeenCalledOnce();
  });
});
