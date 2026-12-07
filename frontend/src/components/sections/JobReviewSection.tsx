import { useState } from 'react';
import {
  Anchor,
  Button,
  Card,
  Checkbox,
  Collapse,
  Group,
  Progress,
  Stack,
  Text,
  TextInput,
  Title,
} from '@mantine/core';
import { useTranslation } from 'react-i18next';

import type { CardSummary, JobProgress } from '../../api/client';

interface JobReviewSectionProps {
  jobInput: string;
  onJobInputChange: (value: string) => void;
  onLoadJob: () => void;
  progress: JobProgress | null;
  cards: CardSummary[];
  selectedIds: string[];
  onToggleSelection: (cardId: string, checked: boolean) => void;
  activeCardId: string | null;
  onOpenCard: (cardId: string) => void;
  busy: boolean;
  onBulkReview: (decision: 'APPROVED' | 'REJECTED') => void;
}

export function JobReviewSection({
  jobInput,
  onJobInputChange,
  onLoadJob,
  progress,
  cards,
  selectedIds,
  onToggleSelection,
  activeCardId,
  onOpenCard,
  busy,
  onBulkReview,
}: JobReviewSectionProps) {
  const { t } = useTranslation();
  const hasJob = Boolean(progress) || cards.length > 0;
  const [showOpenOther, setShowOpenOther] = useState(false);

  return (
    <Card withBorder radius="md" padding="lg">
      <Stack gap="sm">
        <Title order={3}>{t('reviewHeading')}</Title>

        {hasJob ? (
          <Stack gap="xs">
            {progress ? (
              <>
                <Group justify="space-between">
                  <Text size="sm">
                    {t('progressLabel')}: {progress.workflow_status}
                  </Text>
                  <Text size="sm" c="dimmed">
                    {progress.percent}%
                  </Text>
                </Group>
                <Progress value={progress.percent} />
                <Text size="xs" c="dimmed">
                  {t('progressDetails', {
                    succeeded: progress.stages_succeeded,
                    failed: progress.stages_failed,
                    cards: progress.cards_total,
                    approved: progress.cards_approved,
                  })}
                </Text>
              </>
            ) : null}

            {cards.length > 0 ? (
              <Stack gap="xs">
                <Group justify="space-between">
                  <Text fw={600}>{t('cardsListLabel')}</Text>
                  <Group gap="xs">
                    <Button
                      size="xs"
                      variant="light"
                      disabled={selectedIds.length === 0 || busy}
                      onClick={() => onBulkReview('APPROVED')}
                    >
                      {t('bulkApprove')}
                    </Button>
                    <Button
                      size="xs"
                      variant="light"
                      color="red"
                      disabled={selectedIds.length === 0 || busy}
                      onClick={() => onBulkReview('REJECTED')}
                    >
                      {t('bulkReject')}
                    </Button>
                  </Group>
                </Group>
                {cards.map((card) => (
                  <Group key={card.card_id} justify="space-between" wrap="nowrap">
                    <Checkbox
                      checked={selectedIds.includes(card.card_id)}
                      onChange={(event) =>
                        onToggleSelection(card.card_id, event.currentTarget.checked)
                      }
                      label={`${card.title ?? card.card_id} · v${card.version}`}
                    />
                    <Button
                      size="compact-xs"
                      variant={activeCardId === card.card_id ? 'filled' : 'subtle'}
                      onClick={() => onOpenCard(card.card_id)}
                    >
                      {t('openCard')}
                    </Button>
                  </Group>
                ))}
              </Stack>
            ) : (
              <Text size="sm" c="dimmed">
                {t('reviewWaitingCards')}
              </Text>
            )}
          </Stack>
        ) : (
          <Text size="sm" c="dimmed">
            {t('reviewEmpty')}
          </Text>
        )}

        <Anchor
          component="button"
          type="button"
          size="sm"
          onClick={() => setShowOpenOther((open) => !open)}
        >
          {showOpenOther ? t('hideOpenOther') : t('openOtherUpload')}
        </Anchor>
        <Collapse in={showOpenOther}>
          <Group align="flex-end" grow>
            <TextInput
              label={t('jobIdLabel')}
              placeholder={t('jobIdPlaceholder')}
              value={jobInput}
              onChange={(event) => onJobInputChange(event.currentTarget.value)}
            />
            <Button onClick={onLoadJob} disabled={busy || !jobInput.trim()}>
              {t('loadJob')}
            </Button>
          </Group>
        </Collapse>
      </Stack>
    </Card>
  );
}
