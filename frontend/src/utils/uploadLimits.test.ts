import { describe, expect, it } from 'vitest';

import { formatLimitGiB, maxFileSizeBytes, maxTaskSizeBytes, totalFilesSize } from './uploadLimits';

const limits = {
  max_file_size_mib: 256,
  max_task_size_gib: 1,
  max_files_per_task: 20,
  max_pdf_pages: 500,
  multipart_threshold_mib: 20,
};

describe('uploadLimits', () => {
  it('переводит MiB/GiB лимитов в байты', () => {
    expect(maxFileSizeBytes(limits)).toBe(256 * 1024 * 1024);
    expect(maxTaskSizeBytes(limits)).toBe(1024 * 1024 * 1024);
  });

  it('суммирует размеры файлов и форматирует лимит в ГБ', () => {
    const a = new File(['aaa'], 'a.pdf');
    const b = new File(['bbbb'], 'b.pdf');
    expect(totalFilesSize([a, b])).toBe(a.size + b.size);
    expect(formatLimitGiB(1)).toBe('1 ГБ');
    expect(formatLimitGiB(1.5)).toBe('1.5 ГБ');
  });
});
