import { Badge, Group, Stack, Text } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import type { AdminStageRun } from '../../../api/client';
import { getStatusColor } from '../../../utils/statusLabels';
import { ListPagination } from '../../ListPagination';
import { useListPagination } from '../../../hooks/useListPagination';
import { STAGES_PER_PAGE } from './formatHelpers';

interface AdminJobStagesPanelProps {
  stages: AdminStageRun[];
  jobId: string | null;
}

export function AdminJobStagesPanel({ stages, jobId }: AdminJobStagesPanelProps) {
  const { t } = useTranslation();
  const stagesPagination = useListPagination(stages, STAGES_PER_PAGE, jobId);

  return (
    <div className="mp-surface-subtle" style={{ padding: '14px' }}>
      <Stack gap="xs">
        <Group justify="space-between" align="center">
          <Text fw={600} size="sm">
            {t('adminStagesHeading')}
          </Text>
          <Badge variant="light" color="gray" size="xs">
            {stages.length}
          </Badge>
        </Group>
        {stages.length === 0 ? (
          <Text size="sm" c="dimmed">
            {t('adminStagesEmpty')}
          </Text>
        ) : (
          <>
            {stagesPagination.pageItems.map((stage) => (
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
            ))}
            <ListPagination
              page={stagesPagination.page}
              totalPages={stagesPagination.totalPages}
              pageSize={stagesPagination.pageSize}
              totalItems={stagesPagination.totalItems}
              onChange={stagesPagination.setPage}
              onPageSizeChange={stagesPagination.setPageSize}
              ariaLabel={t('adminStagesHeading')}
            />
          </>
        )}
      </Stack>
    </div>
  );
}
