import '@mantine/core/styles.css';
import './styles/theme.css';

import {
  Container,
  Group,
  MantineProvider,
  SegmentedControl,
  Stack,
  Text,
  Title,
  createTheme,
} from '@mantine/core';
import { QueryClient, QueryClientProvider, useQuery } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { getTelegramContext } from './adapters/telegram';
import { fetchMeta } from './api/client';
import { BrandLogo } from './components/BrandLogo';
import { ThemeToggle } from './components/ThemeToggle';
import { AdminPage } from './pages/AdminPage';
import { MiniAppPage } from './pages/MiniAppPage';

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: false,
    },
  },
});

const mantineTheme = createTheme({
  colors: {
    mono: [
      '#f5f5f5',
      '#e5e5e5',
      '#d4d4d4',
      '#a3a3a3',
      '#737373',
      '#525252',
      '#404040',
      '#262626',
      '#171717',
      '#0a0a0a',
    ],
  },
  primaryColor: 'mono',
  primaryShade: { light: 8, dark: 0 },
  autoContrast: true,
  defaultRadius: 'md',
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

  const { data: meta } = useQuery({
    queryKey: ['meta'],
    queryFn: fetchMeta,
  });

  const handleLocaleChange = (value: string) => {
    void i18n.changeLanguage(value);
  };

  return (
    <Container size="md" py="lg">
      <Stack gap="lg">
        <div className="mp-shell-header">
          <Group className="mp-shell-brand" gap="sm" align="center" wrap="nowrap">
            <BrandLogo height={26} />
            <div>
              <Title order={1} size="h3" lh={1.2}>
                {t('appTitle')}
              </Title>
              <Text size="xs" c="dimmed">
                {t('appSubtitle')}
              </Text>
            </div>
          </Group>

          <ThemeToggle />

          <SegmentedControl
            className="mp-shell-role"
            aria-label={t('navLabel')}
            size="xs"
            value={route}
            onChange={(value) => setRoute(value as 'miniapp' | 'admin')}
            data={[
              { label: t('navMiniApp'), value: 'miniapp' },
              { label: t('navAdmin'), value: 'admin' },
            ]}
          />
          <SegmentedControl
            className="mp-shell-locale"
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
        </div>

        {route === 'miniapp' ? <MiniAppPage meta={meta} /> : <AdminPage />}
      </Stack>
    </Container>
  );
}

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <MantineProvider theme={mantineTheme} defaultColorScheme="auto">
        <ShellContent />
      </MantineProvider>
    </QueryClientProvider>
  );
}

export default App;
