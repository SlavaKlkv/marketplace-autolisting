import { act, fireEvent, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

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

function makeCards(count: number) {
  return Array.from({ length: count }, (_, index) => ({
    card_id: `card-${index + 1}`,
    version: 1,
    fingerprint: `fp-${index + 1}`,
    approval_status: 'PENDING' as const,
    processing_job_id: 'job-1',
    category_code: null,
    category_path: null,
    title: `Товар ${index + 1}`,
    price: null,
  }));
}

describe('JobReviewSection', () => {
  afterEach(() => {
    vi.useRealTimers();
  });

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

  it('пагинирует список карточек по 10 на страницу', async () => {
    renderWithProviders(
      <JobReviewSection
        progress={progress}
        cards={makeCards(12)}
        selectedIds={[]}
        onToggleSelection={vi.fn()}
        activeCardId="card-12"
        onOpenCard={vi.fn()}
        busy={false}
        onBulkReview={vi.fn()}
        onResetWorkspace={vi.fn()}
      />,
    );

    await waitFor(() => {
      expect(screen.getByText(/Товар 12/)).toBeInTheDocument();
    });
    expect(screen.queryByText(/^Товар 1$/)).not.toBeInTheDocument();
    expect(screen.getByText(/Страница 2 из 2/)).toBeInTheDocument();
  });

  it('плавно докручивает проценты по +1% до подтверждённого значения', () => {
    vi.useFakeTimers();
    const initial = { ...progress, percent: 10 };
    const updated = { ...progress, percent: 14 };

    const { rerender } = renderWithProviders(
      <JobReviewSection
        progress={initial}
        cards={[]}
        selectedIds={[]}
        onToggleSelection={vi.fn()}
        activeCardId={null}
        onOpenCard={vi.fn()}
        busy={false}
        onBulkReview={vi.fn()}
        onResetWorkspace={vi.fn()}
      />,
    );
    expect(screen.getByText('10%')).toBeInTheDocument();

    rerender(
      <JobReviewSection
        progress={updated}
        cards={[]}
        selectedIds={[]}
        onToggleSelection={vi.fn()}
        activeCardId={null}
        onOpenCard={vi.fn()}
        busy={false}
        onBulkReview={vi.fn()}
        onResetWorkspace={vi.fn()}
      />,
    );

    expect(screen.getByText('10%')).toBeInTheDocument();
    act(() => {
      vi.advanceTimersByTime(80);
    });
    expect(screen.getByText('11%')).toBeInTheDocument();

    act(() => {
      vi.advanceTimersByTime(500);
    });
    expect(screen.getByText('14%')).toBeInTheDocument();
  });
});
