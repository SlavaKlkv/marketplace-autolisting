import type { LocaleDictionary } from '../types';

export const marketplaceKeys = {
  ebaySandboxTitle: {
    ru: 'Публикация на eBay Sandbox',
    en: 'eBay Sandbox Publishing',
    'zh-CN': 'eBay Sandbox 发布',
  },
  ebayConnected: {
    ru: 'eBay Sandbox подключён',
    en: 'eBay Sandbox connected',
    'zh-CN': 'eBay Sandbox 已连接',
  },
  ebayDisconnected: {
    ru: 'eBay Sandbox не настроен',
    en: 'eBay Sandbox not configured',
    'zh-CN': 'eBay Sandbox 未配置',
  },
  ebayDisconnectedHint: {
    ru: 'Задайте EBAY_SANDBOX_CLIENT_ID, EBAY_SANDBOX_CLIENT_SECRET и EBAY_SANDBOX_REFRESH_TOKEN в .env для реальной публикации.',
    en: 'Set EBAY_SANDBOX_CLIENT_ID, EBAY_SANDBOX_CLIENT_SECRET and EBAY_SANDBOX_REFRESH_TOKEN in .env for live publishing.',
    'zh-CN':
      '请在 .env 中设置 EBAY_SANDBOX_CLIENT_ID、EBAY_SANDBOX_CLIENT_SECRET 和 EBAY_SANDBOX_REFRESH_TOKEN 以启用发布。',
  },
  ebayBulkPublish: {
    ru: 'Опубликовать выбранные на eBay Sandbox',
    en: 'Publish selected to eBay Sandbox',
    'zh-CN': '将所选发布到 eBay Sandbox',
  },
  ebayPublishCard: {
    ru: 'Опубликовать на eBay Sandbox',
    en: 'Publish to eBay Sandbox',
    'zh-CN': '发布到 eBay Sandbox',
  },
  ebayCheckReadiness: {
    ru: 'Проверить готовность',
    en: 'Check readiness',
    'zh-CN': '检查发布就绪度',
  },
  ebayRefreshStatus: {
    ru: 'Проверить статус',
    en: 'Refresh status',
    'zh-CN': '刷新状态',
  },
  ebayOpenListing: {
    ru: 'Открыть листинг в Sandbox',
    en: 'Open listing in Sandbox',
    'zh-CN': '在 Sandbox 中打开商品',
  },
  ebayStatusPublished: {
    ru: 'Опубликовано',
    en: 'Published',
    'zh-CN': '已发布',
  },
  ebayStatusUnconfirmed: {
    ru: 'Не подтверждено',
    en: 'Unconfirmed',
    'zh-CN': '待确认',
  },
  ebayStatusSubmitted: {
    ru: 'Отправлено',
    en: 'Submitted',
    'zh-CN': '已提交',
  },
  ebayStatusFailed: {
    ru: 'Ошибка публикации',
    en: 'Publish failed',
    'zh-CN': '发布失败',
  },
  ebayStatusNotSubmitted: {
    ru: 'Не опубликовано',
    en: 'Not published',
    'zh-CN': '未发布',
  },
  ebayBulkSummaryTitle: {
    ru: 'Результат публикации на eBay Sandbox',
    en: 'eBay Sandbox publish result',
    'zh-CN': 'eBay Sandbox 发布结果',
  },
  ebayBulkSummaryCounts: {
    ru: 'Всего: {{total}} · Опубликовано: {{published}} · Не подтверждено: {{unconfirmed}} · С ошибкой: {{failed}}',
    en: 'Total: {{total}} · Published: {{published}} · Unconfirmed: {{unconfirmed}} · Failed: {{failed}}',
    'zh-CN': '总计: {{total}} · 已发布: {{published}} · 待确认: {{unconfirmed}} · 失败: {{failed}}',
  },
  ebayReadinessReady: {
    ru: 'Карточка готова к публикации на eBay Sandbox',
    en: 'Card is ready for eBay Sandbox publishing',
    'zh-CN': '商品卡片已准备好发布到 eBay Sandbox',
  },
  ebayReadinessBlocked: {
    ru: 'Перед публикацией нужно устранить замечания',
    en: 'Resolve issues before publishing',
    'zh-CN': '发布前请先解决以下问题',
  },
  ebayListingIdLabel: {
    ru: 'Listing ID',
    en: 'Listing ID',
    'zh-CN': 'Listing ID',
  },
  ebayConfirmedReadback: {
    ru: 'Подтверждено чтением с eBay (read-back)',
    en: 'Confirmed via eBay read-back',
    'zh-CN': '已通过 eBay 回读确认',
  },
  ebayPublishRequiresApproval: {
    ru: 'Сначала одобрите карточку, затем публикуйте на eBay Sandbox.',
    en: 'Approve the card first before publishing to eBay Sandbox.',
    'zh-CN': '请先批准卡片，然后再发布到 eBay Sandbox。',
  },
} satisfies LocaleDictionary;
