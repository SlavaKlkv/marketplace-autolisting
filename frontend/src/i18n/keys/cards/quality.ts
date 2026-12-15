/** Card i18n keys — quality domain. */
import type { LocaleDictionary } from '../../types';

export const cardQualityKeys = {
  qualityReportHeading: {
    ru: 'Сводка по обработке',
    en: 'Processing summary',
    'zh-CN': '处理摘要',
  },
  qualityReportLoad: {
    ru: 'Загрузить',
    en: 'Load',
    'zh-CN': '加载',
  },
  qualityReportRefresh: {
    ru: 'Обновить',
    en: 'Refresh',
    'zh-CN': '刷新',
  },
  qualityReportUpToDate: {
    ru: 'Данные актуальны',
    en: 'Up to date',
    'zh-CN': '数据已是最新',
  },
  qualityReportUpdated: {
    ru: 'Данные обновлены',
    en: 'Data updated',
    'zh-CN': '数据已更新',
  },
  qualityReportApproved: {
    ru: 'Одобрено карточек',
    en: 'Approved cards',
    'zh-CN': '已批准商品卡',
  },
  qualityReportRejected: {
    ru: 'Отклонено',
    en: 'Rejected',
    'zh-CN': '已拒绝',
  },
  qualityReportAiCost: {
    ru: 'Стоимость ИИ',
    en: 'AI cost',
    'zh-CN': 'AI 成本',
  },
  qualityReportTokens: {
    ru: 'Токены',
    en: 'Tokens',
    'zh-CN': '令牌数',
  },
} satisfies LocaleDictionary;
