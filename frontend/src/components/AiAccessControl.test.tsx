import { fireEvent, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { MetaPayload } from '../api/meta';
import i18n from '../i18n';
import { renderWithProviders } from '../test-utils';
import { AiAccessControl } from './AiAccessControl';

vi.mock('../api/http', () => ({
  getStoredAiToken: () => '',
  setStoredAiToken: vi.fn(),
}));

const baseMeta: MetaPayload = {
  app_name: 'MP',
  environment: 'test',
  api_version: 'v1',
  default_ui_locale: 'ru',
  supported_locales: ['ru'],
  supported_formats: ['PDF'],
  limits: {
    max_file_size_mib: 1,
    max_task_size_gib: 1,
    max_files_per_task: 1,
    max_pdf_pages: 1,
    multipart_threshold_mib: 1,
  },
  external_search_enabled: false,
  ai_attribute_generation_enabled: false,
  ai_access_authorized: true,
};

afterEach(async () => {
  await i18n.changeLanguage('ru');
});

describe('AiAccessControl', () => {
  it('показывает статус AI: недоступен, если meta не получена и загрузка завершена', () => {
    renderWithProviders(<AiAccessControl meta={undefined} onTokenChanged={() => undefined} />);
    const badge = screen.getByRole('button', { name: 'AI: недоступен' });
    expect(badge).toBeInTheDocument();
    expect(badge).toHaveAttribute('title', 'Не удалось получить статус AI с сервера');
    expect(screen.getByText('недоступен')).toHaveClass('mp-shell-ai-status--unavailable');
  });

  it('показывает статус загрузки, пока meta ещё загружается', () => {
    renderWithProviders(
      <AiAccessControl meta={undefined} isLoading onTokenChanged={() => undefined} />,
    );
    expect(screen.getByRole('button', { name: 'AI: …' })).toBeInTheDocument();
    expect(screen.getByText('…')).toHaveClass('mp-shell-ai-status--loading');
  });

  it('показывает AI: вкл при авторизованном meta без открытия модалки', () => {
    renderWithProviders(<AiAccessControl meta={baseMeta} onTokenChanged={() => undefined} />);
    const status = screen.getByText('вкл');
    expect(status).toBeInTheDocument();
    expect(status).toHaveClass('mp-shell-ai-status--on');
    expect(screen.queryByRole('button', { name: 'AI: вкл' })).not.toBeInTheDocument();
    expect(status.closest('[aria-label]')).toHaveAttribute(
      'aria-label',
      'Облачные AI-модели активны',
    );
    expect(status.closest('[title]')).toBeNull();
    fireEvent.click(status);
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('показывает AI: выкл при неавторизованном meta', () => {
    renderWithProviders(
      <AiAccessControl
        meta={{ ...baseMeta, ai_access_authorized: false }}
        onTokenChanged={() => undefined}
      />,
    );
    expect(screen.getByRole('button', { name: 'AI: выкл' })).toBeInTheDocument();
    expect(screen.getByText('выкл')).toHaveClass('mp-shell-ai-status--off');
  });

  it('переводит слова состояний на EN и zh-CN, оставляя префикс AI', async () => {
    await i18n.changeLanguage('en');
    const { rerender } = renderWithProviders(
      <AiAccessControl meta={baseMeta} onTokenChanged={() => undefined} />,
    );
    expect(screen.getByText('AI:')).toBeInTheDocument();
    expect(screen.getByText('on')).toHaveClass('mp-shell-ai-status--on');

    await i18n.changeLanguage('zh-CN');
    rerender(
      <AiAccessControl
        meta={{ ...baseMeta, ai_access_authorized: false }}
        onTokenChanged={() => undefined}
      />,
    );
    expect(screen.getByRole('button', { name: 'AI: 关闭' })).toBeInTheDocument();
    expect(screen.getByText('关闭')).toHaveClass('mp-shell-ai-status--off');
  });

  it('открывает модалку по клику без meta', async () => {
    renderWithProviders(<AiAccessControl meta={undefined} onTokenChanged={() => undefined} />);
    fireEvent.click(screen.getByRole('button', { name: 'AI: недоступен' }));
    expect(await screen.findByRole('dialog')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Доступ к AI-моделям' })).toBeInTheDocument();
  });
});
