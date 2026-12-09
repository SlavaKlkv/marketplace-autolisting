import { fireEvent, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { renderWithProviders } from '../../test-utils';
import { JobReviewSection } from './JobReviewSection';

const progress = {
  job_id: 'job-1',
  workflow_status: 'RUNNING',
  processing_outcome: 'NONE',
  stages_total: 4,
  stages_succeeded: 2,
  stages_failed: 0,
  stages_running: 1,
  percent: 50,
  cards_total: 1,
  cards_approved: 0,
  open_clarifications: 0,
  current_clarification_id: null,
  is_terminal: false,
};

const cards = [
  {
    card_id: 'card-1',
    version: 1,
    fingerprint: 'fp',
    approval_status: 'PENDING' as const,
    processing_job_id: 'job-1',
    category_code: null,
    category_path: null,
    title: 'Камера',
    price: null,
  },
];

describe('JobReviewSection', () => {
  it('показывает человеческий статус, открывает карточку и делает bulk review', () => {
    const onToggleSelection = vi.fn();
    const onOpenCard = vi.fn();
    const onBulkReview = vi.fn();
    const onResetWorkspace = vi.fn();

    renderWithProviders(
      <JobReviewSection
        progress={progress}
        cards={cards}
        selectedIds={['card-1']}
        onToggleSelection={onToggleSelection}
        activeCardId="card-1"
        onOpenCard={onOpenCard}
        busy={false}
        onBulkReview={onBulkReview}
        onResetWorkspace={onResetWorkspace}
      />,
    );

    expect(screen.getByText('Идёт обработка')).toBeInTheDocument();
    expect(screen.queryByText(/RUNNING/)).not.toBeInTheDocument();
    expect(screen.getByText(/50%/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Открыта' }));
    expect(onOpenCard).toHaveBeenCalledWith('card-1');

    fireEvent.click(screen.getByRole('checkbox'));
    expect(onToggleSelection).toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: 'Одобрить выбранные' }));
    expect(onBulkReview).toHaveBeenCalledWith('APPROVED');

    fireEvent.click(screen.getByRole('button', { name: 'Отклонить выбранные' }));
    expect(onBulkReview).toHaveBeenCalledWith('REJECTED');

    fireEvent.click(screen.getByRole('button', { name: 'Загрузить новый каталог' }));
    expect(onResetWorkspace).toHaveBeenCalledOnce();
  });
});
