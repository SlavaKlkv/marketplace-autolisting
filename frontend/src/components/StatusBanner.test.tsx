import { act, fireEvent, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { renderWithProviders } from '../test-utils';
import {
  STATUS_BANNER_EXTENDED_MS,
  STATUS_BANNER_LONG_MS,
  STATUS_BANNER_SHORT_MS,
  StatusBanner,
} from './StatusBanner';

describe('StatusBanner', () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('автоскрывается через 4 секунды для короткого уведомления', () => {
    const onDismiss = vi.fn();
    renderWithProviders(<StatusBanner message="Изменения сохранены" onDismiss={onDismiss} />);

    const banner = screen.getByRole('status');
    expect(banner).toHaveTextContent('Изменения сохранены');
    expect(banner.querySelector('.mp-status-banner-dot')).toBeNull();

    act(() => {
      vi.advanceTimersByTime(STATUS_BANNER_SHORT_MS - 1);
    });
    expect(onDismiss).not.toHaveBeenCalled();

    act(() => {
      vi.advanceTimersByTime(1);
    });
    expect(onDismiss).toHaveBeenCalledTimes(1);
  });

  it('автоскрывается через 6 секунд для подробного уведомления', () => {
    const onDismiss = vi.fn();
    renderWithProviders(
      <StatusBanner
        message="Курсы обновлены (новых версий: 2, без изменений: 0)"
        durationMs={STATUS_BANNER_LONG_MS}
        onDismiss={onDismiss}
      />,
    );

    act(() => {
      vi.advanceTimersByTime(STATUS_BANNER_SHORT_MS);
    });
    expect(onDismiss).not.toHaveBeenCalled();

    act(() => {
      vi.advanceTimersByTime(STATUS_BANNER_LONG_MS - STATUS_BANNER_SHORT_MS);
    });
    expect(onDismiss).toHaveBeenCalledTimes(1);
  });

  it('остаётся видимым при наведении курсора и скрывается после ухода', () => {
    const onDismiss = vi.fn();
    renderWithProviders(<StatusBanner message="Изменения сохранены" onDismiss={onDismiss} />);

    const banner = screen.getByRole('status');
    fireEvent.mouseEnter(banner);

    act(() => {
      vi.advanceTimersByTime(15000);
    });
    expect(onDismiss).not.toHaveBeenCalled();

    fireEvent.mouseLeave(banner);

    act(() => {
      vi.advanceTimersByTime(STATUS_BANNER_SHORT_MS - 1);
    });
    expect(onDismiss).not.toHaveBeenCalled();

    act(() => {
      vi.advanceTimersByTime(1);
    });
    expect(onDismiss).toHaveBeenCalledTimes(1);
  });

  it('для красного danger (tone="error") не автоскрывается и закрывается только вручную', () => {
    const onDismiss = vi.fn();
    renderWithProviders(
      <StatusBanner
        message="Не удалось обновить курсы валют"
        tone="error"
        durationMs={STATUS_BANNER_SHORT_MS}
        onDismiss={onDismiss}
      />,
    );

    const banner = screen.getByRole('alert');
    expect(banner).toHaveAttribute('data-tone', 'error');

    act(() => {
      vi.advanceTimersByTime(60000);
    });
    expect(onDismiss).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button'));
    expect(onDismiss).toHaveBeenCalledTimes(1);
  });

  it('поддерживает неуправляемое warning-уведомление с автоскрытием и крестиком', () => {
    renderWithProviders(
      <StatusBanner
        tone="warning"
        message="Часть файлов не удалось обработать."
        durationMs={STATUS_BANNER_EXTENDED_MS}
      />,
    );

    const banner = screen.getByRole('status');
    expect(banner).toHaveAttribute('data-tone', 'warning');
    expect(screen.getByRole('button')).toBeInTheDocument();

    act(() => {
      vi.advanceTimersByTime(STATUS_BANNER_EXTENDED_MS - 1);
    });
    expect(screen.getByRole('status')).toBeInTheDocument();

    act(() => {
      vi.advanceTimersByTime(1);
    });
    expect(screen.queryByRole('status')).toBeNull();
  });

  it('поддерживает заголовок, children и отключение закрытия для блока выбора действия', () => {
    renderWithProviders(
      <StatusBanner tone="warning" title="Нужно решение" durationMs={null} dismissible={false}>
        <span>Выберите действие</span>
      </StatusBanner>,
    );

    const banner = screen.getByRole('status');
    expect(banner).toHaveTextContent('Нужно решение');
    expect(banner).toHaveTextContent('Выберите действие');
    expect(screen.queryByRole('button')).toBeNull();

    act(() => {
      vi.advanceTimersByTime(60000);
    });
    expect(screen.getByRole('status')).toBeInTheDocument();
  });

  it('помечает плавающий баннер атрибутом data-floating для показа поверх экрана', () => {
    renderWithProviders(
      <StatusBanner message="Изменения сохранены" floating onDismiss={vi.fn()} />,
    );

    expect(screen.getByRole('status')).toHaveAttribute('data-floating', 'true');
  });

  it('автоматически переходит в floating-режим, если якорь вне viewport, и возвращается при прокрутке', () => {
    const rectMock = vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue({
      top: -120,
      bottom: -80,
      left: 0,
      right: 400,
      width: 400,
      height: 40,
      x: 0,
      y: -120,
      toJSON: () => ({}),
    });

    try {
      renderWithProviders(<StatusBanner message="Карточка утверждена" onDismiss={vi.fn()} />);

      const banner = screen.getByRole('status');
      expect(banner).toHaveAttribute('data-floating', 'true');

      rectMock.mockReturnValue({
        top: 100,
        bottom: 140,
        left: 0,
        right: 400,
        width: 400,
        height: 40,
        x: 0,
        y: 100,
        toJSON: () => ({}),
      });
      fireEvent.scroll(window);

      expect(banner).not.toHaveAttribute('data-floating');
    } finally {
      rectMock.mockRestore();
    }
  });
});
