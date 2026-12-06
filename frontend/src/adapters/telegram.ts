/** Изолированный адаптер Telegram Mini App, отделяющий UI от Telegram WebApp SDK. */

export interface TelegramWebAppContext {
  isTelegramEnvironment: boolean;
  initData: string;
  languageCode: string | null;
}

interface TelegramWindow extends Window {
  Telegram?: {
    WebApp?: {
      initData?: string;
      initDataUnsafe?: {
        user?: {
          language_code?: string;
        };
      };
      ready?: () => void;
    };
  };
}

/** Читает минимальный контекст Telegram WebApp без привязки UI-компонентов к глобальному SDK. */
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
  webApp.ready?.();
  return {
    isTelegramEnvironment: true,
    initData: webApp.initData ?? '',
    languageCode: webApp.initDataUnsafe?.user?.language_code ?? null,
  };
}
