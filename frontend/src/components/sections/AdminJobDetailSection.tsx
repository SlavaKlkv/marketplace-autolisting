import { Badge, Button, Group, Stack, Text, Title } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import type { AdminEvidence, AdminJobDetail, AdminPrice, AdminStageRun } from '../../api/client';
import { getStatusColor, getWorkflowStatusMeta } from '../../utils/statusLabels';

function hasRestartableFailedStages(stages: AdminStageRun[]): boolean {
  const latestByKey = new Map<string, AdminStageRun>();
  for (const stage of stages) {
    const key = `${stage.stage_name}:${stage.source_document_id ?? ''}:${stage.page_id ?? ''}`;
    const existing = latestByKey.get(key);
    if (!existing || stage.attempt > existing.attempt) {
      latestByKey.set(key, stage);
    }
  }
  for (const stage of latestByKey.values()) {
    if (stage.status.toUpperCase() === 'FAILED') {
      return true;
    }
  }
  return false;
}

interface AdminJobDetailSectionProps {
  detail: AdminJobDetail | null;
  evidence: AdminEvidence[];
  prices: AdminPrice[];
  busy: boolean;
  onRestart: () => void;
  embedded?: boolean;
  onCollapse?: () => void;
}

export function AdminJobDetailSection({
  detail,
  evidence,
  prices,
  busy,
  onRestart,
  embedded = false,
  onCollapse,
}: AdminJobDetailSectionProps) {
  const { t } = useTranslation();

  if (!detail) {
    return null;
  }

  const wfMeta = getWorkflowStatusMeta(detail.job.workflow_status, t);
  const canRestart = hasRestartableFailedStages(detail.stages);
  const restartButton = canRestart ? (
    <Button color="orange" variant="light" size="xs" loading={busy} onClick={onRestart}>
      {t('adminRestartFailed')}
    </Button>
  ) : null;

  const content = (
    <Stack gap="md">
      {embedded ? (
        <Group justify="space-between" align="center" wrap="wrap" gap="xs">
          <Title order={4} size="h5">
            {t('adminJobDetailHeading')}
          </Title>
          {restartButton}
        </Group>
      ) : (
        <Group justify="space-between" align="flex-start" wrap="wrap" gap="sm">
          <Stack gap={4} style={{ minWidth: 0, flex: 1 }}>
            <Group gap="xs" align="center" wrap="wrap">
              <Title order={3} size="h4">
                {t('adminJobDetailHeading')}
              </Title>
              <Badge color={wfMeta.color} variant="light" size="sm">
                {wfMeta.label}
              </Badge>
            </Group>
            <Text size="xs" c="dimmed" ff="monospace" style={{ wordBreak: 'break-all' }}>
              {detail.job.id}
            </Text>
          </Stack>

          {restartButton}
        </Group>
      )}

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

      <div className="mp-surface-subtle" style={{ padding: '14px' }}>
        <Stack gap="xs">
          <Group justify="space-between" align="center">
            <Text fw={600} size="sm">
              {t('adminStagesHeading')}
            </Text>
            <Badge variant="light" color="gray" size="xs">
              {detail.stages.length}
            </Badge>
          </Group>
          {detail.stages.length === 0 ? (
            <Text size="sm" c="dimmed">
              {t('adminStagesEmpty')}
            </Text>
          ) : (
            detail.stages.map((stage) => (
              <Group key={stage.id} justify="space-between" align="center" wrap="wrap" gap="xs">
                <Group gap="xs" wrap="wrap" style={{ minWidth: 0 }}>
                  <Text size="sm" fw={500}>
                    {stage.stage_name}
                  </Text>
                  <Badge color={getStatusColor(stage.status)} variant="light" size="xs">
                    {stage.status}
                  </Badge>
                  {stage.error_code ? (
                    <Badge color="red" variant="outline" size="xs">
                      {stage.error_code}
                    </Badge>
                  ) : null}
                </Group>
                <Text size="xs" c="dimmed">
                  {t('adminAttemptLabel', { count: stage.attempt })}
                </Text>
              </Group>
            ))
          )}
        </Stack>
      </div>

      <div className="mp-surface-subtle" style={{ padding: '14px' }}>
        <Stack gap="xs">
          <Group justify="space-between" align="center">
            <Text fw={600} size="sm">
              {t('adminIssuesHeading')}
            </Text>
            <Badge variant="light" color={detail.issues.length > 0 ? 'red' : 'gray'} size="xs">
              {detail.issues.length}
            </Badge>
          </Group>
          {detail.issues.length === 0 ? (
            <Text size="sm" c="dimmed">
              {t('adminIssuesEmpty')}
            </Text>
          ) : (
            detail.issues.map((issue) => (
              <Group key={issue.id} align="flex-start" gap="xs" wrap="wrap">
                <Badge color={getStatusColor(issue.severity)} variant="light" size="xs">
                  {issue.severity}
                </Badge>
                <Text
                  size="sm"
                  c={issue.severity === 'ERROR' ? 'red' : undefined}
                  style={{ flex: 1, minWidth: 0, wordBreak: 'break-word' }}
                >
                  {issue.code}: {issue.message}
                </Text>
              </Group>
            ))
          )}
        </Stack>
      </div>

      <div className="mp-surface-subtle" style={{ padding: '14px' }}>
        <Stack gap="xs">
          <Group justify="space-between" align="center">
            <Text fw={600} size="sm">
              {t('adminEvidenceHeading')}
            </Text>
            <Badge variant="light" color="gray" size="xs">
              {evidence.length}
            </Badge>
          </Group>
          {evidence.length === 0 ? (
            <Text size="sm" c="dimmed">
              {t('adminEvidenceEmpty')}
            </Text>
          ) : (
            evidence.slice(0, 12).map((item) => (
              <Group key={item.id} justify="space-between" align="center" wrap="wrap" gap="xs">
                <Group gap="xs" wrap="wrap" style={{ minWidth: 0 }}>
                  <Text size="sm" fw={500}>
                    {item.target_field}
                  </Text>
                  <Badge color={getStatusColor(item.association_status)} variant="light" size="xs">
                    {item.association_status}
                  </Badge>
                  <Badge color="gray" variant="outline" size="xs">
                    {item.source_type}
                  </Badge>
                </Group>
                <Text size="xs" c="dimmed" style={{ wordBreak: 'break-word' }}>
                  {item.normalized_candidate ?? item.raw_value ?? '—'}
                </Text>
              </Group>
            ))
          )}
        </Stack>
      </div>

      <div className="mp-surface-subtle" style={{ padding: '14px' }}>
        <Stack gap="xs">
          <Group justify="space-between" align="center">
            <Text fw={600} size="sm">
              {t('adminPricesHeading')}
            </Text>
            <Badge variant="light" color="gray" size="xs">
              {prices.length}
            </Badge>
          </Group>
          {prices.length === 0 ? (
            <Text size="sm" c="dimmed">
              {t('adminPricesEmpty')}
            </Text>
          ) : (
            prices.map((price) => (
              <Group key={price.id} justify="space-between" align="center" wrap="wrap" gap="xs">
                <Text size="sm" fw={500}>
                  {price.amount ?? '—'} {price.currency_code ?? ''}
                </Text>
                <Badge color={price.scope_confirmed ? 'teal' : 'yellow'} variant="light" size="xs">
                  {price.scope_confirmed ? t('adminScopeConfirmed') : t('adminScopeUnconfirmed')}
                </Badge>
              </Group>
            ))
          )}
        </Stack>
      </div>

      {onCollapse ? (
        <Button variant="default" size="xs" fullWidth onClick={onCollapse}>
          {t('adminCollapseJob')}
        </Button>
      ) : null}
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
