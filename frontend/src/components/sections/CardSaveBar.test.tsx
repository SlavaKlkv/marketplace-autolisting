import { MantineProvider } from '@mantine/core';
import { act, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { CardSaveBar, SAVE_BAR_ANNOUNCE_MS } from './CardSaveBar';

function mockAnchorRect(top: number, bottom: number) {
  return vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue({
    x: 0,
    y: top,
    top,
    bottom,
    left: 0,
    right: 400,
    width: 400,
    height: bottom - top,
    toJSON: () => ({}),
  });
}

describe('CardSaveBar', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    Object.defineProperty(window, 'innerHeight', { value: 800, configurable: true });
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.useRealTimers();
  });

  it('всплывает у края экрана, если якорь ниже viewport, и затем возвращается на место', () => {
    mockAnchorRect(1200, 1280);

    const { container } = render(
      <MantineProvider>
        <CardSaveBar visible busy={false} loading={false} onSave={vi.fn()} onReset={vi.fn()} />
      </MantineProvider>,
    );

    const bar = container.querySelector('.mp-save-bar');
    expect(bar).toHaveAttribute('data-mode', 'floating');
    expect(screen.getByRole('button', { name: 'saveChanges' })).toBeInTheDocument();

    act(() => {
      vi.advanceTimersByTime(SAVE_BAR_ANNOUNCE_MS);
    });
    expect(bar).toHaveAttribute('data-mode', 'exiting');

    act(() => {
      vi.advanceTimersByTime(250);
    });
    expect(bar).toHaveAttribute('data-mode', 'inline');
  });

  it('ставит автовозврат на паузу при наведении курсора', () => {
    mockAnchorRect(1200, 1280);

    const { container } = render(
      <MantineProvider>
        <CardSaveBar visible busy={false} loading={false} onSave={vi.fn()} onReset={vi.fn()} />
      </MantineProvider>,
    );

    const bar = container.querySelector('.mp-save-bar') as HTMLElement;
    fireEvent.mouseEnter(bar);

    act(() => {
      vi.advanceTimersByTime(SAVE_BAR_ANNOUNCE_MS * 2);
    });
    expect(bar).toHaveAttribute('data-mode', 'floating');

    fireEvent.mouseLeave(bar);
    act(() => {
      vi.advanceTimersByTime(SAVE_BAR_ANNOUNCE_MS);
    });
    expect(bar).toHaveAttribute('data-mode', 'exiting');

    act(() => {
      vi.advanceTimersByTime(250);
    });
    expect(bar).toHaveAttribute('data-mode', 'inline');
  });

  it('сразу паркуется на месте, когда пользователь доскроллил до якоря', () => {
    const spy = mockAnchorRect(1200, 1280);

    const { container } = render(
      <MantineProvider>
        <CardSaveBar visible busy={false} loading={false} onSave={vi.fn()} onReset={vi.fn()} />
      </MantineProvider>,
    );

    const bar = container.querySelector('.mp-save-bar');
    expect(bar).toHaveAttribute('data-mode', 'floating');

    spy.mockReturnValue({
      x: 0,
      y: 600,
      top: 600,
      bottom: 680,
      left: 0,
      right: 400,
      width: 400,
      height: 80,
      toJSON: () => ({}),
    });

    act(() => {
      window.dispatchEvent(new Event('scroll'));
    });

    expect(bar).toHaveAttribute('data-mode', 'inline');
  });

  it('подсвечивается на месте без всплытия, если якорь уже в viewport', () => {
    mockAnchorRect(500, 580);

    const { container } = render(
      <MantineProvider>
        <CardSaveBar visible busy={false} loading={false} onSave={vi.fn()} onReset={vi.fn()} />
      </MantineProvider>,
    );

    const bar = container.querySelector('.mp-save-bar');
    expect(bar).toHaveAttribute('data-mode', 'inline-announce');
  });
});
