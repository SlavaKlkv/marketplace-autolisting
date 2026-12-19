import '@mantine/core/styles.css';
import './styles/theme.css';

import {
  Container,
  MantineProvider,
  SegmentedControl,
  Stack,
  Text,
  Title,
  createTheme,
  defaultVariantColorsResolver,
  type CSSVariablesResolver,
  type VariantColorsResolver,
} from '@mantine/core';
import { QueryClient, QueryClientProvider, useQuery } from '@tanstack/react-query';
import { Suspense, lazy, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { getTelegramContext } from './adapters/telegram';
import { fetchMeta } from './api/client';
import { AiAccessControl } from './components/AiAccessControl';
import { BrandLogo } from './components/BrandLogo';
import { ThemeToggle } from './components/ThemeToggle';
import { AdminWorkspaceProvider } from './hooks/useAdminWorkspace';
import { useEscapeBlur } from './hooks/useEscapeBlur';
import { JobWorkspaceProvider, writeMiniAppDeepLinkJob } from './hooks/useJobWorkspace';

const MiniAppPage = lazy(async () => {
  const module = await import('./pages/MiniAppPage');
  return { default: module.MiniAppPage };
});

const AdminPage = lazy(async () => {
  const module = await import('./pages/AdminPage');
  return { default: module.AdminPage };
});

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: false,
    },
  },
});

const variantColorResolver: VariantColorsResolver = (input) => {
  const resolved = defaultVariantColorsResolver(input);
  if (input.variant === 'filled' && (!input.color || input.color === 'mono')) {
    return {
      ...resolved,
      background: 'var(--accent)',
      hover: 'var(--accent-hover)',
      color: 'var(--accent-fg)',
    };
  }
  return resolved;
};

const cssVariablesResolver: CSSVariablesResolver = () => ({
  variables: {},
  light: {
    '--mantine-color-mono-filled': '#111827',
    '--mantine-color-mono-filled-hover': '#1f2937',
    '--mantine-color-mono-light': 'rgba(17, 24, 39, 0.08)',
    '--mantine-color-mono-light-hover': 'rgba(17, 24, 39, 0.12)',
    '--mantine-color-mono-light-color': '#111827',
    '--mantine-color-mono-outline': '#111827',
    '--mantine-color-mono-outline-hover': 'rgba(17, 24, 39, 0.06)',
    '--mantine-primary-color-contrast': '#ffffff',
    '--mantine-color-anchor': '#374151',
  },
  dark: {
    '--mantine-color-mono-filled': '#f3f4f6',
    '--mantine-color-mono-filled-hover': '#e5e7eb',
    '--mantine-color-mono-light': 'rgba(243, 244, 246, 0.12)',
    '--mantine-color-mono-light-hover': 'rgba(243, 244, 246, 0.18)',
    '--mantine-color-mono-light-color': '#f3f4f6',
    '--mantine-color-mono-outline': '#d1d5db',
    '--mantine-color-mono-outline-hover': 'rgba(243, 244, 246, 0.08)',
    '--mantine-primary-color-contrast': '#0a0b0d',
    '--mantine-color-anchor': '#d1d5db',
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
    dark: [
      '#f3f4f6',
      '#d1d5db',
      '#9ca3af',
      '#6b7280',
      '#262a33',
      '#1e222a',
      '#171a20',
      '#0a0b0d',
      '#111317',
      '#07080a',
    ],
  },
  primaryColor: 'mono',
  variantColorResolver,
  defaultRadius: 'md',
});

type AppRoute = 'miniapp' | 'admin';

function resolveRouteFromPath(pathname: string): AppRoute {
  return pathname.startsWith('/admin') ? 'admin' : 'miniapp';
}

function ShellContent() {
  const { t, i18n } = useTranslation();
  useEscapeBlur();
  const headerRef = useRef<HTMLElement | null>(null);
  const [route, setRoute] = useState<AppRoute>(() =>
    resolveRouteFromPath(window.location.pathname),
  );
  const [homeTrigger, setHomeTrigger] = useState(0);
  const [openJobRequest, setOpenJobRequest] = useState<{
    jobId: string;
    seq: number;
  } | null>(null);

  // Смена языка меняет заголовок `Accept-Language`: перезапрашиваем данные,
  // чтобы сообщения готовности/уточнений/магазина пришли уже на новом языке.
  const prevLanguageRef = useRef(i18n.language);
  useEffect(() => {
    if (prevLanguageRef.current === i18n.language) {
      return;
    }
    prevLanguageRef.current = i18n.language;
    void queryClient.invalidateQueries();
  }, [i18n.language]);

  useEffect(() => {
    const handlePopState = () => {
      setRoute(resolveRouteFromPath(window.location.pathname));
    };
    window.addEventListener('popstate', handlePopState);
    return () => window.removeEventListener('popstate', handlePopState);
  }, []);

  const handleRouteChange = (nextRoute: AppRoute) => {
    setRoute(nextRoute);
    const targetPath = nextRoute === 'admin' ? '/admin' : '/';
    if (window.location.pathname !== targetPath) {
      window.history.pushState(null, '', targetPath);
    }
  };

  const handleGoHome = () => {
    handleRouteChange('miniapp');
    setHomeTrigger((current) => current + 1);
    window.scrollTo?.({ top: 0 });
  };

  const handleOpenInWizard = (jobId: string) => {
    handleRouteChange('miniapp');
    writeMiniAppDeepLinkJob(jobId);
    setOpenJobRequest((current) => ({ jobId, seq: (current?.seq ?? 0) + 1 }));
    // Мастер открывается с самого верха: без сброса прокрутки страница наследует scrollY
    // дашборда (видно низ списка загрузок/карточек, а не «Проверку карточек» с шапкой).
    window.scrollTo?.({ top: 0 });
  };

  useEffect(() => {
    // Высота sticky-шапки нужна CSS для scroll-padding-top/scroll-margin-top,
    // а в Telegram — для отступа плавающих баннеров/линз, поэтому меряем, а не хардкодим.
    const header = headerRef.current;
    if (!header) {
      return;
    }
    const root = document.documentElement;
    const update = () => {
      const height = Math.round(header.getBoundingClientRect().height);
      // В fullscreen Telegram sticky-шапка сдвинута вверх на полосу плавающих кнопок
      // (padding-top + отрицательный top): для отступов важна только видимая под кнопками
      // часть — высота без padding-top шапки (он равен полосе кнопок).
      const isFullscreen = root.getAttribute('data-tg-fullscreen') === 'true';
      const paddingTop = isFullscreen
        ? Number.parseFloat(getComputedStyle(header).paddingTop) || 0
        : 0;
      const tgHeight = `${Math.round(height)}px`;
      const visible = `${Math.max(0, Math.round(height - paddingTop))}px`;
      root.style.setProperty('--mp-shell-header-h', isFullscreen ? visible : tgHeight);
      root.style.setProperty('--mp-tg-header-h', isFullscreen ? visible : tgHeight);
    };
    update();
    if (typeof ResizeObserver === 'undefined') {
      window.addEventListener('resize', update);
      return () => window.removeEventListener('resize', update);
    }
    const observer = new ResizeObserver(update);
    observer.observe(header);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    const tg = getTelegramContext();
    if (tg.languageCode && ['ru', 'en', 'zh-CN'].includes(tg.languageCode)) {
      void i18n.changeLanguage(tg.languageCode);
    }
  }, [i18n]);

  const {
    data: meta,
    isLoading: isMetaLoading,
    refetch: refetchMeta,
  } = useQuery({
    queryKey: ['meta'],
    queryFn: fetchMeta,
  });

  const handleLocaleChange = (value: string) => {
    void i18n.changeLanguage(value);
  };

  return (
    <Container className="mp-shell-container" size="lg" pb="md">
      <Stack gap="md">
        <header className="mp-shell-header" ref={headerRef}>
          <a
            href="/"
            className="mp-shell-brand"
            aria-label={t('appTitle')}
            onClick={(event) => {
              event.preventDefault();
              handleGoHome();
            }}
          >
            <BrandLogo height={26} />
            <div className="mp-shell-brand-text">
              <Title order={1} size="h3" lh={1.2}>
                {t('appTitle')}
              </Title>
              <Text size="xs" c="dimmed">
                {t('appSubtitle')}
              </Text>
            </div>
          </a>

          <div className="mp-shell-role-row">
            <SegmentedControl
              className="mp-shell-role"
              aria-label={t('navLabel')}
              size="xs"
              value={route}
              onChange={(value) => handleRouteChange(value as AppRoute)}
              data={[
                { label: t('navMiniApp'), value: 'miniapp' },
                { label: t('navAdmin'), value: 'admin' },
              ]}
            />
          </div>

          <div className="mp-shell-utils">
            <div className="mp-shell-locale-row">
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
            <div className="mp-shell-settings">
              <AiAccessControl
                meta={meta}
                isLoading={isMetaLoading}
                onTokenChanged={() => void refetchMeta()}
              />
              <ThemeToggle />
            </div>
          </div>
        </header>

        <JobWorkspaceProvider isActive={route === 'miniapp'}>
          <AdminWorkspaceProvider isActive={route === 'admin'} onOpenInWizard={handleOpenInWizard}>
            <Suspense fallback={null}>
              {route === 'miniapp' ? (
                <MiniAppPage
                  meta={meta}
                  isActive={route === 'miniapp'}
                  homeTrigger={homeTrigger}
                  openJobRequest={openJobRequest}
                />
              ) : (
                <AdminPage />
              )}
            </Suspense>
          </AdminWorkspaceProvider>
        </JobWorkspaceProvider>
      </Stack>
    </Container>
  );
}

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <MantineProvider
        theme={mantineTheme}
        cssVariablesResolver={cssVariablesResolver}
        defaultColorScheme="auto"
      >
        <ShellContent />
      </MantineProvider>
    </QueryClientProvider>
  );
}

export default App;
