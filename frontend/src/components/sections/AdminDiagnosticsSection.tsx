import { useState } from 'react';
import { Alert, Badge, Button, Group, Paper, Stack, Text } from '@mantine/core';

import { getAdminDiagnostics, type AdminDiagnosticsReport } from '../../api/hardening';

export function AdminDiagnosticsSection() {
  const [report, setReport] = useState<AdminDiagnosticsReport | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleLoad = async () => {
    setError(null);
    setLoading(true);
    try {
      const data = await getAdminDiagnostics();
      setReport(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Не удалось загрузить диагностику.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <Paper withBorder p="sm" radius="md">
      <Stack gap="xs">
        <Group justify="space-between" align="center">
          <Group gap="xs">
            <Text size="sm" fw={600}>
              Диагностика системы
            </Text>
            {report ? (
              <Badge size="sm" color={report.status === 'ok' ? 'teal' : 'yellow'}>
                {report.status}
              </Badge>
            ) : null}
          </Group>
          <Button size="xs" variant="light" loading={loading} onClick={() => void handleLoad()}>
            {report ? 'Обновить диагностику' : 'Проверить систему'}
          </Button>
        </Group>

        {error ? <Alert color="red">{error}</Alert> : null}

        {report ? (
          <Group gap="xs" wrap="wrap">
            {Object.entries(report.components).map(([name, item]) => (
              <Badge
                key={name}
                variant="light"
                color={item.status === 'ok' ? 'teal' : item.status === 'disabled' ? 'gray' : 'red'}
              >
                {name}: {item.status}
              </Badge>
            ))}
          </Group>
        ) : null}
      </Stack>
    </Paper>
  );
}
