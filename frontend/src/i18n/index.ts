/** Ресурсы локализации интерфейса (`ui_locale`: ru, en, zh-CN), независимые от языка карточек. */
import i18n from 'i18next';
import { initReactI18next } from 'react-i18next';

import { adminKeys } from './keys/admin';
import { cardKeys } from './keys/cards';
import { marketplaceKeys } from './keys/marketplace';
import { navigationKeys } from './keys/navigation';
import { statusKeys } from './keys/statuses';
import { pickLocale } from './types';

const allLocaleKeys = {
  ...navigationKeys,
  ...statusKeys,
  ...cardKeys,
  ...adminKeys,
  ...marketplaceKeys,
};

const resources = {
  ru: {
    translation: pickLocale(allLocaleKeys, 'ru'),
  },
  en: {
    translation: pickLocale(allLocaleKeys, 'en'),
  },
  'zh-CN': {
    translation: pickLocale(allLocaleKeys, 'zh-CN'),
  },
};

void i18n.use(initReactI18next).init({
  resources,
  lng: 'ru',
  fallbackLng: 'ru',
  interpolation: {
    escapeValue: false,
  },
});

export default i18n;
