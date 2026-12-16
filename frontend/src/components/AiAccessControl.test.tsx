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
  it('показывает красную точку статуса, если meta не получена и загрузка завершена', () => {
    const { container } = renderWithProviders(
      <AiAccessControl meta={undefined} onTokenChanged={() => undefined} />,
    );
    const badge = screen.getByRole('button', {
      name: 'AI: недоступен — Не удалось получить статус AI с сервера',
    });
    expect(badge).toBeInTheDocument();
    expect(badge).toHaveAttribute('title', 'Не удалось получить статус AI с сервера');
    expect(screen.getByText('AI')).toBeInTheDocument();
    expect(container.querySelector('.mp-shell-ai-dot--unavailable')).toBeInTheDocument();
  });

  it('показывает серую точку загрузки, пока meta ещё загружается', () => {
    const { container } = renderWithProviders(
      <AiAccessControl meta={undefined} isLoading onTokenChanged={() => undefined} />,
    );
    expect(
      screen.getByRole('button', { name: 'AI: … — Статус AI загружается…' }),
    ).toBeInTheDocument();
    expect(container.querySelector('.mp-shell-ai-dot--loading')).toBeInTheDocument();
  });

  it('показывает зелёную точку при авторизованном meta без открытия модалки', () => {
    const { container } = renderWithProviders(
      <AiAccessControl meta={baseMeta} onTokenChanged={() => undefined} />,
    );
    const label = screen.getByText('AI');
    expect(label).toBeInTheDocument();
    expect(container.querySelector('.mp-shell-ai-dot--on')).toBeInTheDocument();
    expect(screen.queryByRole('button')).not.toBeInTheDocument();
    expect(label.closest('[aria-label]')).toHaveAttribute(
      'aria-label',
      'AI: вкл — Облачные AI-модели активны',
    );
    expect(label.closest('[title]')).toBeNull();
    fireEvent.click(label);
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('показывает жёлтую точку при неавторизованном meta', () => {
    const { container } = renderWithProviders(
      <AiAccessControl
        meta={{ ...baseMeta, ai_access_authorized: false }}
        onTokenChanged={() => undefined}
      />,
    );
    expect(
      screen.getByRole('button', { name: 'AI: выкл — Базовый режим без облачных AI-моделей' }),
    ).toBeInTheDocument();
    expect(container.querySelector('.mp-shell-ai-dot--off')).toBeInTheDocument();
  });

  it('переводит aria-label и подсказки на EN и zh-CN, оставляя компактную подпись AI', async () => {
    await i18n.changeLanguage('en');
    const { rerender } = renderWithProviders(
      <AiAccessControl meta={baseMeta} onTokenChanged={() => undefined} />,
    );
    expect(screen.getByText('AI')).toBeInTheDocument();
    expect(screen.getByText('AI').closest('[aria-label]')).toHaveAttribute(
      'aria-label',
      'AI: on — Cloud AI models are active',
    );

    await i18n.changeLanguage('zh-CN');
    rerender(
      <AiAccessControl
        meta={{ ...baseMeta, ai_access_authorized: false }}
        onTokenChanged={() => undefined}
      />,
    );
    expect(
      screen.getByRole('button', { name: 'AI: 关闭 — 基础模式（未启用云端 AI 模型）' }),
    ).toBeInTheDocument();
  });

  it('открывает модалку по клику без meta', async () => {
    renderWithProviders(<AiAccessControl meta={undefined} onTokenChanged={() => undefined} />);
    fireEvent.click(
      screen.getByRole('button', {
        name: 'AI: недоступен — Не удалось получить статус AI с сервера',
      }),
    );
    expect(await screen.findByRole('dialog')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Доступ к AI-моделям' })).toBeInTheDocument();
  });

  it('скрывает крестик при наведении и показывает его при клике по активной пилюле', async () => {
    renderWithProviders(<AiAccessControl meta={baseMeta} onTokenChanged={() => undefined} />);
    const pill = screen.getByText('AI').closest('[aria-label]');
    expect(pill).not.toBeNull();

    const enterEvent = Object.assign(new MouseEvent('pointerover', { bubbles: true }), {
      pointerType: 'mouse',
    });
    fireEvent(pill as Element, enterEvent);
    expect(await screen.findByText('Облачные AI-модели активны')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Закрыть подсказку' })).not.toBeInTheDocument();

    fireEvent.click(pill as Element);
    const closeBtn = await screen.findByRole('button', { name: 'Закрыть подсказку' });
    expect(closeBtn).toBeInTheDocument();

    fireEvent.click(closeBtn);
    expect(screen.queryByRole('button', { name: 'Закрыть подсказку' })).not.toBeInTheDocument();
  });
});
