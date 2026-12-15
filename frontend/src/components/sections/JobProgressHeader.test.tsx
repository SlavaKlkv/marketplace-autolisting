import { screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { renderWithProviders } from '../../test-utils';
import { JobProgressHeader } from './JobProgressHeader';

const generatingProgress = {
  job_id: 'job-1',
  workflow_status: 'GENERATING_CARDS',
  processing_outcome: 'IN_PROGRESS',
  stages_total: 4,
  stages_succeeded: 3,
  stages_failed: 0,
  stages_running: 1,
  percent: 10,
  cards_total: 1,
  cards_expected: 10,
  cards_approved: 0,
  open_clarifications: 0,
  current_clarification_id: null,
  is_terminal: false,
};

describe('JobProgressHeader', () => {
  it('даёт пояснения на Пауза / Остановить / Отменить', () => {
    renderWithProviders(
      <JobProgressHeader
        progress={generatingProgress}
        cardsCount={1}
        isCancelled={false}
        isWaitingCards={true}
        busy={false}
        onPauseProcessing={vi.fn()}
        onStopProcessing={vi.fn()}
        onCancelProcessing={vi.fn()}
      />,
    );

    expect(screen.getByRole('button', { name: 'Пауза' })).toHaveAttribute(
      'title',
      'Временно приостановить обработку. Потом можно продолжить с того же места.',
    );
    expect(screen.getByRole('button', { name: 'Остановить' })).toHaveAttribute(
      'title',
      'Прервать обработку и сохранить уже созданные карточки для проверки.',
    );
    expect(screen.getByRole('button', { name: 'Отменить обработку' })).toHaveAttribute(
      'title',
      'Полностью отменить задачу. Уже созданные карточки не перейдут к проверке.',
    );
  });

  it('не показывает управление обработкой в готовом к проверке статусе', () => {
    renderWithProviders(
      <JobProgressHeader
        progress={{ ...generatingProgress, workflow_status: 'READY_FOR_REVIEW', is_terminal: true }}
        cardsCount={1}
        isCancelled={false}
        isWaitingCards={false}
        busy={false}
        onPauseProcessing={vi.fn()}
        onStopProcessing={vi.fn()}
        onCancelProcessing={vi.fn()}
      />,
    );

    expect(screen.getByText('Готово к проверке')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Отменить обработку' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Остановить' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Пауза' })).not.toBeInTheDocument();
  });
});
