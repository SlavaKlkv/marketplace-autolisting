import { Badge, Group, Stack, Text } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import type { AdminEvidence } from '../../../api/client';
import { getStatusColor } from '../../../utils/statusLabels';
import { ListPagination } from '../../ListPagination';
import { useListPagination } from '../../../hooks/useListPagination';
import { EVIDENCE_PER_PAGE } from './formatHelpers';

interface AdminJobEvidencePanelProps {
  evidence: AdminEvidence[];
  jobId: string | null;
}

export function AdminJobEvidencePanel({ evidence, jobId }: AdminJobEvidencePanelProps) {
  const { t } = useTranslation();
  const evidencePagination = useListPagination(evidence, EVIDENCE_PER_PAGE, jobId);

  return (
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
          <>
            {evidencePagination.pageItems.map((item) => (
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
            ))}
            <ListPagination
              page={evidencePagination.page}
              totalPages={evidencePagination.totalPages}
              pageSize={evidencePagination.pageSize}
              totalItems={evidencePagination.totalItems}
              onChange={evidencePagination.setPage}
              onPageSizeChange={evidencePagination.setPageSize}
              ariaLabel={t('adminEvidenceHeading')}
            />
          </>
        )}
      </Stack>
    </div>
  );
}
