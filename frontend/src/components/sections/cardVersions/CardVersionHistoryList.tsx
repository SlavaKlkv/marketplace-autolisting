import { Button, Group, Loader, Stack, Text } from '@mantine/core';

import { CardVersionRow } from './CardVersionRow';
import { INITIAL_VISIBLE_VERSIONS, MAX_VERSION_HISTORY } from './cardVersionsConstants';
import type { useCardVersionsPanel } from './useCardVersionsPanel';

type PanelState = ReturnType<typeof useCardVersionsPanel>;

interface CardVersionHistoryListProps {
  panel: PanelState;
}

export function CardVersionHistoryList({ panel }: CardVersionHistoryListProps) {
  const {
    t,
    i18n,
    busy,
    cardDetail,
    locale,
    loadingVersions,
    orderedVersions,
    visibleVersions,
    remainingCount,
    classVersionMap,
    latestFxVersion,
    latestContentVersion,
    expandedVersions,
    versionDetails,
    loadingDetailVersions,
    detailErrors,
    restoringKey,
    setVisibleCount,
    allVisibleExpanded,
    handleToggleExpandAll,
    toggleVersionRow,
    handleRestore,
  } = panel;

  return (
    <Stack gap="xs" className="mp-surface-subtle mp-versions-panel" p="sm">
      <Group justify="space-between" align="center" gap="xs" wrap="wrap">
        <Group gap="xs" align="center" wrap="wrap">
          <Text fw={600} size="sm">
            {t('cardVersionsHeading')}
          </Text>
          <Text size="xs" c="dimmed">
            {t('cardVersionsLimitHint', { max: MAX_VERSION_HISTORY })}
          </Text>
        </Group>
        {visibleVersions.length > 0 ? (
          <Button
            size="compact-xs"
            variant="subtle"
            color="gray"
            onClick={(event) => {
              event.currentTarget.blur();
              handleToggleExpandAll();
            }}
          >
            {allVisibleExpanded ? t('cardVersionsCollapseAll') : t('cardVersionsExpandAll')}
          </Button>
        ) : null}
      </Group>

      {loadingVersions ? (
        <Group gap="xs" py="xs">
          <Loader size="xs" />
          <Text size="xs" c="dimmed">
            …
          </Text>
        </Group>
      ) : orderedVersions.length === 0 ? (
        <Text size="xs" c="dimmed">
          {t('cardVersionsEmpty')}
        </Text>
      ) : (
        <div className="mp-versions-scroll">
          <Stack gap="xs">
            {visibleVersions.map((ver) => {
              const isFxOnly = ver.change_source === 'FX_CHANGE';
              const isCurrent = isFxOnly
                ? ver.to_version === latestFxVersion
                : ver.to_version === latestContentVersion;
              const classVer = classVersionMap.get(ver.to_version);
              const isExpanded = Boolean(expandedVersions[ver.to_version]);
              const detail = isCurrent && cardDetail ? cardDetail : versionDetails[ver.to_version];

              return (
                <CardVersionRow
                  key={`${ver.from_version ?? 'init'}-${ver.to_version}-${ver.to_fingerprint}`}
                  ver={ver}
                  t={t}
                  language={i18n.language}
                  locale={locale}
                  busy={busy}
                  cardDetail={cardDetail}
                  isFxOnly={isFxOnly}
                  isCurrent={isCurrent}
                  classVer={classVer}
                  isExpanded={isExpanded}
                  detail={detail}
                  isLoadingDetail={Boolean(loadingDetailVersions[ver.to_version])}
                  hasDetailError={Boolean(detailErrors[ver.to_version])}
                  restoringKey={restoringKey}
                  onToggle={() => toggleVersionRow(ver.to_version)}
                  onRestore={handleRestore}
                />
              );
            })}
          </Stack>
        </div>
      )}

      {remainingCount > 0 ? (
        <Group justify="center" pt={4}>
          <Button
            size="compact-xs"
            variant="subtle"
            color="gray"
            onClick={() => setVisibleCount((prev) => prev + INITIAL_VISIBLE_VERSIONS)}
          >
            {t('cardVersionsShowMore', { count: remainingCount })}
          </Button>
        </Group>
      ) : orderedVersions.length > INITIAL_VISIBLE_VERSIONS ? (
        <Group justify="center" pt={4}>
          <Button
            size="compact-xs"
            variant="subtle"
            color="gray"
            onClick={() => setVisibleCount(INITIAL_VISIBLE_VERSIONS)}
          >
            {t('cardVersionsShowLess')}
          </Button>
        </Group>
      ) : null}
    </Stack>
  );
}
