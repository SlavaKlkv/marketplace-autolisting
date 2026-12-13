import { Alert, Badge, Button, Divider, Group, Stack, Text, Textarea } from '@mantine/core';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import {
  createExport,
  fetchExports,
  fetchQualityReport,
  getExportDownloadUrl,
  refreshJobFxSnapshot,
  updateJobInstructions,
  type ExportArtifact,
  type QualityReport,
} from '../../api/client';

interface JobToolsPanelProps {
  jobId: string;
  isTerminal: boolean;
  busy: boolean;
  onJobUpdated?: () => void;
}

export function JobToolsPanel({ jobId, isTerminal, busy, onJobUpdated }: JobToolsPanelProps) {
  const { t } = useTranslation();
  const [qualityReport, setQualityReport] = useState<QualityReport | null>(null);
  const [loadingQuality, setLoadingQuality] = useState(false);
  const [exportsList, setExportsList] = useState<ExportArtifact[]>([]);
  const [exporting, setExporting] = useState(false);
  const [downloadingId, setDownloadingId] = useState<string | null>(null);
  const [instructionsText, setInstructionsText] = useState('');
  const [savingInstructions, setSavingInstructions] = useState(false);
  const [refreshingFx, setRefreshingFx] = useState(false);
  const [toolNotice, setToolNotice] = useState<{
    tone: 'success' | 'error';
    message: string;
  } | null>(null);

  useEffect(() => {
    if (!toolNotice) {
      return undefined;
    }
    const timer = window.setTimeout(() => {
      setToolNotice(null);
    }, 5000);
    return () => window.clearTimeout(timer);
  }, [toolNotice]);

  useEffect(() => {
    setQualityReport(null);
    setExportsList([]);
    setToolNotice(null);
    let cancelled = false;
    void fetchExports(jobId)
      .then((items) => {
        if (!cancelled) {
          setExportsList(items);
        }
      })
      .catch(() => undefined);
    if (isTerminal) {
      setLoadingQuality(true);
      void fetchQualityReport(jobId)
        .then((report) => {
          if (!cancelled) {
            setQualityReport(report);
          }
        })
        .catch(() => undefined)
        .finally(() => {
          if (!cancelled) {
            setLoadingQuality(false);
          }
        });
    }
    return () => {
      cancelled = true;
    };
  }, [jobId, isTerminal]);

  const handleLoadQualityReport = () => {
    if (loadingQuality) return;
    setLoadingQuality(true);
    void fetchQualityReport(jobId)
      .then((report) => setQualityReport(report))
      .catch(() => undefined)
      .finally(() => setLoadingQuality(false));
  };

  const handleCreateExport = () => {
    if (exporting) return;
    const hadExports = exportsList.length > 0;
    setExporting(true);
    setToolNotice(null);
    void createExport({ job_id: jobId })
      .then(async (res) => {
        const refreshed = await fetchExports(jobId).catch(() => res.artifacts);
        setExportsList(refreshed);
        if (res.reused) {
          setToolNotice({ tone: 'success', message: t('exportsUpToDate') });
        } else {
          setToolNotice({
            tone: 'success',
            message: hadExports ? t('exportsUpdated') : t('exportsCreated'),
          });
        }
      })
      .catch(() => {
        setToolNotice({ tone: 'error', message: t('exportsError') });
      })
      .finally(() => setExporting(false));
  };

  const handleDownloadExport = (artifactId: string) => {
    if (downloadingId) return;
    setDownloadingId(artifactId);
    void getExportDownloadUrl(artifactId)
      .then((res) => {
        if (res.download_url) {
          window.open(res.download_url, '_blank', 'noopener,noreferrer');
        }
      })
      .catch(() => undefined)
      .finally(() => setDownloadingId(null));
  };

  const handleSaveInstructions = () => {
    if (!instructionsText.trim() || savingInstructions) return;
    setSavingInstructions(true);
    setToolNotice(null);
    void updateJobInstructions(jobId, instructionsText.trim())
      .then(() => {
        setToolNotice({ tone: 'success', message: t('instructionsSaved') });
        onJobUpdated?.();
      })
      .catch(() => undefined)
      .finally(() => setSavingInstructions(false));
  };

  const handleRefreshFx = () => {
    if (refreshingFx) return;
    setRefreshingFx(true);
    setToolNotice(null);
    void refreshJobFxSnapshot(jobId)
      .then((res) => {
        setToolNotice({
          tone: 'success',
          message: t('fxRefreshed', { newVersions: res.new_versions, unchanged: res.unchanged }),
        });
        onJobUpdated?.();
      })
      .catch(() => {
        setToolNotice({ tone: 'error', message: t('fxRefreshError') });
      })
      .finally(() => setRefreshingFx(false));
  };

  return (
    <>
      <Divider />
      {toolNotice ? (
        <Alert
          color={toolNotice.tone === 'error' ? 'red' : 'teal'}
          variant="light"
          withCloseButton
          onClose={() => setToolNotice(null)}
          styles={{
            wrapper: { alignItems: 'center' },
            closeButton: { alignSelf: 'center' },
          }}
        >
          {toolNotice.message}
        </Alert>
      ) : null}

      <Stack gap="xs" className="mp-surface-subtle" p="sm">
        <Group justify="space-between" align="center" wrap="wrap" gap="xs">
          <Text fw={600} size="sm">
            {t('qualityReportHeading')}
          </Text>
          {qualityReport && !loadingQuality ? (
            <Text size="xs" c="dimmed">
              {t('qualityReportUpToDate')}
            </Text>
          ) : (
            <Button
              size="xs"
              variant="default"
              loading={loadingQuality}
              onClick={handleLoadQualityReport}
            >
              {t('qualityReportLoad')}
            </Button>
          )}
        </Group>
        {qualityReport ? (
          <Stack gap="xs">
            <Group gap="xs" wrap="nowrap">
              <Badge variant="light" color="teal" size="sm">
                {t('qualityReportApproved')}: {qualityReport.approved_cards_count}
              </Badge>
              <Badge variant="light" color="red" size="sm">
                {t('qualityReportRejected')}: {qualityReport.metrics.cards?.rejected ?? 0}
              </Badge>
            </Group>
            <Group gap="xs" wrap="nowrap">
              <Badge variant="outline" color="gray" size="sm">
                {t('qualityReportTokens')}: {qualityReport.metrics.ai.input_tokens} /{' '}
                {qualityReport.metrics.ai.output_tokens}
              </Badge>
              <Badge variant="light" color="gray" size="sm">
                {t('qualityReportAiCost')}:{' '}
                {(() => {
                  const aiCostRaw =
                    qualityReport.ai_cost_actual ?? qualityReport.ai_cost_estimated ?? null;
                  if (aiCostRaw === null) {
                    return '—';
                  }
                  return `${aiCostRaw} ${qualityReport.ai_cost_currency}`;
                })()}
              </Badge>
            </Group>
          </Stack>
        ) : null}
      </Stack>

      <Stack gap="xs" className="mp-surface-subtle" p="sm">
        <Group justify="space-between" align="center" wrap="wrap" gap="xs">
          <Text fw={600} size="sm">
            {t('exportsHeading')}
          </Text>
          <Button
            size="xs"
            variant="default"
            loading={exporting}
            disabled={busy}
            onClick={handleCreateExport}
          >
            {exportsList.length > 0 ? t('exportsRefresh') : t('exportsRun')}
          </Button>
        </Group>
        {exportsList.length === 0 ? (
          <Text size="xs" c="dimmed">
            {t('exportsEmpty')}
          </Text>
        ) : (
          exportsList.map((artifact) => (
            <Group key={artifact.id} justify="space-between" align="center" gap="xs">
              <Group gap="xs">
                <Badge size="xs" variant="light">
                  {artifact.format}
                </Badge>
                <Text size="xs">{artifact.template_code}</Text>
                {artifact.created_at ? (
                  <Text size="xs" c="dimmed">
                    {new Date(artifact.created_at).toLocaleString()}
                  </Text>
                ) : null}
              </Group>
              <Button
                size="compact-xs"
                variant="default"
                loading={downloadingId === artifact.id}
                onClick={() => handleDownloadExport(artifact.id)}
              >
                {t('exportsDownload')}
              </Button>
            </Group>
          ))
        )}
      </Stack>

      <Stack gap="xs" className="mp-surface-subtle" p="sm">
        <Text fw={600} size="sm">
          {t('instructionsEditHeading')}
        </Text>
        <Textarea
          size="xs"
          minRows={2}
          placeholder={t('instructionsEditPlaceholder')}
          value={instructionsText}
          onChange={(event) => setInstructionsText(event.currentTarget.value)}
        />
        <Group justify="space-between" align="center" wrap="wrap" gap="xs">
          <Button
            size="xs"
            variant="default"
            disabled={!instructionsText.trim() || busy}
            loading={savingInstructions}
            onClick={handleSaveInstructions}
          >
            {t('instructionsSave')}
          </Button>
          <Button
            size="xs"
            variant="default"
            disabled={busy}
            loading={refreshingFx}
            onClick={handleRefreshFx}
          >
            {t('fxRefreshButton')}
          </Button>
        </Group>
      </Stack>
    </>
  );
}
