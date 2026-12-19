import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { renderWithProviders } from '../../test-utils';
import { AdminAuthSection } from './AdminAuthSection';
import { AdminJobDetailSection } from './AdminJobDetailSection';
import { AdminJobsListSection } from './AdminJobsListSection';

describe('Admin sections', () => {
  it('AdminAuthSection передаёт актора', () => {
    const onActorChange = vi.fn();

    renderWithProviders(<AdminAuthSection actor="" onActorChange={onActorChange} />);

    expect(screen.queryByLabelText('Токен доступа')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Показать загрузки' })).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Оператор (опционально)'), {
      target: { value: 'ops' },
    });
    expect(onActorChange).toHaveBeenCalledWith('ops');
  });

  it('AdminJobsListSection показывает empty, открывает по ID и из карточки списка, сворачивает inline-детали', () => {
    const onRefresh = vi.fn();
    const onOpenJob = vi.fn();
    const onCloseJob = vi.fn();
    const onRestart = vi.fn();
    const { rerender } = renderWithProviders(
      <AdminJobsListSection
        jobs={[]}
        selectedJobId={null}
        detail={null}
        evidence={[]}
        prices={[]}
        busy={false}
        onRefresh={onRefresh}
        onOpenJob={onOpenJob}
        onCloseJob={onCloseJob}
        onRestart={onRestart}
      />,
    );
    expect(screen.getByText('Загрузок пока нет')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Показать загрузки' })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Обновить' }));
    expect(onRefresh).toHaveBeenCalledOnce();
    const jobIdInput = screen.getByLabelText('ID загрузки') as HTMLInputElement;
    expect(jobIdInput).toBeInTheDocument();
    fireEvent.change(jobIdInput, { target: { value: 'job-1' } });
    fireEvent.click(jobIdInput, { detail: 3 });
    expect(jobIdInput.selectionStart).toBe(0);
    expect(jobIdInput.selectionEnd).toBe('job-1'.length);
    fireEvent.click(screen.getByRole('button', { name: 'Открыть' }));
    expect(onOpenJob).toHaveBeenCalledWith('job-1');
    fireEvent.change(jobIdInput, { target: { value: '' } });

    const job9 = {
      id: 'job-9',
      workflow_status: 'READY_FOR_REVIEW',
      processing_outcome: 'COMPLETED',
      external_user_id: null,
      error_summary: 'Stage timed out',
      created_at: '2026-12-15T12:34:00Z',
      updated_at: null,
    };
    const expectedCreatedLabel = new Intl.DateTimeFormat('ru', {
      day: '2-digit',
      month: '2-digit',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    }).format(new Date(job9.created_at));

    rerender(
      <AdminJobsListSection
        jobs={[job9]}
        selectedJobId={null}
        detail={null}
        evidence={[]}
        prices={[]}
        busy={false}
        onOpenJob={onOpenJob}
        onCloseJob={onCloseJob}
        onRestart={onRestart}
      />,
    );
    const card = screen.getByRole('button', { name: /job-9/ });
    expect(within(card).getByText('Stage timed out')).toBeInTheDocument();
    expect(within(card).getByText('Готово к проверке')).toBeInTheDocument();
    expect(within(card).getByText(expectedCreatedLabel)).toBeInTheDocument();
    expect(screen.queryByText('COMPLETED')).not.toBeInTheDocument();
    // В карточках нет кнопки «Открыть» — только в верхнем поле ввода ID загрузки
    expect(screen.getAllByRole('button', { name: 'Открыть' })).toHaveLength(1);
    // Вся область карточки кликабельна, включая бейдж статуса и текст ошибки
    fireEvent.click(within(card).getByText('Готово к проверке'), { detail: 1 });
    expect(onOpenJob).toHaveBeenCalledTimes(2);
    expect(onOpenJob).toHaveBeenLastCalledWith('job-9');
    fireEvent.click(within(card).getByText('Stage timed out'), { detail: 1 });
    expect(onOpenJob).toHaveBeenCalledTimes(3);
    // Двойной и тройной клик по карточке не открывает детали (позволяет выделять текст)
    const jobCardButton = screen.getByRole('button', { name: /job-9/ });
    fireEvent.click(jobCardButton, { detail: 2 });
    fireEvent.click(jobCardButton, { detail: 3 });
    expect(onOpenJob).toHaveBeenCalledTimes(3);
    // Одиночный клик по ID загрузки также открывает детали
    fireEvent.click(jobCardButton, { detail: 1 });
    expect(onOpenJob).toHaveBeenCalledTimes(4);
    expect(onOpenJob).toHaveBeenLastCalledWith('job-9');
    expect(jobIdInput).toHaveValue('');

    rerender(
      <AdminJobsListSection
        jobs={[job9]}
        selectedJobId="job-9"
        detail={{
          job: job9,
          task_description: null,
          counts: { cards: 2 },
          ai_usage_calls: 1,
          stages: [],
          issues: [],
        }}
        evidence={[]}
        prices={[]}
        busy={false}
        onOpenJob={onOpenJob}
        onCloseJob={onCloseJob}
        onRestart={onRestart}
      />,
    );

    expect(screen.getByText('Детали загрузки')).toBeInTheDocument();
    expect(jobIdInput).toHaveValue('');
    fireEvent.click(screen.getByRole('button', { name: 'Свернуть' }));
    expect(onCloseJob).toHaveBeenCalledOnce();
    // Двойной и тройной клик при раскрытой карточке также не сворачивают её
    const expandedCardButton = screen.getByRole('button', { name: /job-9/ });
    fireEvent.click(expandedCardButton, { detail: 2 });
    fireEvent.click(expandedCardButton, { detail: 3 });
    expect(onCloseJob).toHaveBeenCalledOnce();
    expandedCardButton.focus();
    expect(expandedCardButton).toHaveFocus();
    fireEvent.click(expandedCardButton, { detail: 1 });
    expect(onCloseJob).toHaveBeenCalledTimes(2);
    expect(expandedCardButton).not.toHaveFocus();
  });

  it('AdminJobsListSection показывает серверную страницу и сообщает о смене страницы/размера', () => {
    const jobs = Array.from({ length: 10 }, (_, idx) => ({
      id: `job-${idx + 1}`,
      workflow_status: 'COMPLETED',
      processing_outcome: 'COMPLETED',
      external_user_id: null,
      error_summary: null,
      created_at: null,
      updated_at: null,
    }));
    const onPageChange = vi.fn();
    const onPageSizeChange = vi.fn();

    renderWithProviders(
      <AdminJobsListSection
        jobs={jobs}
        total={25}
        page={1}
        pageSize={10}
        selectedJobId={null}
        detail={null}
        evidence={[]}
        prices={[]}
        busy={false}
        onPageChange={onPageChange}
        onPageSizeChange={onPageSizeChange}
        onOpenJob={vi.fn()}
        onCloseJob={vi.fn()}
        onRestart={vi.fn()}
      />,
    );

    expect(screen.getByText('Показаны 1–10 из 25')).toBeInTheDocument();
    expect(screen.getByText('job-1')).toBeInTheDocument();
    expect(screen.queryByText('job-11')).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Страница 2' }));
    expect(onPageChange).toHaveBeenCalledWith(2);

    fireEvent.change(screen.getByRole('combobox', { name: 'Записей на странице' }), {
      target: { value: '20' },
    });
    expect(onPageSizeChange).toHaveBeenCalledWith(20);
  });

  it('AdminJobsListSection применяет фильтры, сортировку, реверс и архив', () => {
    const onFiltersChange = vi.fn();
    renderWithProviders(
      <AdminJobsListSection
        jobs={[]}
        selectedJobId={null}
        detail={null}
        evidence={[]}
        prices={[]}
        busy={false}
        onFiltersChange={onFiltersChange}
        onOpenJob={vi.fn()}
        onCloseJob={vi.fn()}
        onRestart={vi.fn()}
      />,
    );

    fireEvent.change(screen.getByLabelText('Статус'), { target: { value: 'FAILED' } });
    expect(onFiltersChange).toHaveBeenLastCalledWith({ workflow_status: 'FAILED' });

    // «Результат обработки» из UI убран: его значение дублировало статус.
    expect(screen.queryByLabelText('Результат обработки')).not.toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('Сортировка'), { target: { value: 'updated_at' } });
    expect(onFiltersChange).toHaveBeenLastCalledWith({ sort: 'updated_at' });

    fireEvent.click(screen.getByRole('button', { name: 'По убыванию' }));
    expect(onFiltersChange).toHaveBeenLastCalledWith({ order: 'asc' });

    fireEvent.click(screen.getByLabelText('Показывать архив'));
    expect(onFiltersChange).toHaveBeenLastCalledWith({ showArchived: true });
  });

  it('AdminJobsListSection: короткий список статусов без дублей и «Сбросить» фильтры', () => {
    const onFiltersChange = vi.fn();
    renderWithProviders(
      <AdminJobsListSection
        jobs={[]}
        selectedJobId={null}
        detail={null}
        evidence={[]}
        prices={[]}
        busy={false}
        filters={{
          workflow_status: '',
          processing_outcome: '',
          showArchived: false,
          sort: 'created_at',
          order: 'desc',
        }}
        onFiltersChange={onFiltersChange}
        onOpenJob={vi.fn()}
        onCloseJob={vi.fn()}
        onRestart={vi.fn()}
      />,
    );

    const select = screen.getByLabelText('Статус') as HTMLSelectElement;
    const labels = Array.from(select.options).map((option) => option.textContent ?? '');
    // Один список статусов без дублей, без длинного перечня стадий.
    expect(new Set(labels).size).toBe(labels.length);
    expect(labels).toEqual([
      'Все',
      'В работе',
      'Ждут решения',
      'Готово к проверке',
      'На проверке',
      'Одобрено',
      'Завершено',
      'Не удалось обработать',
      'Отменено',
    ]);
    // Этап — только для групп с уточнением: пока не выбран «В работе», он скрыт.
    expect(screen.queryByLabelText('Этап')).not.toBeInTheDocument();
    // В дефолтном состоянии сбрасывать нечего.
    expect(screen.getByRole('button', { name: 'Сбросить' })).toBeDisabled();

    const activeCodes =
      'DRAFT,AWAITING_UPLOAD,SCANNING,PROCESSING,RETRYING_FILES,MATCHING,WEB_ENRICHMENT,GENERATING_CARDS,EXPORTING';
    fireEvent.change(select, { target: { value: activeCodes } });
    expect(onFiltersChange).toHaveBeenLastCalledWith({ workflow_status: activeCodes });
  });

  it('AdminJobsListSection: «В работе» показывает вложенный этап, «Сбросить» сбрасывает фильтры и сортировку', () => {
    const onFiltersChange = vi.fn();
    const activeCodes =
      'DRAFT,AWAITING_UPLOAD,SCANNING,PROCESSING,RETRYING_FILES,MATCHING,WEB_ENRICHMENT,GENERATING_CARDS,EXPORTING';
    renderWithProviders(
      <AdminJobsListSection
        jobs={[]}
        selectedJobId={null}
        detail={null}
        evidence={[]}
        prices={[]}
        busy={false}
        filters={{
          workflow_status: activeCodes,
          processing_outcome: '',
          showArchived: true,
          sort: 'updated_at',
          order: 'asc',
        }}
        onFiltersChange={onFiltersChange}
        onOpenJob={vi.fn()}
        onCloseJob={vi.fn()}
        onRestart={vi.fn()}
      />,
    );

    const stage = screen.getByLabelText('Этап') as HTMLSelectElement;
    const stageLabels = Array.from(stage.options).map((option) => option.textContent ?? '');
    expect(stageLabels).toEqual([
      'Все этапы',
      'Ожидает загрузки',
      'Проверка файлов',
      'Идёт обработка',
      'Сопоставление товаров',
      'Обогащение из сети',
      'Создание карточек',
      'Экспорт',
    ]);

    const processing = Array.from(stage.options).find(
      (option) => option.textContent === 'Идёт обработка',
    );
    expect(processing?.value).toBe('PROCESSING,RETRYING_FILES');
    fireEvent.change(stage, { target: { value: processing?.value ?? '' } });
    expect(onFiltersChange).toHaveBeenLastCalledWith({
      workflow_status: 'PROCESSING,RETRYING_FILES',
    });

    // «Все этапы» возвращает весь набор кодов группы.
    fireEvent.change(stage, { target: { value: '' } });
    expect(onFiltersChange).toHaveBeenLastCalledWith({ workflow_status: activeCodes });

    fireEvent.click(screen.getByRole('button', { name: 'Сбросить' }));
    expect(onFiltersChange).toHaveBeenLastCalledWith({
      workflow_status: '',
      processing_outcome: '',
      showArchived: false,
      sort: 'created_at',
      order: 'desc',
    });
  });

  it('AdminJobsListSection показывает сортировку с заглавной буквы', () => {
    renderWithProviders(
      <AdminJobsListSection
        jobs={[]}
        selectedJobId={null}
        detail={null}
        evidence={[]}
        prices={[]}
        busy={false}
        onOpenJob={vi.fn()}
        onCloseJob={vi.fn()}
        onRestart={vi.fn()}
      />,
    );

    const sortSelect = screen.getByLabelText('Сортировка') as HTMLSelectElement;
    const labels = Array.from(sortSelect.options).map((option) => option.textContent ?? '');
    expect(labels).toContain('Дата создания');
    expect(labels).toContain('Дата обновления');
    expect(labels.every((label) => label[0] === label[0]?.toUpperCase())).toBe(true);
  });

  it('AdminJobsListSection помечает архивную загрузку и не даёт действий до разархивирования', () => {
    const archivedJob = {
      id: 'job-arch',
      workflow_status: 'DONE',
      processing_outcome: 'COMPLETED',
      external_user_id: null,
      error_summary: null,
      created_at: null,
      updated_at: null,
      archived_at: '2026-01-01T00:00:00Z',
    };
    const onRestore = vi.fn();
    const onOpenJob = vi.fn();
    renderWithProviders(
      <AdminJobsListSection
        jobs={[archivedJob]}
        total={1}
        selectedJobId="job-arch"
        detail={{
          job: archivedJob,
          task_description: null,
          counts: {},
          ai_usage_calls: 0,
          stages: [],
          issues: [],
        }}
        evidence={[]}
        prices={[]}
        busy={false}
        onRestore={onRestore}
        onOpenJob={onOpenJob}
        onCloseJob={vi.fn()}
        onRestart={vi.fn()}
      />,
    );

    expect(screen.getAllByText('Архив').length).toBeGreaterThan(0);
    fireEvent.click(screen.getByRole('button', { name: 'Разархивировать' }));
    expect(onRestore).toHaveBeenCalledWith('job-arch');
  });

  it('AdminJobDetailSection рендерит детали и restart', () => {
    const onRestart = vi.fn();

    const { container } = renderWithProviders(
      <AdminJobDetailSection
        detail={null}
        evidence={[]}
        prices={[]}
        busy={false}
        onRestart={onRestart}
      />,
    );
    expect(container.querySelector('.mp-surface')).toBeNull();

    renderWithProviders(
      <AdminJobDetailSection
        detail={{
          job: {
            id: 'job-1',
            workflow_status: 'FAILED',
            processing_outcome: 'ERROR',
            external_user_id: null,
            error_summary: null,
            created_at: null,
            updated_at: null,
          },
          task_description: null,
          counts: { cards: 2 },
          ai_usage_calls: 3,
          stages: [
            {
              id: 's1',
              stage_name: 'parse',
              status: 'FAILED',
              attempt: 1,
              source_document_id: null,
              page_id: null,
              cache_hit: false,
              error_code: 'TIMEOUT',
              error_message: 'slow',
            },
          ],
          issues: [
            {
              id: 'i1',
              scope_type: 'JOB',
              severity: 'ERROR',
              code: 'X',
              message: 'broken',
              retryable: true,
            },
          ],
        }}
        evidence={[
          {
            id: 'e1',
            target_field: 'brand',
            association_status: 'LINKED',
            source_type: 'web',
            raw_value: 'Acme',
            normalized_candidate: 'Acme',
          },
        ]}
        prices={[
          {
            id: 'p1',
            amount: '12.5',
            currency_code: 'USD',
            scope_confirmed: true,
            raw_text: '$12.5',
          },
        ]}
        busy={false}
        onRestart={onRestart}
      />,
    );

    fireEvent.click(screen.getByRole('button', { name: 'Повторить неуспешные' }));
    expect(onRestart).toHaveBeenCalledOnce();

    fireEvent.click(screen.getByRole('tab', { name: /Пайплайн/ }));
    expect(screen.getByText('parse')).toBeInTheDocument();
    expect(screen.getAllByText('FAILED').length).toBeGreaterThan(0);
    expect(screen.getByText('X: broken')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('tab', { name: /Данные/ }));
    expect(screen.getByText('12.5 USD')).toBeInTheDocument();
    expect(screen.getByText('Подтверждена')).toBeInTheDocument();
  });

  it('AdminJobDetailSection скрывает кнопку «Повторить неуспешные», если нет актуальных FAILED-этапов', () => {
    const baseJob = {
      id: 'job-ok',
      workflow_status: 'READY_FOR_REVIEW',
      processing_outcome: 'COMPLETED',
      external_user_id: null,
      error_summary: null,
      created_at: null,
      updated_at: null,
    };

    const { rerender } = renderWithProviders(
      <AdminJobDetailSection
        detail={{
          job: baseJob,
          task_description: null,
          counts: {},
          ai_usage_calls: 0,
          stages: [],
          issues: [
            {
              id: 'w1',
              scope_type: 'JOB',
              severity: 'WARNING',
              code: 'VLM_PAGE_LIMIT_TRUNCATED',
              message: 'warn',
              retryable: false,
            },
          ],
        }}
        evidence={[]}
        prices={[]}
        busy={false}
        onRestart={vi.fn()}
        embedded
      />,
    );
    expect(screen.queryByRole('button', { name: 'Повторить неуспешные' })).not.toBeInTheDocument();

    rerender(
      <AdminJobDetailSection
        detail={{
          job: baseJob,
          task_description: null,
          counts: {},
          ai_usage_calls: 0,
          stages: [
            {
              id: 's1',
              stage_name: 'parse',
              status: 'FAILED',
              attempt: 1,
              source_document_id: 'doc-1',
              page_id: null,
              cache_hit: false,
              error_code: 'ERR',
              error_message: 'err',
            },
            {
              id: 's2',
              stage_name: 'parse',
              status: 'SUCCEEDED',
              attempt: 2,
              source_document_id: 'doc-1',
              page_id: null,
              cache_hit: false,
              error_code: null,
              error_message: null,
            },
          ],
          issues: [],
        }}
        evidence={[]}
        prices={[]}
        busy={false}
        onRestart={vi.fn()}
        embedded
      />,
    );
    expect(screen.queryByRole('button', { name: 'Повторить неуспешные' })).not.toBeInTheDocument();
  });

  it('AdminJobDetailSection пагинирует stages, issues, evidence (включая >12 элементов) и prices по 10', () => {
    const stages = Array.from({ length: 12 }, (_, idx) => ({
      id: `stage-${idx + 1}`,
      stage_name: `stage-name-${idx + 1}`,
      status: 'SUCCEEDED',
      attempt: 1,
      source_document_id: null,
      page_id: null,
      cache_hit: false,
      error_code: null,
      error_message: null,
    }));
    const issues = Array.from({ length: 11 }, (_, idx) => ({
      id: `issue-${idx + 1}`,
      scope_type: 'JOB',
      severity: 'WARNING',
      code: `W${idx + 1}`,
      message: `issue-msg-${idx + 1}`,
      retryable: false,
    }));
    const evidence = Array.from({ length: 13 }, (_, idx) => ({
      id: `ev-${idx + 1}`,
      target_field: `field-${idx + 1}`,
      association_status: 'LINKED',
      source_type: 'catalog',
      raw_value: `val-${idx + 1}`,
      normalized_candidate: `norm-${idx + 1}`,
    }));
    const prices = Array.from({ length: 11 }, (_, idx) => ({
      id: `price-${idx + 1}`,
      amount: `${100 + idx + 1}`,
      currency_code: 'RUB',
      scope_confirmed: true,
      raw_text: `${100 + idx + 1} RUB`,
    }));

    renderWithProviders(
      <AdminJobDetailSection
        detail={{
          job: {
            id: 'job-paginated',
            workflow_status: 'READY_FOR_REVIEW',
            processing_outcome: 'COMPLETED',
            external_user_id: null,
            error_summary: null,
            created_at: null,
            updated_at: null,
          },
          task_description: null,
          counts: {},
          ai_usage_calls: 0,
          stages,
          issues,
        }}
        evidence={evidence}
        prices={prices}
        busy={false}
        onRestart={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole('tab', { name: /Пайплайн/ }));
    expect(screen.getAllByText(/^Показаны 1–/)).toHaveLength(2);
    expect(screen.getByText('stage-name-1')).toBeInTheDocument();
    expect(screen.queryByText('stage-name-11')).not.toBeInTheDocument();
    fireEvent.click(
      within(screen.getByLabelText('Шаги обработки')).getByRole('button', { name: 'Страница 2' }),
    );
    expect(screen.getByText('stage-name-11')).toBeInTheDocument();
    expect(screen.queryByText('stage-name-1')).not.toBeInTheDocument();

    expect(screen.getByText('W1: issue-msg-1')).toBeInTheDocument();
    expect(screen.queryByText('W11: issue-msg-11')).not.toBeInTheDocument();
    fireEvent.click(
      within(screen.getByLabelText('Проблемы')).getByRole('button', { name: 'Страница 2' }),
    );
    expect(screen.getByText('W11: issue-msg-11')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('tab', { name: /Данные/ }));
    expect(screen.getAllByText(/^Показаны 1–/)).toHaveLength(2);
    expect(screen.getByText('field-1')).toBeInTheDocument();
    expect(screen.queryByText('field-13')).not.toBeInTheDocument();
    fireEvent.click(
      within(screen.getByLabelText('Источники полей')).getByRole('button', { name: 'Страница 2' }),
    );
    expect(screen.getByText('field-13')).toBeInTheDocument();
    expect(screen.getByText('norm-13')).toBeInTheDocument();

    expect(screen.getByText('101 RUB')).toBeInTheDocument();
    expect(screen.queryByText('111 RUB')).not.toBeInTheDocument();
    fireEvent.click(
      within(screen.getByLabelText('Цены')).getByRole('button', { name: 'Страница 2' }),
    );
    expect(screen.getByText('111 RUB')).toBeInTheDocument();
  });

  it('AdminJobDetailSection показывает использованные модели ИИ, токены и цену для платных моделей', () => {
    renderWithProviders(
      <AdminJobDetailSection
        detail={{
          job: {
            id: 'job-ai-1',
            workflow_status: 'COMPLETED',
            processing_outcome: 'COMPLETED',
            external_user_id: null,
            error_summary: null,
            created_at: null,
            updated_at: null,
          },
          task_description: null,
          counts: { cards: 3 },
          ai_usage_calls: 5,
          ai_models: [
            {
              provider: 'openrouter',
              model_id: 'openai/gpt-4o-mini',
              calls: 3,
              input_tokens: 1200,
              output_tokens: 450,
              is_paid: true,
              cost_amount: '0.012500',
              cost_estimated: false,
              currency_code: 'USD',
            },
            {
              provider: 'openrouter',
              model_id: 'google/gemini-2.5-flash:free',
              calls: 2,
              input_tokens: 5000,
              output_tokens: 1500,
              is_paid: false,
              cost_amount: null,
              cost_estimated: false,
              currency_code: 'USD',
            },
          ],
          stages: [],
          issues: [],
        }}
        evidence={[]}
        prices={[]}
        busy={false}
        onRestart={vi.fn()}
      />,
    );

    expect(screen.getByText('Модели ИИ')).toBeInTheDocument();
    expect(screen.getByText('openai/gpt-4o-mini')).toBeInTheDocument();
    expect(screen.getByText('1200 / 450 ток.')).toBeInTheDocument();
    expect(screen.getByText('$0.0125')).toBeInTheDocument();
    expect(screen.getByText('google/gemini-2.5-flash:free')).toBeInTheDocument();
    expect(screen.getByText('5000 / 1500 ток.')).toBeInTheDocument();
  });

  it('AdminJobsListSection копирует ID загрузки без открытия карточки', () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText },
      configurable: true,
    });
    const onOpenJob = vi.fn();

    renderWithProviders(
      <AdminJobsListSection
        jobs={[
          {
            id: '05bdfa31-c34a-4bd6-94e8-c33372ed2782',
            workflow_status: 'REVIEW_REQUIRED',
            processing_outcome: 'COMPLETED',
            external_user_id: null,
            error_summary: null,
            created_at: null,
            updated_at: null,
          },
        ]}
        selectedJobId={null}
        detail={null}
        evidence={[]}
        prices={[]}
        busy={false}
        onOpenJob={onOpenJob}
        onCloseJob={vi.fn()}
        onRestart={vi.fn()}
      />,
    );

    const copyBtn = screen.getByRole('button', { name: 'Скопировать ID загрузки' });
    fireEvent.click(copyBtn);

    expect(writeText).toHaveBeenCalledWith('05bdfa31-c34a-4bd6-94e8-c33372ed2782');
    expect(onOpenJob).not.toHaveBeenCalled();
  });

  it('AdminJobsListSection копирует ID через execCommand fallback, если navigator.clipboard недоступен или отклоняет запрос', async () => {
    const execCommand = vi.fn().mockReturnValue(true);
    Object.defineProperty(document, 'execCommand', {
      value: execCommand,
      configurable: true,
    });
    Object.defineProperty(navigator, 'clipboard', {
      value: undefined,
      configurable: true,
    });

    const { rerender } = renderWithProviders(
      <AdminJobsListSection
        jobs={[
          {
            id: '05bdfa31-c34a-4bd6-94e8-c33372ed2782',
            workflow_status: 'REVIEW_REQUIRED',
            processing_outcome: 'COMPLETED',
            external_user_id: null,
            error_summary: null,
            created_at: null,
            updated_at: null,
          },
        ]}
        selectedJobId={null}
        detail={null}
        evidence={[]}
        prices={[]}
        busy={false}
        onOpenJob={vi.fn()}
        onCloseJob={vi.fn()}
        onRestart={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole('button', { name: 'Скопировать ID загрузки' }));
    expect(execCommand).toHaveBeenCalledWith('copy');
    expect(await screen.findByRole('button', { name: 'Скопировано' })).toBeInTheDocument();

    execCommand.mockClear();
    const failingWriteText = vi.fn().mockRejectedValue(new Error('NotAllowedError'));
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText: failingWriteText },
      configurable: true,
    });

    rerender(
      <AdminJobsListSection
        jobs={[
          {
            id: '11111111-2222-3333-4444-555555555555',
            workflow_status: 'REVIEW_REQUIRED',
            processing_outcome: 'COMPLETED',
            external_user_id: null,
            error_summary: null,
            created_at: null,
            updated_at: null,
          },
        ]}
        selectedJobId={null}
        detail={null}
        evidence={[]}
        prices={[]}
        busy={false}
        onOpenJob={vi.fn()}
        onCloseJob={vi.fn()}
        onRestart={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole('button', { name: /Скопировать ID загрузки|Скопировано/ }));
    await waitFor(() => {
      expect(failingWriteText).toHaveBeenCalledWith('11111111-2222-3333-4444-555555555555');
      expect(execCommand).toHaveBeenCalledWith('copy');
    });
  });

  it('AdminJobDetailSection не сжимает вкладки и бейджи счётчиков в горизонтальном списке', () => {
    renderWithProviders(
      <AdminJobDetailSection
        detail={{
          job: {
            id: 'job-tabs-1',
            workflow_status: 'REVIEW_REQUIRED',
            processing_outcome: 'COMPLETED',
            external_user_id: null,
            error_summary: null,
            created_at: null,
            updated_at: null,
          },
          task_description: null,
          counts: { documents: 1 },
          ai_usage_calls: 2,
          stages: [
            {
              id: 's1',
              stage_name: 'parse',
              status: 'COMPLETED',
              attempt: 1,
              source_document_id: null,
              page_id: null,
              error_code: null,
              error_message: null,
              cache_hit: false,
            },
          ],
          issues: [],
        }}
        evidence={[]}
        prices={[]}
        busy={false}
        onRestart={vi.fn()}
      />,
    );

    const pipelineTab = screen.getByRole('tab', { name: /Пайплайн/ });
    expect(pipelineTab).toHaveStyle({ flexShrink: '0' });
    expect(within(pipelineTab).getByText('1')).toBeInTheDocument();
  });

  it('AdminJobDetailSection показывает индикаторы прокрутки вкладок при переполнении', () => {
    renderWithProviders(
      <AdminJobDetailSection
        detail={{
          job: {
            id: 'job-tabs-scroll',
            workflow_status: 'READY_FOR_REVIEW',
            processing_outcome: 'COMPLETED',
            external_user_id: null,
            error_summary: null,
            created_at: null,
            updated_at: null,
          },
          task_description: null,
          counts: {},
          ai_usage_calls: 0,
          stages: [],
          issues: [],
        }}
        evidence={[]}
        prices={[]}
        busy={false}
        onRestart={vi.fn()}
      />,
    );

    const tablist = screen.getByRole('tablist');
    const scrollByMock = vi.fn();
    Object.defineProperty(tablist, 'clientWidth', { configurable: true, value: 300 });
    Object.defineProperty(tablist, 'scrollWidth', { configurable: true, value: 460 });
    Object.defineProperty(tablist, 'scrollLeft', {
      configurable: true,
      writable: true,
      value: 0,
    });
    Object.defineProperty(tablist, 'scrollBy', { configurable: true, value: scrollByMock });

    fireEvent(window, new Event('resize'));

    const rightBtn = screen.getByRole('button', { name: 'Прокрутить вкладки вправо' });
    expect(rightBtn).toBeInTheDocument();
    expect(
      screen.queryByRole('button', { name: 'Прокрутить вкладки влево' }),
    ).not.toBeInTheDocument();

    fireEvent.click(rightBtn);
    expect(scrollByMock).toHaveBeenCalledWith({ left: 195, behavior: 'smooth' });

    Object.defineProperty(tablist, 'scrollLeft', {
      configurable: true,
      writable: true,
      value: 160,
    });
    fireEvent.scroll(tablist);

    expect(
      screen.queryByRole('button', { name: 'Прокрутить вкладки вправо' }),
    ).not.toBeInTheDocument();
    const leftBtn = screen.getByRole('button', { name: 'Прокрутить вкладки влево' });
    expect(leftBtn).toBeInTheDocument();

    fireEvent.click(leftBtn);
    expect(scrollByMock).toHaveBeenCalledWith({ left: -195, behavior: 'smooth' });
  });

  it('AdminJobDetailSection открывает загрузку в мастере', () => {
    const onOpenInWizard = vi.fn();
    const onRestart = vi.fn();

    renderWithProviders(
      <AdminJobDetailSection
        detail={{
          job: {
            id: 'job-42',
            workflow_status: 'READY_FOR_REVIEW',
            processing_outcome: 'COMPLETED',
            external_user_id: null,
            error_summary: null,
            created_at: null,
            updated_at: null,
          },
          task_description: null,
          counts: { cards: 1 },
          ai_usage_calls: 0,
          stages: [],
          issues: [],
        }}
        evidence={[]}
        prices={[]}
        busy={false}
        onRestart={onRestart}
        onOpenInWizard={onOpenInWizard}
      />,
    );

    fireEvent.click(screen.getByRole('button', { name: 'Открыть в мастере' }));
    expect(onOpenInWizard).toHaveBeenCalledWith('job-42');
    expect(onRestart).not.toHaveBeenCalled();
  });

  it('спиннер только у кнопки выполняющегося действия в загрузках и деталях', () => {
    const onRefresh = vi.fn();
    const onOpenJob = vi.fn();
    const onRestart = vi.fn();

    renderWithProviders(
      <AdminJobsListSection
        jobs={[]}
        selectedJobId={null}
        detail={null}
        evidence={[]}
        prices={[]}
        busy
        loadingJob
        onRefresh={onRefresh}
        onOpenJob={onOpenJob}
        onCloseJob={vi.fn()}
        onRestart={onRestart}
      />,
    );

    fireEvent.change(screen.getByLabelText('ID загрузки'), { target: { value: 'job-1' } });
    const openBtn = screen.getByRole('button', { name: 'Открыть' });
    expect(openBtn).toHaveAttribute('data-loading', 'true');
    expect(screen.getByRole('button', { name: 'Обновить' })).not.toHaveAttribute(
      'data-loading',
      'true',
    );

    renderWithProviders(
      <AdminJobDetailSection
        detail={{
          job: {
            id: 'job-1',
            workflow_status: 'FAILED',
            processing_outcome: 'ERROR',
            external_user_id: null,
            error_summary: null,
            created_at: null,
            updated_at: null,
          },
          task_description: null,
          counts: { cards: 1 },
          ai_usage_calls: 0,
          stages: [
            {
              id: 's1',
              stage_name: 'parse',
              status: 'FAILED',
              attempt: 1,
              source_document_id: null,
              page_id: null,
              cache_hit: false,
              error_code: 'TIMEOUT',
              error_message: 'slow',
            },
          ],
          issues: [],
        }}
        evidence={[]}
        prices={[]}
        busy
        restarting
        onRestart={onRestart}
      />,
    );

    const restartBtn = screen.getByRole('button', { name: 'Повторить неуспешные' });
    expect(restartBtn).toHaveAttribute('data-loading', 'true');
  });

  it('AdminJobsListSection: «Обновить» мигает спиннером только при ручном обновлении', () => {
    const { rerender } = renderWithProviders(
      <AdminJobsListSection
        jobs={[]}
        selectedJobId={null}
        detail={null}
        evidence={[]}
        prices={[]}
        busy
        loadingJobs
        refreshingJobs={false}
        onRefresh={vi.fn()}
        onOpenJob={vi.fn()}
        onCloseJob={vi.fn()}
        onRestart={vi.fn()}
      />,
    );
    const refreshButton = () => screen.getByRole('button', { name: 'Обновить' });
    expect(refreshButton()).not.toHaveAttribute('data-loading', 'true');

    rerender(
      <AdminJobsListSection
        jobs={[]}
        selectedJobId={null}
        detail={null}
        evidence={[]}
        prices={[]}
        busy
        loadingJobs
        refreshingJobs
        onRefresh={vi.fn()}
        onOpenJob={vi.fn()}
        onCloseJob={vi.fn()}
        onRestart={vi.fn()}
      />,
    );
    expect(refreshButton()).toHaveAttribute('data-loading', 'true');
  });
});
