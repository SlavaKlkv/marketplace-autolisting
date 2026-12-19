import { fireEvent, screen, within } from '@testing-library/react';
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
    expect(
      screen.getByText(
        'Лимиты: до 100 МБ на файл · до 200 стр для PDF · до 1 ГБ и 10 файлов на загрузку',
      ),
    ).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Создать карточки' })).toBeDisabled();

    fireEvent.click(screen.getByText('Добавить пожелания к карточкам (необязательно)'));
    fireEvent.change(screen.getByLabelText('Пожелания к карточкам'), {
      target: { value: 'без OCR' },
    });
    expect(onInstructionsChange).toHaveBeenCalledWith('без OCR');
  });

  it('сворачивает dropzone в компактную полосу с файлами и разворачивает обратно без них', () => {
    const onFilesChange = vi.fn();
    const files = [new File(['a'], 'laptop.docx', { type: 'application/msword' })];
    const baseProps = {
      formats: ['DOCX'],
      limits,
      onFilesChange,
      instructions: '',
      onInstructionsChange: vi.fn(),
      busy: false,
      onSubmit: vi.fn(),
      recentUploads: [],
      onOpenRecent: vi.fn(),
      jobInput: '',
      onJobInputChange: vi.fn(),
      onLoadJob: vi.fn(),
    };

    const { rerender } = renderWithProviders(<MiniAppUploadSection {...baseProps} files={[]} />);

    const expanded = screen
      .getByText('Перетащите каталог или прайс-лист сюда')
      .closest('[role="button"]');
    expect(expanded).toHaveAttribute('data-compact', 'false');
    expect(screen.getByText('или нажмите, чтобы выбрать файлы с устройства')).toBeInTheDocument();
    expect(screen.queryByText('Добавить ещё файлы')).not.toBeInTheDocument();

    rerender(<MiniAppUploadSection {...baseProps} files={files} />);

    const compact = screen.getByText('Добавить ещё файлы').closest('[role="button"]');
    expect(compact).toHaveAttribute('data-compact', 'true');
    expect(screen.queryByText('Перетащите каталог или прайс-лист сюда')).not.toBeInTheDocument();
    expect(
      screen.queryByText('или нажмите, чтобы выбрать файлы с устройства'),
    ).not.toBeInTheDocument();

    // Клик по компактной полосе открывает выбор файлов — важно, чтобы полоса осталась активной.
    fireEvent.click(compact!);
    expect(compact).toBeInTheDocument();

    rerender(<MiniAppUploadSection {...baseProps} files={[]} />);
    const expandedAgain = screen
      .getByText('Перетащите каталог или прайс-лист сюда')
      .closest('[role="button"]');
    expect(expandedAgain).toHaveAttribute('data-compact', 'false');
    expect(screen.queryByText('Добавить ещё файлы')).not.toBeInTheDocument();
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

  it('сразу отклоняет неподдерживаемые файлы из выбора, сохраняя подходящие', () => {
    const onFilesChange = vi.fn();
    const pdf = new File(['pdf'], 'catalog.pdf', { type: 'application/pdf' });
    const svg = new File(['svg'], 'unsupported-sample.svg', { type: 'image/svg+xml' });
    const json = new File(['{}'], 'unsupported-sample.json', { type: 'application/json' });
    const props = {
      formats: ['PDF', 'JPEG'],
      limits,
      files: [] as File[],
      onFilesChange,
      instructions: '',
      onInstructionsChange: vi.fn(),
      busy: false,
      onSubmit: vi.fn(),
      recentUploads: [],
      onOpenRecent: vi.fn(),
      jobInput: '',
      onJobInputChange: vi.fn(),
      onLoadJob: vi.fn(),
    };
    const { rerender } = renderWithProviders(<MiniAppUploadSection {...props} />);

    fireEvent.change(screen.getByLabelText('Каталог или прайс-лист'), {
      target: { files: [svg, pdf, json] },
    });

    expect(onFilesChange).toHaveBeenCalledWith([pdf]);
    expect(screen.getByRole('alert')).toHaveTextContent('unsupported-sample.svg');
    expect(screen.getByRole('alert')).toHaveTextContent('unsupported-sample.json');
    rerender(<MiniAppUploadSection {...props} files={[pdf]} />);
    expect(screen.getByRole('button', { name: 'Создать карточки' })).toBeEnabled();
  });

  it('при выборе файла сверх лимита на файл не добавляет его и по клику показывает уведомление', () => {
    const onFilesChange = vi.fn();
    const smallLimit = { ...limits, max_file_size_mib: 1 };
    const big = new File(['x'.repeat(2 * 1024 * 1024)], 'too-big.pdf', { type: 'application/pdf' });
    renderWithProviders(
      <MiniAppUploadSection
        formats={['PDF']}
        limits={smallLimit}
        files={[]}
        onFilesChange={onFilesChange}
        instructions=""
        onInstructionsChange={vi.fn()}
        busy={false}
        onSubmit={vi.fn()}
        recentUploads={[]}
        onOpenRecent={vi.fn()}
        jobInput=""
        onJobInputChange={vi.fn()}
        onLoadJob={vi.fn()}
      />,
    );

    fireEvent.change(screen.getByLabelText('Каталог или прайс-лист'), {
      target: { files: [big] },
    });

    expect(onFilesChange).not.toHaveBeenCalled();
    const alert = screen.getByRole('alert');
    expect(alert).toHaveTextContent('too-big.pdf');
    expect(alert).toHaveTextContent(/превышен лимит 1 МБ на файл/);

    // Клик по имени файла в уведомлении показывает сообщение про лимит без упоминания бота.
    fireEvent.click(within(alert).getByRole('button', { name: 'too-big.pdf' }));
    expect(screen.getByRole('alert')).toHaveTextContent(/больше лимита 1 МБ/);
    expect(screen.getByRole('alert')).not.toHaveTextContent(/бот|Mini App/);
  });

  it('не добавляет файл сверх лимита на файл и показывает уведомление по клику на его имя', () => {
    const onFilesChange = vi.fn();
    const maxOneMegabyte = { ...limits, max_file_size_mib: 1 };
    const tooBig = new File(['x'.repeat(2 * 1024 * 1024)], 'too-big.pdf', {
      type: 'application/pdf',
    });
    renderWithProviders(
      <MiniAppUploadSection
        formats={['PDF']}
        limits={maxOneMegabyte}
        files={[]}
        onFilesChange={onFilesChange}
        instructions=""
        onInstructionsChange={vi.fn()}
        busy={false}
        onSubmit={vi.fn()}
        recentUploads={[]}
        onOpenRecent={vi.fn()}
        jobInput=""
        onJobInputChange={vi.fn()}
        onLoadJob={vi.fn()}
      />,
    );

    fireEvent.change(screen.getByLabelText('Каталог или прайс-лист'), {
      target: { files: [tooBig] },
    });
    expect(onFilesChange).not.toHaveBeenCalled();

    // Повторный клик по имени в уведомлении заново показывает сообщение про лимит.
    fireEvent.click(screen.getByRole('button', { name: 'too-big.pdf' }));
    expect(screen.getByRole('alert')).toHaveTextContent(/больше лимита 1 МБ/);
    expect(screen.getByRole('alert')).not.toHaveTextContent(/бот|Mini App/);
  });

  it('файл, не влезающий в суммарный лимит задачи, не добавляется и объясняет общий лимит', () => {
    const onFilesChange = vi.fn();
    const oneGigabyteTask = { ...limits, max_task_size_gib: 1, max_file_size_mib: 1024 };
    const first = new File(['x'], 'first.pdf', { type: 'application/pdf' });
    Object.defineProperty(first, 'size', { value: 600 * 1024 * 1024 });
    const second = new File(['y'], 'second.pdf', { type: 'application/pdf' });
    Object.defineProperty(second, 'size', { value: 600 * 1024 * 1024 });

    renderWithProviders(
      <MiniAppUploadSection
        formats={['PDF']}
        limits={oneGigabyteTask}
        files={[]}
        onFilesChange={onFilesChange}
        instructions=""
        onInstructionsChange={vi.fn()}
        busy={false}
        onSubmit={vi.fn()}
        recentUploads={[]}
        onOpenRecent={vi.fn()}
        jobInput=""
        onJobInputChange={vi.fn()}
        onLoadJob={vi.fn()}
      />,
    );

    fireEvent.change(screen.getByLabelText('Каталог или прайс-лист'), {
      target: { files: [first, second] },
    });
    // Первый файл влезает, второй — нет.
    expect(onFilesChange).toHaveBeenCalledWith([first]);
    expect(screen.getByRole('alert')).toHaveTextContent(/превышен общий лимит загрузки 1 ГБ/);
    expect(screen.getByRole('alert')).not.toHaveTextContent(/бот|Mini App/);
    expect(screen.getByRole('button', { name: 'second.pdf' })).toBeInTheDocument();
  });

  it('в клиенте Telegram сообщение о лимите по-прежнему объясняет лимит бота и Mini App', () => {
    const onFilesChange = vi.fn();
    const maxOneMegabyte = { ...limits, max_file_size_mib: 1 };
    const tooBig = new File(['x'.repeat(2 * 1024 * 1024)], 'too-big.pdf', {
      type: 'application/pdf',
    });
    (window as unknown as { Telegram?: unknown }).Telegram = {
      WebApp: {
        initData: 'query_id=1',
        initDataUnsafe: { user: { language_code: 'ru' } },
        platform: 'weba',
      },
    };
    try {
      renderWithProviders(
        <MiniAppUploadSection
          formats={['PDF']}
          limits={maxOneMegabyte}
          files={[]}
          onFilesChange={onFilesChange}
          instructions=""
          onInstructionsChange={vi.fn()}
          busy={false}
          onSubmit={vi.fn()}
          recentUploads={[]}
          onOpenRecent={vi.fn()}
          jobInput=""
          onJobInputChange={vi.fn()}
          onLoadJob={vi.fn()}
        />,
      );

      fireEvent.change(screen.getByLabelText('Каталог или прайс-лист'), {
        target: { files: [tooBig] },
      });
      expect(screen.getByRole('alert')).toHaveTextContent(/бот не принимает файлы больше 1 МБ/);

      fireEvent.click(screen.getByRole('button', { name: 'too-big.pdf' }));
      expect(screen.getByRole('alert')).toHaveTextContent(/больше лимита бота 1 МБ/);
      expect(screen.getByRole('alert')).toHaveTextContent(
        /Такой файл можно загрузить только через Mini App/,
      );
    } finally {
      Reflect.deleteProperty(window, 'Telegram');
      document.documentElement.removeAttribute('data-tg-webapp');
      document.documentElement.removeAttribute('data-tg-fullscreen');
    }
  });

  it('не добавляет дубликаты по имени и размеру и показывает предупреждение', () => {
    const onFilesChange = vi.fn();
    const existing = new File(['same'], 'rbfgbvsrg.webp', { type: 'image/webp' });
    const duplicate = new File(['same'], 'rbfgbvsrg.webp', { type: 'image/webp' });
    const fresh = new File(['other'], 'oppo-k1-photo-01.jpg', { type: 'image/jpeg' });
    const props = {
      formats: ['WEBP', 'JPEG'],
      limits,
      files: [existing] as File[],
      onFilesChange,
      instructions: '',
      onInstructionsChange: vi.fn(),
      busy: false,
      onSubmit: vi.fn(),
      recentUploads: [],
      onOpenRecent: vi.fn(),
      jobInput: '',
      onJobInputChange: vi.fn(),
      onLoadJob: vi.fn(),
    };
    renderWithProviders(<MiniAppUploadSection {...props} />);

    fireEvent.change(screen.getByLabelText('Каталог или прайс-лист'), {
      target: { files: [duplicate, fresh] },
    });

    expect(onFilesChange).toHaveBeenCalledWith([existing, fresh]);
    expect(screen.getByRole('status')).toHaveTextContent('rbfgbvsrg.webp');
    expect(screen.getByRole('status')).toHaveTextContent(
      'Эти файлы уже в списке — повторно не добавлены',
    );
    expect(screen.getByRole('status')).not.toHaveTextContent(
      'Одинаковые файлы (имя и размер) добавляются только один раз.',
    );
  });

  it('считает дублем то же имя без учёта регистра и не даёт гонке stale props', () => {
    const onFilesChange = vi.fn();
    const first = new File(['a'], 'Photo.JPG', { type: 'image/jpeg' });
    renderWithProviders(
      <MiniAppUploadSection
        formats={['JPEG']}
        limits={limits}
        files={[]}
        onFilesChange={onFilesChange}
        instructions=""
        onInstructionsChange={vi.fn()}
        busy={false}
        onSubmit={vi.fn()}
        recentUploads={[]}
        onOpenRecent={vi.fn()}
        jobInput=""
        onJobInputChange={vi.fn()}
        onLoadJob={vi.fn()}
      />,
    );

    const input = screen.getByLabelText('Каталог или прайс-лист');
    fireEvent.change(input, { target: { files: [first] } });
    expect(onFilesChange).toHaveBeenCalledWith([first]);

    // Второй вызов до rerender с обновлённым props.files — ref уже знает первый файл.
    const again = new File(['a'], 'photo.jpg', { type: 'image/jpeg' });
    fireEvent.change(input, { target: { files: [again] } });
    expect(onFilesChange).toHaveBeenCalledTimes(1);
    expect(screen.getByRole('status')).toHaveTextContent('photo.jpg');
  });

  it('внутри одной порции оставляет только первый файл-дубликат', () => {
    const onFilesChange = vi.fn();
    const first = new File(['same'], 'dup.webp', { type: 'image/webp' });
    const second = new File(['same'], 'dup.webp', { type: 'image/webp' });
    renderWithProviders(
      <MiniAppUploadSection
        formats={['WEBP']}
        limits={limits}
        files={[]}
        onFilesChange={onFilesChange}
        instructions=""
        onInstructionsChange={vi.fn()}
        busy={false}
        onSubmit={vi.fn()}
        recentUploads={[]}
        onOpenRecent={vi.fn()}
        jobInput=""
        onJobInputChange={vi.fn()}
        onLoadJob={vi.fn()}
      />,
    );

    fireEvent.drop(
      screen.getByText('Перетащите каталог или прайс-лист сюда').closest('[role="button"]')!,
      {
        dataTransfer: { files: [first, second] },
      },
    );

    expect(onFilesChange).toHaveBeenCalledWith([first]);
    expect(screen.getByRole('status')).toHaveTextContent('dup.webp');
  });

  it('при перетаскивании добавляет только поддерживаемые форматы и не блокирует отправку', () => {
    const onFilesChange = vi.fn();
    const jpeg = new File(['image'], 'photo.JPG', { type: 'image/jpeg' });
    const svg = new File(['svg'], 'diagram.svg', { type: 'image/svg+xml' });
    renderWithProviders(
      <MiniAppUploadSection
        formats={['JPEG']}
        limits={limits}
        files={[]}
        onFilesChange={onFilesChange}
        instructions=""
        onInstructionsChange={vi.fn()}
        busy={false}
        onSubmit={vi.fn()}
        recentUploads={[]}
        onOpenRecent={vi.fn()}
        jobInput=""
        onJobInputChange={vi.fn()}
        onLoadJob={vi.fn()}
      />,
    );

    fireEvent.drop(
      screen.getByText('Перетащите каталог или прайс-лист сюда').closest('[role="button"]')!,
      {
        dataTransfer: { files: [svg, jpeg] },
      },
    );

    expect(onFilesChange).toHaveBeenCalledWith([jpeg]);
    expect(screen.getByRole('alert')).toHaveTextContent('diagram.svg');
  });

  it('пагинирует выбранные файлы и недавние загрузки по 5 элементов, удаляя файл по абсолютному индексу', () => {
    const onFilesChange = vi.fn();
    const files = Array.from({ length: 7 }, (_, idx) => {
      return new File(['x'], `file-${idx + 1}.pdf`, { type: 'application/pdf' });
    });
    const recentUploads = Array.from({ length: 6 }, (_, idx) => ({
      jobId: `job-${idx + 1}`,
      label: `recent-${idx + 1}.pdf`,
      fileCount: 1,
      createdAt: '2026-12-09T10:00:00Z',
    }));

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
        recentUploads={recentUploads}
        onOpenRecent={vi.fn()}
        jobInput=""
        onJobInputChange={vi.fn()}
        onLoadJob={vi.fn()}
      />,
    );

    expect(screen.getAllByText(/^Показаны 1–5 из /)).toHaveLength(2);
    expect(screen.getByText('file-1.pdf')).toBeInTheDocument();
    expect(screen.queryByText('file-6.pdf')).not.toBeInTheDocument();
    fireEvent.click(
      within(screen.getByRole('navigation', { name: 'Каталог или прайс-лист' })).getByRole(
        'button',
        { name: 'Страница 2' },
      ),
    );
    expect(screen.getByText('file-6.pdf')).toBeInTheDocument();
    expect(screen.queryByText('file-1.pdf')).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Убрать файл file-6.pdf' }));
    expect(onFilesChange).toHaveBeenCalledWith(files.filter((_, idx) => idx !== 5));

    expect(screen.getByText('recent-1.pdf')).toBeInTheDocument();
    expect(screen.queryByText('recent-6.pdf')).not.toBeInTheDocument();
    fireEvent.click(
      within(screen.getByLabelText('Недавние загрузки')).getByRole('button', {
        name: 'Страница 2',
      }),
    );
    expect(screen.getByText('recent-6.pdf')).toBeInTheDocument();
    expect(screen.queryByText('recent-1.pdf')).not.toBeInTheDocument();
  });

  it('при загрузке файлов спиннер только на «Создать карточки», при открытии по коду — только на «Открыть»', () => {
    const files = [new File(['a'], 'catalog-a.pdf', { type: 'application/pdf' })];
    const { rerender } = renderWithProviders(
      <MiniAppUploadSection
        formats={['PDF']}
        limits={limits}
        files={files}
        onFilesChange={vi.fn()}
        instructions=""
        onInstructionsChange={vi.fn()}
        busy
        uploading
        onSubmit={vi.fn()}
        recentUploads={[]}
        onOpenRecent={vi.fn()}
        jobInput=""
        onJobInputChange={vi.fn()}
        onLoadJob={vi.fn()}
      />,
    );

    const uploadBtn = screen.getByRole('button', { name: 'Создать карточки' });
    expect(uploadBtn).toHaveAttribute('data-loading', 'true');
    expect(uploadBtn).toBeDisabled();

    rerender(
      <MiniAppUploadSection
        formats={['PDF']}
        limits={limits}
        files={files}
        onFilesChange={vi.fn()}
        instructions=""
        onInstructionsChange={vi.fn()}
        busy
        loadingJob
        onSubmit={vi.fn()}
        recentUploads={[]}
        onOpenRecent={vi.fn()}
        jobInput="job-1"
        onJobInputChange={vi.fn()}
        onLoadJob={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole('button', { name: 'Открыть по id загрузки' }));
    const openBtn = screen.getByRole('button', { name: 'Открыть' });
    expect(openBtn).toHaveAttribute('data-loading', 'true');
    expect(screen.getByRole('button', { name: 'Создать карточки' })).not.toHaveAttribute(
      'data-loading',
      'true',
    );
  });

  it('во время загрузки показывает «Отменить загрузку» и вызывает onCancelUpload', () => {
    const files = [new File(['a'], 'catalog-a.pdf', { type: 'application/pdf' })];
    const onCancelUpload = vi.fn();
    renderWithProviders(
      <MiniAppUploadSection
        formats={['PDF']}
        limits={limits}
        files={files}
        onFilesChange={vi.fn()}
        instructions=""
        onInstructionsChange={vi.fn()}
        busy
        uploading
        onSubmit={vi.fn()}
        onCancelUpload={onCancelUpload}
        recentUploads={[]}
        onOpenRecent={vi.fn()}
        jobInput=""
        onJobInputChange={vi.fn()}
        onLoadJob={vi.fn()}
      />,
    );

    const cancelBtn = screen.getByRole('button', { name: 'Отменить загрузку' });
    expect(cancelBtn).toBeEnabled();
    fireEvent.click(cancelBtn);
    expect(onCancelUpload).toHaveBeenCalledOnce();
  });

  it('без активной загрузки кнопки отмены нет', () => {
    const files = [new File(['a'], 'catalog-a.pdf', { type: 'application/pdf' })];
    renderWithProviders(
      <MiniAppUploadSection
        formats={['PDF']}
        limits={limits}
        files={files}
        onFilesChange={vi.fn()}
        instructions=""
        onInstructionsChange={vi.fn()}
        busy={false}
        onSubmit={vi.fn()}
        onCancelUpload={vi.fn()}
        recentUploads={[]}
        onOpenRecent={vi.fn()}
        jobInput=""
        onJobInputChange={vi.fn()}
        onLoadJob={vi.fn()}
      />,
    );

    expect(screen.queryByRole('button', { name: 'Отменить загрузку' })).not.toBeInTheDocument();
  });
});
