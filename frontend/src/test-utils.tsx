import { MantineProvider } from '@mantine/core';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, type RenderOptions } from '@testing-library/react';
import type { ReactElement, ReactNode } from 'react';

import './i18n';
import { AdminWorkspaceProvider } from './hooks/useAdminWorkspace';
import { JobWorkspaceProvider } from './hooks/useJobWorkspace';

export interface RenderProvidersOptions extends Omit<RenderOptions, 'wrapper'> {
  /** Панель админки активна: список загрузок грузится сразу (для AdminPage-тестов). */
  adminActive?: boolean;
}

/** Рендер с Mantine + QueryClient + i18n для component/page-тестов. */
export function renderWithProviders(ui: ReactElement, options?: RenderProvidersOptions) {
  const { adminActive = false, ...renderOptions } = options ?? {};
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });

  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>
      <MantineProvider>
        <JobWorkspaceProvider isActive>
          <AdminWorkspaceProvider isActive={adminActive}>{children}</AdminWorkspaceProvider>
        </JobWorkspaceProvider>
      </MantineProvider>
    </QueryClientProvider>
  );

  return render(ui, { wrapper, ...renderOptions });
}
