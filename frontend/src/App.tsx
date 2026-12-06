import '@mantine/core/styles.css';

import {
  Badge,
  Container,
  Group,
  MantineProvider,
  SegmentedControl,
  Stack,
  Text,
  Title,
} from '@mantine/core';
import { QueryClient, QueryClientProvider, useQuery } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { getTelegramContext } from './adapters/telegram';
import { fetchMeta } from './api/client';
import { AdminPage } from './pages/AdminPage';
import { MiniAppPage } from './pages/MiniAppPage';

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: false,
    },
  },
});

function ShellContent() {
  const { t, i18n } = useTranslation();
  const [route, setRoute] = useState<'miniapp' | 'admin'>(() =>
    window.location.pathname.startsWith('/admin') ? 'admin' : 'miniapp',
  );

  useEffect(() => {
    const tg = getTelegramContext();
    if (tg.languageCode && ['ru', 'en', 'zh-CN'].includes(tg.languageCode)) {
      void i18n.changeLanguage(tg.languageCode);
    }
  }, [i18n]);

  const { data: meta, isSuccess } = useQuery({
    queryKey: ['meta'],
    queryFn: fetchMeta,
  });

  const handleLocaleChange = (value: string) => {
    void i18n.changeLanguage(value);
  };

  return (
    <Container size="md" py="xl">
      <Stack gap="lg">
        <Group justify="space-between" align="flex-start" wrap="wrap">
          <div>
            <Title order={1}>{t('appTitle')}</Title>
            <Text size="sm" c="dimmed">
              {t('appSubtitle')}
            </Text>
          </div>
          <Group gap="sm">
            <Badge color={isSuccess ? 'teal' : 'gray'} variant="dot">
              {isSuccess ? t('apiOnline') : t('apiOffline')}
            </Badge>
            <SegmentedControl
              aria-label={t('localeLabel')}
              size="xs"
              value={i18n.language}
              onChange={handleLocaleChange}
              data={[
                { label: 'RU', value: 'ru' },
                { label: 'EN', value: 'en' },
                { label: '中文', value: 'zh-CN' },
              ]}
            />
          </Group>
        </Group>

        <SegmentedControl
          value={route}
          onChange={(value) => setRoute(value as 'miniapp' | 'admin')}
          data={[
            { label: t('navMiniApp'), value: 'miniapp' },
            { label: t('navAdmin'), value: 'admin' },
          ]}
        />

        {route === 'miniapp' ? <MiniAppPage meta={meta} /> : <AdminPage />}
      </Stack>
    </Container>
  );
}

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <MantineProvider defaultColorScheme="auto">
        <ShellContent />
      </MantineProvider>
    </QueryClientProvider>
  );
}

export default App;
