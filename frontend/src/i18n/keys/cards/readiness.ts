/** Card i18n keys — readiness domain. */
import type { LocaleDictionary } from '../../types';

export const cardReadinessKeys = {
  readinessHeading: {
    ru: 'Готовность к публикации',
    en: 'Ready to publish',
    'zh-CN': '发布准备情况',
  },
  readinessReady: {
    ru: 'Можно публиковать',
    en: 'Ready to publish',
    'zh-CN': '可发布',
  },
  readinessBlocked: {
    ru: 'Нужно доработать',
    en: 'Needs attention',
    'zh-CN': '需要完善',
  },
} satisfies LocaleDictionary;
