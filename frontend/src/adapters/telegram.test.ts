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

  it('в обычном браузере со SDK не считается Telegram-окружением при пустом initData', () => {
    const ready = vi.fn();
    Object.defineProperty(window, 'Telegram', {
      configurable: true,
      value: {
        WebApp: {
          initData: '',
          initDataUnsafe: {},
          ready,
          expand: vi.fn(),
        },
      },
    });

    expect(getTelegramContext()).toEqual({
      isTelegramEnvironment: false,
      initData: '',
      languageCode: null,
    });
    expect(ready).not.toHaveBeenCalled();
    expect(document.documentElement.getAttribute('data-tg-webapp')).toBeNull();
  });

  it('читает WebApp, разворачивает и применяет safe area без requestFullscreen', () => {
    const ready = vi.fn();
    const expand = vi.fn();
    const exitFullscreen = vi.fn();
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
          exitFullscreen,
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
    expect(requestFullscreen).not.toHaveBeenCalled();
    expect(exitFullscreen).not.toHaveBeenCalled();
    expect(onEvent).toHaveBeenCalledTimes(3);
    expect(document.documentElement.getAttribute('data-tg-webapp')).toBe('true');
    expect(document.documentElement.style.getPropertyValue('--tg-safe-area-inset-top')).toBe(
      '44px',
    );
    expect(
      document.documentElement.style.getPropertyValue('--tg-content-safe-area-inset-top'),
    ).toBe('46px');
  });

  it('выходит из fullscreen, если Mini App уже в полноэкранном режиме', () => {
    const ready = vi.fn();
    const expand = vi.fn();
    const exitFullscreen = vi.fn();
    Object.defineProperty(window, 'Telegram', {
      configurable: true,
      value: {
        WebApp: {
          initData: 'query=2',
          isFullscreen: true,
          ready,
          expand,
          exitFullscreen,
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
    expect(exitFullscreen).toHaveBeenCalledOnce();
  });

  it('не падает, если exitFullscreen() недоступен или выбрасывает ошибку', () => {
    const ready = vi.fn();
    const expand = vi.fn();
    const exitFullscreen = vi.fn(() => {
      throw new Error('unsupported');
    });
    Object.defineProperty(window, 'Telegram', {
      configurable: true,
      value: {
        WebApp: {
          initData: 'query=3',
          isFullscreen: true,
          ready,
          expand,
          exitFullscreen,
        },
      },
    });

    expect(getTelegramContext()).toEqual({
      isTelegramEnvironment: true,
      initData: 'query=3',
      languageCode: null,
    });
    expect(ready).toHaveBeenCalledOnce();
    expect(expand).toHaveBeenCalledOnce();
    expect(exitFullscreen).toHaveBeenCalledOnce();
  });
});
