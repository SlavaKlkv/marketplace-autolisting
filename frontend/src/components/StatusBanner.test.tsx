import { act, fireEvent, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { renderWithProviders } from '../test-utils';
import { STATUS_BANNER_LONG_MS, STATUS_BANNER_SHORT_MS, StatusBanner } from './StatusBanner';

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

  it('поддерживает ручное закрытие и тон error', () => {
    const onDismiss = vi.fn();
    renderWithProviders(
      <StatusBanner message="Не удалось обновить курсы валют" tone="error" onDismiss={onDismiss} />,
    );

    const banner = screen.getByRole('alert');
    expect(banner).toHaveAttribute('data-tone', 'error');

    fireEvent.click(screen.getByRole('button'));
    expect(onDismiss).toHaveBeenCalledTimes(1);
  });

  it('помечает плавающий баннер атрибутом data-floating для показа поверх экрана', () => {
    renderWithProviders(
      <StatusBanner message="Изменения сохранены" floating onDismiss={vi.fn()} />,
    );

    expect(screen.getByRole('status')).toHaveAttribute('data-floating', 'true');
  });
});
