import { fireEvent, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { renderWithProviders } from '../test-utils';
import { AiAccessControl } from './AiAccessControl';

vi.mock('../api/http', () => ({
  getStoredAiToken: () => '',
  setStoredAiToken: vi.fn(),
}));

describe('AiAccessControl', () => {
  it('показывает красный статус AI: недоступен, если meta не получена и загрузка завершена', () => {
    renderWithProviders(<AiAccessControl meta={undefined} onTokenChanged={() => undefined} />);
    const badge = screen.getByRole('button', { name: 'AI: недоступен' });
    expect(badge).toBeInTheDocument();
    expect(badge).toHaveAttribute('title', 'Не удалось получить статус AI с сервера');
  });

  it('показывает статус загрузки, пока meta ещё загружается', () => {
    renderWithProviders(
      <AiAccessControl meta={undefined} isLoading onTokenChanged={() => undefined} />,
    );
    expect(screen.getByRole('button', { name: 'AI: …' })).toBeInTheDocument();
  });

  it('показывает AI: вкл при авторизованном meta без открытия модалки', () => {
    renderWithProviders(
      <AiAccessControl
        meta={{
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
        }}
        onTokenChanged={() => undefined}
      />,
    );
    const badge = screen.getByText('AI: вкл');
    expect(badge).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'AI: вкл' })).not.toBeInTheDocument();
    expect(badge.closest('[aria-label]')).toHaveAttribute(
      'aria-label',
      'Облачные AI-модели активны',
    );
    expect(badge.closest('[title]')).toBeNull();
    fireEvent.click(badge);
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('открывает модалку по клику без meta', async () => {
    renderWithProviders(<AiAccessControl meta={undefined} onTokenChanged={() => undefined} />);
    fireEvent.click(screen.getByRole('button', { name: 'AI: недоступен' }));
    expect(await screen.findByRole('dialog')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Доступ к AI-моделям' })).toBeInTheDocument();
  });
});
