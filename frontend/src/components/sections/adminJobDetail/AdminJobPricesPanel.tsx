import { Badge, Group, Stack, Text } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import type { AdminPrice } from '../../../api/client';
import { ListPagination } from '../../ListPagination';
import { useListPagination } from '../../../hooks/useListPagination';
import { PRICES_PER_PAGE } from './formatHelpers';
import { formatMoneyAmount } from '../../../utils/moneyAmount';

interface AdminJobPricesPanelProps {
  prices: AdminPrice[];
  jobId: string | null;
}

export function AdminJobPricesPanel({ prices, jobId }: AdminJobPricesPanelProps) {
  const { t } = useTranslation();
  const pricesPagination = useListPagination(prices, PRICES_PER_PAGE, jobId);

  return (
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
          <>
            {pricesPagination.pageItems.map((price) => (
              <Group key={price.id} justify="space-between" align="center" wrap="wrap" gap="xs">
                <Text size="sm" fw={500}>
                  {price.amount ? formatMoneyAmount(price.amount, price.currency_code) : '—'}
                  {price.currency_code ? ` ${price.currency_code}` : ''}
                </Text>
                <Badge color={price.scope_confirmed ? 'teal' : 'yellow'} variant="light" size="xs">
                  {price.scope_confirmed ? t('adminScopeConfirmed') : t('adminScopeUnconfirmed')}
                </Badge>
              </Group>
            ))}
            <ListPagination
              page={pricesPagination.page}
              totalPages={pricesPagination.totalPages}
              pageSize={pricesPagination.pageSize}
              totalItems={pricesPagination.totalItems}
              onChange={pricesPagination.setPage}
              onPageSizeChange={pricesPagination.setPageSize}
              ariaLabel={t('adminPricesHeading')}
            />
          </>
        )}
      </Stack>
    </div>
  );
}
