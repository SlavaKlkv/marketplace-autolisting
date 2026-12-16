import { Badge, Group, Stack, Text } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import type { AdminPageRow } from '../../../api/client';
import { getStatusColor } from '../../../utils/statusLabels';
import { ListPagination } from '../../ListPagination';
import { useListPagination } from '../../../hooks/useListPagination';
import { PAGES_PER_PAGE } from './formatHelpers';

interface AdminJobPagesPanelProps {
  pages: AdminPageRow[];
  jobId: string | null;
}

export function AdminJobPagesPanel({ pages, jobId }: AdminJobPagesPanelProps) {
  const { t } = useTranslation();
  const pagesPagination = useListPagination(pages, PAGES_PER_PAGE, jobId);

  return (
    <div className="mp-surface-subtle" style={{ padding: '14px' }}>
      <Stack gap="xs">
        <Group justify="space-between" align="center">
          <Text fw={600} size="sm">
            {t('adminPagesHeading')}
          </Text>
          <Badge variant="light" color="gray" size="xs">
            {pages.length}
          </Badge>
        </Group>
        {pages.length === 0 ? (
          <Text size="sm" c="dimmed">
            {t('adminPagesEmpty')}
          </Text>
        ) : (
          <>
            {pagesPagination.pageItems.map((pageRow) => (
              <Group key={pageRow.id} justify="space-between" align="center" wrap="wrap" gap="xs">
                <Group gap="xs" wrap="wrap" style={{ minWidth: 0 }}>
                  <Text size="sm" fw={500}>
                    #{pageRow.page_number}
                  </Text>
                  <Badge
                    color={getStatusColor(pageRow.processing_status)}
                    variant="light"
                    size="xs"
                  >
                    {pageRow.processing_status}
                  </Badge>
                  {pageRow.page_role ? (
                    <Badge color="gray" variant="outline" size="xs">
                      {pageRow.page_role}
                    </Badge>
                  ) : null}
                </Group>
                <Text size="xs" c="dimmed" ff="monospace">
                  {pageRow.source_locator}
                </Text>
              </Group>
            ))}
            <ListPagination
              page={pagesPagination.page}
              totalPages={pagesPagination.totalPages}
              pageSize={pagesPagination.pageSize}
              totalItems={pagesPagination.totalItems}
              onChange={pagesPagination.setPage}
              onPageSizeChange={pagesPagination.setPageSize}
              ariaLabel={t('adminPagesHeading')}
            />
          </>
        )}
      </Stack>
    </div>
  );
}
