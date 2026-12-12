import { afterEach, describe, expect, it, vi } from 'vitest';

import { getTelegramContext } from './telegram';

describe('getTelegramContext', () => {
  afterEach(() => {
    Reflect.deleteProperty(window, 'Telegram');
    document.documentElement.removeAttribute('data-tg-webapp');
    document.documentElement.style.removeProperty('--tg-safe-area-inset-top');
    document.documentElement.style.removeProperty('--tg-content-safe-area-inset-top');
  });

  it('возвращает пустой контекст вне Telegram', () => {
    expect(getTelegramContext()).toEqual({
      isTelegramEnvironment: false,
      initData: '',
      languageCode: null,
    });
  });

  it('читает WebApp, разворачивает в полноэкранный режим и применяет safe area', () => {
    const ready = vi.fn();
    const expand = vi.fn();
    const requestFullscreen = vi.fn();
    const onEvent = vi.fn();
    Object.defineProperty(window, 'Telegram', {
      configurable: true,
      value: {
        WebApp: {
          initData: 'query=1',
          initDataUnsafe: { user: { language_code: 'en' } },
          isFullscreen: false,
          safeAreaInset: { top: 44, bottom: 34 },
          contentSafeAreaInset: { top: 46, bottom: 0 },
          ready,
          expand,
          requestFullscreen,
          onEvent,
        },
      },
    });

    expect(getTelegramContext()).toEqual({
      isTelegramEnvironment: true,
      initData: 'query=1',
      languageCode: 'en',
    });
    expect(ready).toHaveBeenCalledOnce();
    expect(expand).toHaveBeenCalledOnce();
    expect(requestFullscreen).toHaveBeenCalledOnce();
    expect(onEvent).toHaveBeenCalledTimes(3);
    expect(document.documentElement.getAttribute('data-tg-webapp')).toBe('true');
    expect(document.documentElement.style.getPropertyValue('--tg-safe-area-inset-top')).toBe(
      '44px',
    );
    expect(
      document.documentElement.style.getPropertyValue('--tg-content-safe-area-inset-top'),
    ).toBe('46px');
  });

  it('не падает, если requestFullscreen() недоступен или выбрасывает ошибку', () => {
    const ready = vi.fn();
    const expand = vi.fn();
    const requestFullscreen = vi.fn(() => {
      throw new Error('unsupported');
    });
    Object.defineProperty(window, 'Telegram', {
      configurable: true,
      value: {
        WebApp: {
          initData: 'query=2',
          ready,
          expand,
          requestFullscreen,
        },
      },
    });

    expect(getTelegramContext()).toEqual({
      isTelegramEnvironment: true,
      initData: 'query=2',
      languageCode: null,
    });
    expect(ready).toHaveBeenCalledOnce();
    expect(expand).toHaveBeenCalledOnce();
    expect(requestFullscreen).toHaveBeenCalledOnce();
  });
});
