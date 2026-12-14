import { Badge, Button, Divider, Group, Stack, Text, Textarea } from '@mantine/core';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ListPagination } from '../ListPagination';
import { STATUS_BANNER_LONG_MS, StatusBanner } from '../StatusBanner';
import { useListPagination } from '../../hooks/useListPagination';

const EXPORTS_PER_PAGE = 5;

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
  dataSignature?: string;
  onJobUpdated?: () => void;
}

export function JobToolsPanel({
  jobId,
  isTerminal,
  busy,
  dataSignature = '',
  onJobUpdated,
}: JobToolsPanelProps) {
  const { t } = useTranslation();
  const [qualityReport, setQualityReport] = useState<QualityReport | null>(null);
  const [qualityReportSignature, setQualityReportSignature] = useState<string | null>(null);
  const [loadingQuality, setLoadingQuality] = useState(false);
  const [exportsList, setExportsList] = useState<ExportArtifact[]>([]);
  const exportsPagination = useListPagination(exportsList, EXPORTS_PER_PAGE, jobId);
  const [exporting, setExporting] = useState(false);
  const [downloadingId, setDownloadingId] = useState<string | null>(null);
  const [instructionsText, setInstructionsText] = useState('');
  const [savingInstructions, setSavingInstructions] = useState(false);
  const [refreshingFx, setRefreshingFx] = useState(false);
  const [toolNotice, setToolNotice] = useState<{
    tone: 'success' | 'error';
    message: string;
    durationMs?: number;
  } | null>(null);

  useEffect(() => {
    setQualityReport(null);
    setQualityReportSignature(null);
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
      const requestedSignature = dataSignature;
      setLoadingQuality(true);
      void fetchQualityReport(jobId)
        .then((report) => {
          if (!cancelled) {
            setQualityReport(report);
            setQualityReportSignature(requestedSignature);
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
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jobId, isTerminal]);

  const handleLoadQualityReport = () => {
    if (loadingQuality) return;
    const requestedSignature = dataSignature;
    setLoadingQuality(true);
    void fetchQualityReport(jobId)
      .then((report) => {
        setQualityReport(report);
        setQualityReportSignature(requestedSignature);
      })
      .catch(() => undefined)
      .finally(() => setLoadingQuality(false));
  };

  const isQualityReportUpToDate =
    Boolean(qualityReport) &&
    !loadingQuality &&
    isTerminal &&
    qualityReportSignature === dataSignature;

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
          durationMs: STATUS_BANNER_LONG_MS,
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
        <StatusBanner
          message={toolNotice.message}
          tone={toolNotice.tone}
          durationMs={toolNotice.durationMs}
          onDismiss={() => setToolNotice(null)}
        />
      ) : null}

      <Stack gap="xs" className="mp-surface-subtle" p="sm">
        <Group justify="space-between" align="center" wrap="wrap" gap="xs">
          <Text fw={600} size="sm">
            {t('qualityReportHeading')}
          </Text>
          {isQualityReportUpToDate ? (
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
              {qualityReport ? t('qualityReportRefresh') : t('qualityReportLoad')}
            </Button>
          )}
        </Group>
        {qualityReport ? (
          <Stack gap="xs">
            <Group gap="xs" wrap="wrap">
              <Badge variant="light" color="teal" size="sm" className="mp-summary-badge">
                {t('qualityReportApproved')}: {qualityReport.approved_cards_count}
              </Badge>
              <Badge variant="light" color="red" size="sm" className="mp-summary-badge">
                {t('qualityReportRejected')}: {qualityReport.metrics.cards?.rejected ?? 0}
              </Badge>
            </Group>
            <Group gap="xs" wrap="wrap">
              <Badge variant="outline" color="gray" size="sm" className="mp-summary-badge">
                {t('qualityReportTokens')}: {qualityReport.metrics.ai.input_tokens} /{' '}
                {qualityReport.metrics.ai.output_tokens}
              </Badge>
              <Badge variant="light" color="gray" size="sm" className="mp-summary-badge">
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
          <>
            {exportsPagination.pageItems.map((artifact) => (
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
            ))}
            <ListPagination
              page={exportsPagination.page}
              totalPages={exportsPagination.totalPages}
              pageSize={exportsPagination.pageSize}
              totalItems={exportsPagination.totalItems}
              onChange={exportsPagination.setPage}
              onPageSizeChange={exportsPagination.setPageSize}
              ariaLabel={t('exportsHeading')}
            />
          </>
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
