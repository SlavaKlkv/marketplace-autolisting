import { afterEach, describe, expect, it, vi } from 'vitest';

import { getTelegramContext } from './telegram';

describe('getTelegramContext', () => {
  afterEach(() => {
    Reflect.deleteProperty(window, 'Telegram');
    document.documentElement.removeAttribute('data-tg-webapp');
    document.documentElement.removeAttribute('data-tg-fullscreen');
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

  it('читает WebApp, применяет safe area, но не разворачивается автоматически', () => {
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
          isVersionAtLeast: vi.fn(() => true),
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
    // Авторазворот выключен везде, как в боте: ни expand(), ни requestFullscreen().
    expect(expand).not.toHaveBeenCalled();
    expect(requestFullscreen).not.toHaveBeenCalled();
    expect(onEvent).toHaveBeenCalledTimes(3);
    expect(document.documentElement.getAttribute('data-tg-webapp')).toBe('true');
    expect(document.documentElement.style.getPropertyValue('--tg-safe-area-inset-top')).toBe(
      '44px',
    );
    expect(
      document.documentElement.style.getPropertyValue('--tg-content-safe-area-inset-top'),
    ).toBe('46px');
  });

  it('не разворачивает и не запрашивает fullscreen, если Mini App уже в полноэкранном режиме', () => {
    const ready = vi.fn();
    const expand = vi.fn();
    const requestFullscreen = vi.fn();
    Object.defineProperty(window, 'Telegram', {
      configurable: true,
      value: {
        WebApp: {
          initData: 'query=2',
          isFullscreen: true,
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
    expect(expand).not.toHaveBeenCalled();
    expect(requestFullscreen).not.toHaveBeenCalled();
    expect(document.documentElement.getAttribute('data-tg-fullscreen')).toBe('true');
  });

  it.each(['tdesktop', 'macos', 'weba', 'webb', 'webk', 'webt'])(
    'на десктопной платформе %s не разворачивается (авторазворот выключен)',
    (platform) => {
      const requestFullscreen = vi.fn();
      const ready = vi.fn();
      const expand = vi.fn();
      Object.defineProperty(window, 'Telegram', {
        configurable: true,
        value: {
          WebApp: {
            initData: 'query=4',
            isFullscreen: false,
            platform,
            ready,
            expand,
            requestFullscreen,
            isVersionAtLeast: vi.fn(() => true),
            onEvent: vi.fn(),
          },
        },
      });

      expect(getTelegramContext()).toEqual({
        isTelegramEnvironment: true,
        initData: 'query=4',
        languageCode: null,
      });
      expect(ready).toHaveBeenCalledOnce();
      // Авторазворот выключен везде: expand() не вызываем ни на одной платформе.
      expect(expand).not.toHaveBeenCalled();
      expect(requestFullscreen).not.toHaveBeenCalled();
      expect(document.documentElement.getAttribute('data-tg-fullscreen')).toBeNull();
    },
  );

  it('на мобильном Telegram (android/ios) тоже не запрашивает fullscreen (авторазворот выключен)', () => {
    const requestFullscreen = vi.fn();
    Object.defineProperty(window, 'Telegram', {
      configurable: true,
      value: {
        WebApp: {
          initData: 'query=5',
          isFullscreen: false,
          platform: 'ios',
          ready: vi.fn(),
          expand: vi.fn(),
          requestFullscreen,
          isVersionAtLeast: vi.fn(() => true),
          onEvent: vi.fn(),
        },
      },
    });

    expect(getTelegramContext().isTelegramEnvironment).toBe(true);
    expect(requestFullscreen).not.toHaveBeenCalled();
  });

  it.each(['ios', 'android'])(
    'на мобильном Telegram (%s) тоже не вызывает expand() (авторазворот выключен)',
    (platform) => {
      const expand = vi.fn();
      Object.defineProperty(window, 'Telegram', {
        configurable: true,
        value: {
          WebApp: {
            initData: 'query=8',
            isFullscreen: false,
            platform,
            ready: vi.fn(),
            expand,
            isVersionAtLeast: vi.fn(() => true),
            onEvent: vi.fn(),
          },
        },
      });

      expect(getTelegramContext().isTelegramEnvironment).toBe(true);
      expect(expand).not.toHaveBeenCalled();
    },
  );

  it.each(['tdesktop', 'macos', 'weba', 'webb', 'webk', 'webt'])(
    'на десктопной платформе %s не разворачивается во fullscreen, если клиент Telegram открыл его сам',
    (platform) => {
      const exitFullscreen = vi.fn();
      const requestFullscreen = vi.fn();
      Object.defineProperty(window, 'Telegram', {
        configurable: true,
        value: {
          WebApp: {
            initData: 'query=6',
            isFullscreen: true,
            platform,
            ready: vi.fn(),
            expand: vi.fn(),
            exitFullscreen,
            isVersionAtLeast: vi.fn(() => true),
            onEvent: vi.fn(),
          },
        },
      });

      expect(getTelegramContext().isTelegramEnvironment).toBe(true);
      expect(exitFullscreen).toHaveBeenCalledOnce();
      expect(requestFullscreen).not.toHaveBeenCalled();
      // На десктопе окно всегда обычное — data-tg-fullscreen не ставим.
      expect(document.documentElement.getAttribute('data-tg-fullscreen')).toBeNull();
    },
  );

  it('на мобильной платформе в уже открытом fullscreen не выходит из него', () => {
    const exitFullscreen = vi.fn();
    const requestFullscreen = vi.fn();
    Object.defineProperty(window, 'Telegram', {
      configurable: true,
      value: {
        WebApp: {
          initData: 'query=7',
          isFullscreen: true,
          platform: 'ios',
          ready: vi.fn(),
          expand: vi.fn(),
          requestFullscreen,
          exitFullscreen,
          isVersionAtLeast: vi.fn(() => true),
          onEvent: vi.fn(),
        },
      },
    });

    expect(getTelegramContext().isTelegramEnvironment).toBe(true);
    expect(exitFullscreen).not.toHaveBeenCalled();
    expect(requestFullscreen).not.toHaveBeenCalled();
  });

  it('не падает на клиентах без expand()/requestFullscreen() и с пустым платформенным значением', () => {
    const ready = vi.fn();
    Object.defineProperty(window, 'Telegram', {
      configurable: true,
      value: {
        WebApp: {
          initData: 'query=3',
          isFullscreen: false,
          ready,
        },
      },
    });

    expect(getTelegramContext()).toEqual({
      isTelegramEnvironment: true,
      initData: 'query=3',
      languageCode: null,
    });
    expect(ready).toHaveBeenCalledOnce();
    expect(document.documentElement.getAttribute('data-tg-fullscreen')).toBeNull();
  });
});
