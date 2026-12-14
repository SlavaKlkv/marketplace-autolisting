import { Badge, Tabs } from '@mantine/core';
import { useTranslation } from 'react-i18next';
import type { Ref } from 'react';

interface AdminJobScrollableTabsListProps {
  tabsListRef: Ref<HTMLDivElement>;
  tabsScroll: { canScrollLeft: boolean; canScrollRight: boolean };
  scrollTabsBy: (direction: -1 | 1) => void;
  stagesCount: number;
  issuesCount: number;
  extractedCount: number;
  documentCount: number;
}

export function AdminJobScrollableTabsList({
  tabsListRef,
  tabsScroll,
  scrollTabsBy,
  stagesCount,
  issuesCount,
  extractedCount,
  documentCount,
}: AdminJobScrollableTabsListProps) {
  const { t } = useTranslation();

  return (
    <div className="mp-tabs-scroll-wrap">
      {tabsScroll.canScrollLeft && (
        <button
          type="button"
          className="mp-tabs-scroll-btn mp-tabs-scroll-btn--left"
          aria-label={t('adminTabsScrollLeft')}
          onClick={() => scrollTabsBy(-1)}
        >
          <span className="mp-tabs-scroll-icon" aria-hidden="true">
            <svg width="14" height="14" viewBox="0 0 16 16" fill="none">
              <path
                d="M10 3.5L5.5 8L10 12.5"
                stroke="currentColor"
                strokeWidth="1.75"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
          </span>
        </button>
      )}
      <Tabs.List
        ref={tabsListRef}
        className="mp-tabs-scroll-list"
        data-scroll-left={tabsScroll.canScrollLeft ? 'true' : undefined}
        data-scroll-right={tabsScroll.canScrollRight ? 'true' : undefined}
      >
        <Tabs.Tab value="overview" style={{ whiteSpace: 'nowrap', flexShrink: 0 }}>
          {t('adminTabOverview')}
        </Tabs.Tab>
        <Tabs.Tab
          value="pipeline"
          style={{ whiteSpace: 'nowrap', flexShrink: 0 }}
          rightSection={
            <Badge
              size="xs"
              variant="light"
              color={issuesCount > 0 ? 'red' : 'gray'}
              style={{ flexShrink: 0 }}
            >
              {stagesCount + issuesCount}
            </Badge>
          }
        >
          {t('adminTabPipeline')}
        </Tabs.Tab>
        <Tabs.Tab
          value="extracted"
          style={{ whiteSpace: 'nowrap', flexShrink: 0 }}
          rightSection={
            <Badge size="xs" variant="light" color="gray" style={{ flexShrink: 0 }}>
              {extractedCount}
            </Badge>
          }
        >
          {t('adminTabExtracted')}
        </Tabs.Tab>
        <Tabs.Tab
          value="document"
          style={{ whiteSpace: 'nowrap', flexShrink: 0 }}
          rightSection={
            <Badge size="xs" variant="light" color="gray" style={{ flexShrink: 0 }}>
              {documentCount}
            </Badge>
          }
        >
          {t('adminTabDocument')}
        </Tabs.Tab>
      </Tabs.List>
      {tabsScroll.canScrollRight && (
        <button
          type="button"
          className="mp-tabs-scroll-btn mp-tabs-scroll-btn--right"
          aria-label={t('adminTabsScrollRight')}
          onClick={() => scrollTabsBy(1)}
        >
          <span className="mp-tabs-scroll-icon" aria-hidden="true">
            <svg width="14" height="14" viewBox="0 0 16 16" fill="none">
              <path
                d="M6 3.5L10.5 8L6 12.5"
                stroke="currentColor"
                strokeWidth="1.75"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
          </span>
        </button>
      )}
    </div>
  );
}
