import { Badge, Button, Card, Group, Stack, Text, TextInput, Title } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import type { AdminEvidence, AdminJobDetail, AdminPrice } from '../../api/client';

interface AdminJobDetailSectionProps {
  detail: AdminJobDetail | null;
  evidence: AdminEvidence[];
  prices: AdminPrice[];
  selectedJobId: string | null;
  onSelectedJobIdChange: (jobId: string | null) => void;
  busy: boolean;
  onOpenJob: (jobId: string) => void;
  onRestart: () => void;
}

export function AdminJobDetailSection({
  detail,
  evidence,
  prices,
  selectedJobId,
  onSelectedJobIdChange,
  busy,
  onOpenJob,
  onRestart,
}: AdminJobDetailSectionProps) {
  const { t } = useTranslation();

  if (!detail) {
    return (
      <TextInput
        label={t('adminJobIdLabel')}
        placeholder={t('jobIdPlaceholder')}
        value={selectedJobId ?? ''}
        onChange={(event) => onSelectedJobIdChange(event.currentTarget.value || null)}
        rightSectionWidth={96}
        rightSection={
          <Button
            size="compact-sm"
            disabled={!selectedJobId}
            onClick={() => selectedJobId && onOpenJob(selectedJobId)}
          >
            {t('adminOpenJob')}
          </Button>
        }
      />
    );
  }

  return (
    <Card withBorder radius="md" padding="lg">
      <Stack gap="md">
        <Group justify="space-between">
          <div>
            <Title order={3}>{t('adminJobDetailHeading')}</Title>
            <Text size="sm" c="dimmed">
              {detail.job.id}
            </Text>
          </div>
          <Button color="orange" variant="light" loading={busy} onClick={onRestart}>
            {t('adminRestartFailed')}
          </Button>
        </Group>

        <Group gap="xs">
          {Object.entries(detail.counts).map(([key, value]) => (
            <Badge key={key} variant="light">
              {key}: {value}
            </Badge>
          ))}
          <Badge variant="outline">AI calls: {detail.ai_usage_calls}</Badge>
        </Group>

        <Stack gap="xs">
          <Text fw={600}>{t('adminStagesHeading')}</Text>
          {detail.stages.map((stage) => (
            <Text key={stage.id} size="sm">
              {stage.stage_name} · {stage.status} · attempt {stage.attempt}
              {stage.error_code ? ` · ${stage.error_code}` : ''}
            </Text>
          ))}
        </Stack>

        <Stack gap="xs">
          <Text fw={600}>{t('adminIssuesHeading')}</Text>
          {detail.issues.length === 0 ? (
            <Text size="sm" c="dimmed">
              {t('adminIssuesEmpty')}
            </Text>
          ) : (
            detail.issues.map((issue) => (
              <Text key={issue.id} size="sm" c={issue.severity === 'ERROR' ? 'red' : undefined}>
                [{issue.severity}] {issue.code}: {issue.message}
              </Text>
            ))
          )}
        </Stack>

        <Stack gap="xs">
          <Text fw={600}>{t('adminEvidenceHeading')}</Text>
          {evidence.slice(0, 12).map((item) => (
            <Text key={item.id} size="sm">
              {item.target_field} · {item.association_status} · {item.source_type} ·{' '}
              {item.normalized_candidate ?? item.raw_value ?? '—'}
            </Text>
          ))}
        </Stack>

        <Stack gap="xs">
          <Text fw={600}>{t('adminPricesHeading')}</Text>
          {prices.length === 0 ? (
            <Text size="sm" c="dimmed">
              {t('adminPricesEmpty')}
            </Text>
          ) : (
            prices.map((price) => (
              <Text key={price.id} size="sm">
                {price.amount ?? '—'} {price.currency_code ?? ''} · scope_confirmed=
                {String(price.scope_confirmed)}
              </Text>
            ))
          )}
        </Stack>
      </Stack>
    </Card>
  );
}
