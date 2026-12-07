import { fireEvent, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { renderWithProviders } from '../../test-utils';
import { AdminAuthSection } from './AdminAuthSection';
import { AdminJobDetailSection } from './AdminJobDetailSection';
import { AdminJobsListSection } from './AdminJobsListSection';

describe('Admin sections', () => {
  it('AdminAuthSection передаёт токен и загружает jobs', () => {
    const onTokenChange = vi.fn();
    const onLoadJobs = vi.fn();

    renderWithProviders(
      <AdminAuthSection
        token=""
        onTokenChange={onTokenChange}
        busy={false}
        onLoadJobs={onLoadJobs}
      />,
    );

    fireEvent.change(screen.getByLabelText('Токен доступа'), { target: { value: 'tok' } });
    expect(onTokenChange).toHaveBeenCalledWith('tok');
    fireEvent.click(screen.getByRole('button', { name: 'Показать загрузки' }));
    expect(onLoadJobs).toHaveBeenCalledOnce();
  });

  it('AdminJobsListSection показывает empty и открывает job', () => {
    const onOpenJob = vi.fn();
    const { rerender } = renderWithProviders(
      <AdminJobsListSection jobs={[]} onOpenJob={onOpenJob} />,
    );
    expect(screen.getByText('Пока пусто — нажмите «Показать загрузки»')).toBeInTheDocument();

    rerender(
      <AdminJobsListSection
        jobs={[
          {
            id: 'job-9',
            workflow_status: 'FAILED',
            processing_outcome: 'ERROR',
            external_user_id: null,
            error_summary: null,
            created_at: null,
            updated_at: null,
          },
        ]}
        onOpenJob={onOpenJob}
      />,
    );
    fireEvent.click(screen.getByRole('button', { name: 'Открыть' }));
    expect(onOpenJob).toHaveBeenCalledWith('job-9');
  });

  it('AdminJobDetailSection рендерит детали и restart', () => {
    const onRestart = vi.fn();
    const onOpenJob = vi.fn();

    renderWithProviders(
      <AdminJobDetailSection
        detail={null}
        evidence={[]}
        prices={[]}
        selectedJobId="job-1"
        onSelectedJobIdChange={vi.fn()}
        busy={false}
        onOpenJob={onOpenJob}
        onRestart={onRestart}
      />,
    );
    fireEvent.click(screen.getByRole('button', { name: 'Открыть' }));
    expect(onOpenJob).toHaveBeenCalledWith('job-1');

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
        selectedJobId="job-1"
        onSelectedJobIdChange={vi.fn()}
        busy={false}
        onOpenJob={onOpenJob}
        onRestart={onRestart}
      />,
    );

    expect(screen.getByText(/parse · FAILED/)).toBeInTheDocument();
    expect(screen.getByText(/\[ERROR\] X: broken/)).toBeInTheDocument();
    expect(screen.getByText(/12\.5 USD/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Повторить с ошибками' }));
    expect(onRestart).toHaveBeenCalledOnce();
  });
});
