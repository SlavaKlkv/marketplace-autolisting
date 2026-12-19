import { act, fireEvent, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { renderWithProviders } from '../../../test-utils';
import { STATUS_BANNER_SHORT_MS } from '../../StatusBanner';
import { RegeneratedNotice } from './RegeneratedNotice';

describe('RegeneratedNotice', () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('показывает сообщение в общей системе статусных баннеров (success + role=status)', () => {
    renderWithProviders(<RegeneratedNotice message="Поле перегенерировано" />);

    const banner = screen.getByRole('status');
    expect(banner).toHaveClass('mp-status-banner');
    expect(banner).toHaveAttribute('data-tone', 'success');
    expect(banner).toHaveTextContent('Поле перегенерировано');
  });

  it('автоскрывается по общему таймеру и сообщает об исчезновении через onDismiss', () => {
    const onDismiss = vi.fn();
    renderWithProviders(
      <RegeneratedNotice message="Карточка перегенерирована" onDismiss={onDismiss} />,
    );

    act(() => {
      vi.advanceTimersByTime(STATUS_BANNER_SHORT_MS - 1);
    });
    expect(onDismiss).not.toHaveBeenCalled();

    act(() => {
      vi.advanceTimersByTime(1);
    });
    expect(onDismiss).toHaveBeenCalledTimes(1);
  });

  it('закрывается крестиком вручную', () => {
    const onDismiss = vi.fn();
    renderWithProviders(
      <RegeneratedNotice message="Поле перегенерировано" onDismiss={onDismiss} />,
    );

    fireEvent.click(screen.getByRole('button', { name: 'Закрыть' }));
    expect(onDismiss).toHaveBeenCalledTimes(1);
  });

  it('показывается плавающим баннером поверх контента (не перекрывается sticky-панелью)', () => {
    renderWithProviders(<RegeneratedNotice message="Карточка перегенерирована" />);

    expect(screen.getByRole('status')).toHaveAttribute('data-floating', 'true');
  });
});
