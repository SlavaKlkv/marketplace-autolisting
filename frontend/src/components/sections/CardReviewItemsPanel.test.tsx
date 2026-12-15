import { MantineProvider } from '@mantine/core';
import { render, screen } from '@testing-library/react';
import { I18nextProvider } from 'react-i18next';
import { describe, expect, it, vi } from 'vitest';

import i18n from '../../i18n';
import { CardReviewItemsPanel } from './CardReviewItemsPanel';

vi.mock('../../api/client', () => ({
  acceptSuitableCandidates: vi.fn(),
  decideFieldReview: vi.fn(),
}));

function renderPanel(
  reviewItems: Array<{
    id: string;
    target_field: string;
    status: string;
    reason: string | null;
    candidate_value: string | null;
    evidence_id: string | null;
    source_type: string | null;
    publisher_domain: string | null;
    canonical_url: string | null;
  }>,
) {
  return render(
    <I18nextProvider i18n={i18n}>
      <MantineProvider>
        <CardReviewItemsPanel
          cardId="card-1"
          reviewItems={reviewItems}
          guard={{ version: 1, fingerprint: 'fp' }}
          busy={false}
          onCardAction={() => undefined}
        />
      </MantineProvider>
    </I18nextProvider>,
  );
}

describe('CardReviewItemsPanel', () => {
  it('скрывает пустые кандидаты и весь блок, если actionable нет', () => {
    renderPanel([
      {
        id: 'empty',
        target_field: 'price',
        status: 'PENDING',
        reason: 'missing price',
        candidate_value: null,
        evidence_id: null,
        source_type: null,
        publisher_domain: null,
        canonical_url: null,
      },
    ]);
    expect(screen.queryByText('Предложения по улучшению')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Применить подходящие' })).not.toBeInTheDocument();
  });

  it('показывает только строки с непустым candidate_value', () => {
    renderPanel([
      {
        id: 'empty',
        target_field: 'price',
        status: 'PENDING',
        reason: 'missing',
        candidate_value: '   ',
        evidence_id: null,
        source_type: null,
        publisher_domain: null,
        canonical_url: null,
      },
      {
        id: 'ok',
        target_field: 'brand',
        status: 'PENDING',
        reason: null,
        candidate_value: 'Sennheiser',
        evidence_id: null,
        source_type: 'EXTERNAL_WEB',
        publisher_domain: null,
        canonical_url: null,
      },
    ]);
    expect(screen.getByText('Предложения по улучшению')).toBeInTheDocument();
    expect(screen.getByText('brand: Sennheiser')).toBeInTheDocument();
    expect(screen.queryByText(/price:/)).not.toBeInTheDocument();
  });
});
