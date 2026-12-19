import type { LocalizedNotice } from '../../i18n/types';
import { Button, Collapse, Group } from '@mantine/core';

import type { CardDetail, CardLocaleCode, VersionGuard } from '../../api/client';
import { CardVersionHistoryList } from './cardVersions/CardVersionHistoryList';
import { RegeneratedNotice } from './productCard/RegeneratedNotice';
import { useCardVersionsPanel } from './cardVersions/useCardVersionsPanel';

interface CardVersionsPanelProps {
  cardId: string;
  cardVersion: number;
  cardDetail?: CardDetail;
  guard: VersionGuard;
  locale: CardLocaleCode;
  busy: boolean;
  regeneratingAll?: boolean;
  onRegeneratingAllChange?: (regenerating: boolean) => void;
  onCardAction: (
    action: () => Promise<unknown>,
    successMessage?: LocalizedNotice,
  ) => Promise<boolean | void> | void;
}

/** Панель регенерации текста и интерактивной истории версий карточки с подстановкой полей и курсов. */
export function CardVersionsPanel(props: CardVersionsPanelProps) {
  const panel = useCardVersionsPanel(props);
  const {
    t,
    busy,
    versionsOpen,
    setVersionsOpen,
    regeneratingAll,
    regeneratedAll,
    dismissRegeneratedAll,
    handleRegenerateAll,
  } = panel;

  return (
    <>
      <Group gap="xs" wrap="wrap" align="center">
        <Button
          size="xs"
          variant="default"
          disabled={busy}
          loading={regeneratingAll}
          onClick={handleRegenerateAll}
        >
          {t('regenerateCard')}
        </Button>
        <Button
          size="xs"
          variant="subtle"
          color="gray"
          onClick={(event) => {
            if (versionsOpen) {
              event.currentTarget.blur();
            }
            setVersionsOpen((prev) => !prev);
          }}
        >
          {versionsOpen ? t('cardVersionsHide') : t('cardVersionsShow')}
        </Button>
      </Group>

      <Collapse in={versionsOpen}>
        <CardVersionHistoryList panel={panel} />
      </Collapse>

      {regeneratedAll ? (
        <RegeneratedNotice message={t('cardFieldsRegenerated')} onDismiss={dismissRegeneratedAll} />
      ) : null}
    </>
  );
}
