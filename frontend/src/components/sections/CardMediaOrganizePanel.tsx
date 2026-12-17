import type { LocalizedNotice } from '../../i18n/types';
import { useState } from 'react';
import { Button, Group, Select, Stack, Text } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import { moveCardMedia, type CardDetail, type CardSummary } from '../../api/client';

interface CardMediaOrganizePanelProps {
  cardId: string;
  media: CardDetail['media'];
  otherCards: CardSummary[];
  busy: boolean;
  onCardAction: (
    action: () => Promise<unknown>,
    successMessage?: LocalizedNotice,
  ) => Promise<boolean | void> | void;
  onMergeCards?: (targetCardId: string) => Promise<void>;
}

/** Панель переноса медиа между карточками и объединения карточек. */
export function CardMediaOrganizePanel({
  cardId,
  media,
  otherCards,
  busy,
  onCardAction,
  onMergeCards,
}: CardMediaOrganizePanelProps) {
  const { t } = useTranslation();
  const [targetCardId, setTargetCardId] = useState<string | null>(null);
  const [mediaToMove, setMediaToMove] = useState<string | null>(null);

  if (otherCards.length === 0) {
    return null;
  }

  return (
    <Stack gap="xs">
      <Text fw={600} size="sm">
        {t('mediaOrganizeHeading')}
      </Text>
      <Select
        label={t('mediaTargetCard')}
        value={targetCardId}
        onChange={(value) => {
          setTargetCardId(value);
          if (document.activeElement instanceof HTMLElement) {
            document.activeElement.blur();
          }
        }}
        data={otherCards.map((card) => ({
          value: card.card_id,
          label: card.title || card.card_id,
        }))}
      />
      {media.length > 0 && (
        <Select
          label={t('mediaToMove')}
          value={mediaToMove}
          onChange={(value) => {
            setMediaToMove(value);
            if (document.activeElement instanceof HTMLElement) {
              document.activeElement.blur();
            }
          }}
          data={media.map((item, index) => ({
            value: item.id,
            label: `${t('mediaHeading')} #${index + 1}`,
          }))}
        />
      )}
      <Group gap="xs">
        <Button
          size="xs"
          variant="default"
          disabled={busy || !targetCardId || !mediaToMove}
          onClick={() =>
            void onCardAction(() => moveCardMedia(cardId, mediaToMove!, targetCardId!))
          }
        >
          {t('mediaMove')}
        </Button>
        {onMergeCards && (
          <Button
            size="xs"
            variant="default"
            disabled={busy || !targetCardId}
            onClick={() => void onMergeCards(targetCardId!)}
          >
            {t('cardsMerge')}
          </Button>
        )}
      </Group>
    </Stack>
  );
}
