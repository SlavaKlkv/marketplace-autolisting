/** Card i18n keys — fx domain. */
import type { LocaleDictionary } from '../../types';

export const cardFxKeys = {
  fxRefreshHeading: {
    ru: 'Курсы валют (FX)',
    en: 'Exchange rates (FX)',
    'zh-CN': '汇率 (FX)',
  },
  fxRefreshButton: {
    ru: 'Обновить курсы',
    en: 'Refresh rates',
    'zh-CN': '刷新汇率',
  },
  fxRefreshed: {
    ru: 'Курсы обновлены (новых версий: {{newVersions}}, без изменений: {{unchanged}})',
    en: 'Rates refreshed (new versions: {{newVersions}}, unchanged: {{unchanged}})',
    'zh-CN': '汇率已刷新（新版本：{{newVersions}}，未变更：{{unchanged}}）',
  },
  fxRatesUpdated: {
    ru: 'Курсы валют обновлены',
    en: 'Exchange rates updated',
    'zh-CN': '汇率已更新',
  },
  fxRefreshError: {
    ru: 'Не удалось обновить курсы валют',
    en: 'Failed to refresh exchange rates',
    'zh-CN': '刷新汇率失败',
  },
} satisfies LocaleDictionary;
