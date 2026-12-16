import { Badge, Group, Stack, Text } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import type { AdminBlock } from '../../../api/client';
import { ListPagination } from '../../ListPagination';
import { TruncatedText } from '../../TruncatedText';
import { useListPagination } from '../../../hooks/useListPagination';
import { BLOCKS_PER_PAGE } from './formatHelpers';

interface AdminJobBlocksPanelProps {
  blocks: AdminBlock[];
  jobId: string | null;
}

export function AdminJobBlocksPanel({ blocks, jobId }: AdminJobBlocksPanelProps) {
  const { t } = useTranslation();
  const blocksPagination = useListPagination(blocks, BLOCKS_PER_PAGE, jobId);

  return (
    <div className="mp-surface-subtle" style={{ padding: '14px' }}>
      <Stack gap="xs">
        <Group justify="space-between" align="center">
          <Text fw={600} size="sm">
            {t('adminBlocksHeading')}
          </Text>
          <Badge variant="light" color="gray" size="xs">
            {blocks.length}
          </Badge>
        </Group>
        {blocks.length === 0 ? (
          <Text size="sm" c="dimmed">
            {t('adminBlocksEmpty')}
          </Text>
        ) : (
          <>
            {blocksPagination.pageItems.map((block) => (
              <Group key={block.id} justify="space-between" align="center" wrap="wrap" gap="xs">
                <Group gap="xs" wrap="wrap" style={{ minWidth: 0 }}>
                  <Text size="sm" fw={500}>
                    {block.block_family}/{block.block_type}
                  </Text>
                  {block.extraction_route ? (
                    <Badge color="gray" variant="outline" size="xs">
                      {block.extraction_route}
                    </Badge>
                  ) : null}
                </Group>
                <TruncatedText size="xs" c="dimmed" style={{ maxWidth: 260 }}>
                  {block.raw_content ?? block.source_locator ?? ''}
                </TruncatedText>
              </Group>
            ))}
            <ListPagination
              page={blocksPagination.page}
              totalPages={blocksPagination.totalPages}
              pageSize={blocksPagination.pageSize}
              totalItems={blocksPagination.totalItems}
              onChange={blocksPagination.setPage}
              onPageSizeChange={blocksPagination.setPageSize}
              ariaLabel={t('adminBlocksHeading')}
            />
          </>
        )}
      </Stack>
    </div>
  );
}
