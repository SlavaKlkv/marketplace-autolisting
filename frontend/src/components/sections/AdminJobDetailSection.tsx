import { Badge, Button, Group, Stack, Tabs, Text } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import type {
  AdminBlock,
  AdminEvidence,
  AdminJobDetail,
  AdminPageRow,
  AdminPrice,
  QualityReport,
} from '../../api/client';
import { adminNoticeMessage, type AdminStatusNotice } from '../../hooks/useAdminWorkspace';
import { getWorkflowStatusMeta } from '../../utils/statusLabels';
import { StatusBanner } from '../StatusBanner';
import { AdminJobBlocksPanel } from './adminJobDetail/AdminJobBlocksPanel';
import { AdminJobDetailHeader } from './adminJobDetail/AdminJobDetailHeader';
import { AdminJobEvidencePanel } from './adminJobDetail/AdminJobEvidencePanel';
import { AdminJobIssuesPanel } from './adminJobDetail/AdminJobIssuesPanel';
import { AdminJobOverviewTab } from './adminJobDetail/AdminJobOverviewTab';
import { AdminJobPagesPanel } from './adminJobDetail/AdminJobPagesPanel';
import { AdminJobPricesPanel } from './adminJobDetail/AdminJobPricesPanel';
import { AdminJobScrollableTabsList } from './adminJobDetail/AdminJobScrollableTabsList';
import { AdminJobStagesPanel } from './adminJobDetail/AdminJobStagesPanel';
import { hasRestartableFailedStages } from './adminJobDetail/formatHelpers';
import { useAdminJobTabsScroll } from './adminJobDetail/useAdminJobTabsScroll';

interface AdminJobDetailSectionProps {
  detail: AdminJobDetail | null;
  evidence: AdminEvidence[];
  prices: AdminPrice[];
  pages?: AdminPageRow[];
  blocks?: AdminBlock[];
  qualityReport?: QualityReport | null;
  busy: boolean;
  /** Идёт именно повтор ошибочных шагов — спиннер показывает только эта кнопка. */
  restarting?: boolean;
  /** Идёт снятие архива — спиннер показывает кнопка «Разархивировать». */
  restoring?: boolean;
  status?: AdminStatusNotice | null;
  onDismissStatus?: () => void;
  onRestart: () => void;
  onRestore?: (jobId: string) => void;
  onOpenInWizard?: (jobId: string) => void;
  embedded?: boolean;
  onCollapse?: () => void;
}

export function AdminJobDetailSection({
  detail,
  evidence,
  prices,
  pages = [],
  blocks = [],
  qualityReport = null,
  busy,
  restarting = false,
  restoring = false,
  status = null,
  onDismissStatus,
  onRestart,
  onRestore,
  onOpenInWizard,
  embedded = false,
  onCollapse,
}: AdminJobDetailSectionProps) {
  const { t } = useTranslation();
  const jobId = detail?.job.id ?? null;
  const aiModels = detail?.ai_models ?? [];
  const stages = detail?.stages ?? [];
  const issues = detail?.issues ?? [];

  const { tabsListRef, tabsScroll, scrollTabsBy } = useAdminJobTabsScroll(jobId);

  if (!detail) {
    return null;
  }

  const wfMeta = getWorkflowStatusMeta(detail.job.workflow_status, t);
  const isArchived = Boolean(detail.job.archived_at);
  // Архивная загрузка доступна только для чтения; действия требуют явного «Разархивировать».
  const canRestart = hasRestartableFailedStages(detail.stages);
  const actionButtons = (
    <Group gap="xs" wrap="wrap">
      {isArchived && onRestore ? (
        <Button
          color="blue"
          variant="light"
          size="xs"
          loading={restoring}
          disabled={busy}
          onClick={() => onRestore(detail.job.id)}
        >
          {t('adminRestoreJob')}
        </Button>
      ) : null}
      {onOpenInWizard ? (
        <Button
          variant="default"
          size="xs"
          disabled={isArchived}
          onClick={() => {
            onOpenInWizard(detail.job.id);
          }}
        >
          {t('adminOpenInWizard')}
        </Button>
      ) : null}
      {canRestart ? (
        <Button
          color="orange"
          variant="light"
          size="xs"
          loading={restarting}
          disabled={busy || isArchived}
          onClick={onRestart}
        >
          {t('adminRestartFailed')}
        </Button>
      ) : null}
    </Group>
  );

  const content = (
    <Stack gap="md">
      {onCollapse ? (
        <Group justify="flex-start">
          <Button variant="subtle" color="gray" size="sm" onClick={onCollapse}>
            ← {t('adminBackToJobs')}
          </Button>
        </Group>
      ) : null}
      <AdminJobDetailHeader
        detail={detail}
        wfLabel={wfMeta.label}
        wfColor={wfMeta.color}
        embedded={embedded}
        archived={isArchived}
        actions={actionButtons}
      />
      {isArchived ? (
        <Text size="xs" c="dimmed">
          {t('adminArchivedHint')}
        </Text>
      ) : null}

      {status && onDismissStatus ? (
        <StatusBanner
          message={adminNoticeMessage(status)}
          tone={status.tone}
          onDismiss={onDismissStatus}
        />
      ) : null}

      <Group gap="xs" wrap="wrap">
        {Object.entries(detail.counts).map(([key, value]) => (
          <Badge key={key} variant="light" color="gray" size="sm">
            {key}: {value}
          </Badge>
        ))}
        <Badge variant="outline" color="gray" size="sm">
          {t('adminAiCallsLabel', { count: detail.ai_usage_calls })}
        </Badge>
      </Group>

      <Tabs defaultValue="overview" keepMounted={false}>
        <AdminJobScrollableTabsList
          tabsListRef={tabsListRef}
          tabsScroll={tabsScroll}
          scrollTabsBy={scrollTabsBy}
          stagesCount={stages.length}
          issuesCount={issues.length}
          extractedCount={prices.length + evidence.length}
          documentCount={pages.length + blocks.length}
        />

        <AdminJobOverviewTab qualityReport={qualityReport} aiModels={aiModels} />

        <Tabs.Panel value="pipeline" pt="sm">
          <Stack gap="md">
            <AdminJobStagesPanel stages={stages} jobId={jobId} />
            <AdminJobIssuesPanel issues={issues} jobId={jobId} />
          </Stack>
        </Tabs.Panel>

        <Tabs.Panel value="extracted" pt="sm">
          <Stack gap="md">
            <AdminJobEvidencePanel evidence={evidence} jobId={jobId} />
            <AdminJobPricesPanel prices={prices} jobId={jobId} />
          </Stack>
        </Tabs.Panel>

        <Tabs.Panel value="document" pt="sm">
          <Stack gap="md">
            <AdminJobPagesPanel pages={pages} jobId={jobId} />
            <AdminJobBlocksPanel blocks={blocks} jobId={jobId} />
          </Stack>
        </Tabs.Panel>
      </Tabs>
    </Stack>
  );

  if (embedded) {
    return (
      <div style={{ borderTop: '1px solid var(--border)', paddingTop: '12px' }}>{content}</div>
    );
  }

  return (
    <div className="mp-surface" style={{ padding: '24px' }}>
      {content}
    </div>
  );
}
