import { useState } from 'react';
import {
  Badge,
  Button,
  Card,
  Group,
  PasswordInput,
  Stack,
  Text,
  TextInput,
  Title,
} from '@mantine/core';
import { useTranslation } from 'react-i18next';

import {
  ApiError,
  fetchAdminEvidence,
  fetchAdminJob,
  fetchAdminJobs,
  fetchAdminPrices,
  restartFailedScope,
  type AdminEvidence,
  type AdminJobDetail,
  type AdminJobRow,
  type AdminPrice,
} from '../api/client';

export function AdminPage() {
  const { t } = useTranslation();
  const [token, setToken] = useState('');
  const [jobs, setJobs] = useState<AdminJobRow[]>([]);
  const [selectedJobId, setSelectedJobId] = useState<string | null>(null);
  const [detail, setDetail] = useState<AdminJobDetail | null>(null);
  const [evidence, setEvidence] = useState<AdminEvidence[]>([]);
  const [prices, setPrices] = useState<AdminPrice[]>([]);
  const [status, setStatus] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const auth = { token: token || undefined };

  const loadJobs = async () => {
    setBusy(true);
    setStatus(null);
    try {
      const rows = await fetchAdminJobs(auth);
      setJobs(rows);
      setStatus(t('adminJobsLoaded', { count: rows.length }));
    } catch (error) {
      setStatus(error instanceof ApiError ? error.message : t('adminLoadFailed'));
    } finally {
      setBusy(false);
    }
  };

  const openJob = async (jobId: string) => {
    setBusy(true);
    setStatus(null);
    try {
      const [nextDetail, nextEvidence, nextPrices] = await Promise.all([
        fetchAdminJob(jobId, auth),
        fetchAdminEvidence(jobId, auth),
        fetchAdminPrices(jobId, auth),
      ]);
      setSelectedJobId(jobId);
      setDetail(nextDetail);
      setEvidence(nextEvidence);
      setPrices(nextPrices);
    } catch (error) {
      setStatus(error instanceof ApiError ? error.message : t('adminLoadFailed'));
    } finally {
      setBusy(false);
    }
  };

  const restart = async () => {
    if (!selectedJobId) {
      return;
    }
    setBusy(true);
    setStatus(null);
    try {
      const result = await restartFailedScope(selectedJobId, { scope: 'failed' }, auth);
      setStatus(t('adminRestarted', { count: result.restarted.length }));
      await openJob(selectedJobId);
    } catch (error) {
      setStatus(error instanceof ApiError ? error.message : t('adminLoadFailed'));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Stack gap="md">
      <Card withBorder radius="md" padding="lg">
        <Stack gap="sm">
          <Title order={2}>{t('adminHeading')}</Title>
          <Text size="sm" c="dimmed">
            {t('adminDescription')}
          </Text>
          <PasswordInput
            label={t('adminTokenLabel')}
            placeholder={t('adminTokenPlaceholder')}
            value={token}
            onChange={(event) => setToken(event.currentTarget.value)}
          />
          <Button loading={busy} onClick={() => void loadJobs()}>
            {t('adminLoadJobs')}
          </Button>
        </Stack>
      </Card>

      <Card withBorder radius="md" padding="lg">
        <Stack gap="sm">
          <Title order={3}>{t('adminJobsHeading')}</Title>
          {jobs.length === 0 ? (
            <Text size="sm" c="dimmed">
              {t('adminJobsEmpty')}
            </Text>
          ) : (
            jobs.map((job) => (
              <Group key={job.id} justify="space-between">
                <div>
                  <Text size="sm" fw={600}>
                    {job.id}
                  </Text>
                  <Text size="xs" c="dimmed">
                    {job.workflow_status} · {job.processing_outcome}
                  </Text>
                </div>
                <Button size="xs" variant="light" onClick={() => void openJob(job.id)}>
                  {t('adminOpenJob')}
                </Button>
              </Group>
            ))
          )}
        </Stack>
      </Card>

      {detail ? (
        <Card withBorder radius="md" padding="lg">
          <Stack gap="md">
            <Group justify="space-between">
              <div>
                <Title order={3}>{t('adminJobDetailHeading')}</Title>
                <Text size="sm" c="dimmed">
                  {detail.job.id}
                </Text>
              </div>
              <Button color="orange" variant="light" loading={busy} onClick={() => void restart()}>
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
      ) : (
        <TextInput
          label={t('adminJobIdLabel')}
          placeholder={t('jobIdPlaceholder')}
          value={selectedJobId ?? ''}
          onChange={(event) => setSelectedJobId(event.currentTarget.value || null)}
          rightSectionWidth={96}
          rightSection={
            <Button
              size="compact-sm"
              disabled={!selectedJobId}
              onClick={() => selectedJobId && void openJob(selectedJobId)}
            >
              {t('adminOpenJob')}
            </Button>
          }
        />
      )}

      {status ? (
        <Text size="sm" c="dimmed">
          {status}
        </Text>
      ) : null}
    </Stack>
  );
}
