import { useState } from 'react';
import { Badge, Button, Group, Stack, Text, Title } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import { getAdminDiagnostics, type AdminDiagnosticsReport } from '../../api/hardening';
import { StatusBanner } from '../StatusBanner';

export function AdminDiagnosticsSection() {
  const { t } = useTranslation();
  const [report, setReport] = useState<AdminDiagnosticsReport | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(false);

  const handleLoad = async () => {
    setError(false);
    setLoading(true);
    try {
      const data = await getAdminDiagnostics();
      setReport(data);
    } catch {
      setError(true);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="mp-surface" style={{ padding: '24px' }}>
      <Stack gap="md">
        <Group justify="space-between" align="flex-start" wrap="wrap" gap="sm">
          <div>
            <Group gap="xs" align="center">
              <Title order={2} size="h3">
                {t('adminDiagnosticsHeading')}
              </Title>
              {report ? (
                <Badge size="sm" variant="light" color={report.status === 'ok' ? 'teal' : 'yellow'}>
                  {report.status}
                </Badge>
              ) : null}
            </Group>
            <Text size="sm" c="dimmed" mt={4}>
              {t('adminDiagnosticsDescription')}
            </Text>
          </div>
          <Button size="xs" variant="default" loading={loading} onClick={() => void handleLoad()}>
            {report ? t('adminDiagnosticsRefresh') : t('adminDiagnosticsCheck')}
          </Button>
        </Group>

        {error ? (
          <StatusBanner
            tone="error"
            message={t('adminDiagnosticsError')}
            onDismiss={() => setError(false)}
          />
        ) : null}

        {report ? (
          <Group gap="xs" wrap="wrap">
            {Object.entries(report.components).map(([name, item]) => (
              <Badge
                key={name}
                variant="light"
                color={item.status === 'ok' ? 'teal' : item.status === 'disabled' ? 'gray' : 'red'}
              >
                {name.replaceAll('_', ' ')}: {item.status}
              </Badge>
            ))}
          </Group>
        ) : null}
      </Stack>
    </div>
  );
}
