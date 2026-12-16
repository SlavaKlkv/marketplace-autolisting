/** Изолированный адаптер Telegram Mini App, отделяющий UI от Telegram WebApp SDK. */

interface TelegramSafeAreaInset {
  top?: number;
  bottom?: number;
  left?: number;
  right?: number;
}

interface TelegramWebApp {
  initData?: string;
  initDataUnsafe?: {
    user?: {
      language_code?: string;
    };
  };
  isFullscreen?: boolean;
  safeAreaInset?: TelegramSafeAreaInset;
  contentSafeAreaInset?: TelegramSafeAreaInset;
  ready?: () => void;
  expand?: () => void;
  exitFullscreen?: () => void;
  onEvent?: (eventType: string, eventHandler: () => void) => void;
}

interface TelegramWebAppContext {
  isTelegramEnvironment: boolean;
  initData: string;
  languageCode: string | null;
}

interface TelegramWindow extends Window {
  Telegram?: {
    WebApp?: TelegramWebApp;
  };
}

let boundWebApp: TelegramWebApp | null = null;

function applySafeAreaCssVars(webApp: TelegramWebApp): void {
  const root = document.documentElement;
  root.setAttribute('data-tg-webapp', 'true');

  const safe = webApp.safeAreaInset;
  if (safe) {
    if (typeof safe.top === 'number') {
      root.style.setProperty('--tg-safe-area-inset-top', `${safe.top}px`);
    }
    if (typeof safe.bottom === 'number') {
      root.style.setProperty('--tg-safe-area-inset-bottom', `${safe.bottom}px`);
    }
    if (typeof safe.left === 'number') {
      root.style.setProperty('--tg-safe-area-inset-left', `${safe.left}px`);
    }
    if (typeof safe.right === 'number') {
      root.style.setProperty('--tg-safe-area-inset-right', `${safe.right}px`);
    }
  }

  const contentSafe = webApp.contentSafeAreaInset;
  if (contentSafe) {
    if (typeof contentSafe.top === 'number') {
      root.style.setProperty('--tg-content-safe-area-inset-top', `${contentSafe.top}px`);
    }
    if (typeof contentSafe.bottom === 'number') {
      root.style.setProperty('--tg-content-safe-area-inset-bottom', `${contentSafe.bottom}px`);
    }
    if (typeof contentSafe.left === 'number') {
      root.style.setProperty('--tg-content-safe-area-inset-left', `${contentSafe.left}px`);
    }
    if (typeof contentSafe.right === 'number') {
      root.style.setProperty('--tg-content-safe-area-inset-right', `${contentSafe.right}px`);
    }
  }
}

/**
 * Читает минимальный контекст Telegram WebApp и разворачивает Mini App.
 * Без requestFullscreen: в fullscreen кнопка X сначала сворачивает режим,
 * а на iOS контент часто уезжает под status bar до прихода insets.
 */
export function getTelegramContext(): TelegramWebAppContext {
  const tgWindow = window as TelegramWindow;
  const webApp = tgWindow.Telegram?.WebApp;
  if (!webApp) {
    return {
      isTelegramEnvironment: false,
      initData: '',
      languageCode: null,
    };
  }

  // SDK telegram-web-app.js загружается и в обычном браузере: объект WebApp есть всегда,
  // а настоящий Telegram распознаётся по непустому initData.
  if (!webApp.initData) {
    return {
      isTelegramEnvironment: false,
      initData: '',
      languageCode: null,
    };
  }

  webApp.ready?.();
  webApp.expand?.();

  if (webApp.isFullscreen && typeof webApp.exitFullscreen === 'function') {
    try {
      webApp.exitFullscreen();
    } catch {
      // Игнорируем отказ на клиентах без поддержки выхода из fullscreen.
    }
  }

  applySafeAreaCssVars(webApp);
  if (boundWebApp !== webApp) {
    boundWebApp = webApp;
    const syncInsets = () => applySafeAreaCssVars(webApp);
    webApp.onEvent?.('safeAreaChanged', syncInsets);
    webApp.onEvent?.('contentSafeAreaChanged', syncInsets);
    webApp.onEvent?.('fullscreenChanged', syncInsets);
  }

  return {
    isTelegramEnvironment: true,
    initData: webApp.initData ?? '',
    languageCode: webApp.initDataUnsafe?.user?.language_code ?? null,
  };
}
