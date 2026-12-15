import type { LocaleDictionary } from '../types';

export const marketplaceKeys = {
  marketTitle: {
    ru: 'Публикация в WooCommerce',
    en: 'WooCommerce Publishing',
    'zh-CN': 'WooCommerce 发布',
  },
  marketConnected: {
    ru: 'Магазин WooCommerce подключён',
    en: 'WooCommerce store connected',
    'zh-CN': 'WooCommerce 商店已连接',
  },
  marketDisconnected: {
    ru: 'Магазин WooCommerce недоступен',
    en: 'WooCommerce store unavailable',
    'zh-CN': 'WooCommerce 商店不可用',
  },
  marketDisconnectedHint: {
    ru: 'Магазин WooCommerce временно недоступен. Попробуйте проверить готовность чуть позже.',
    en: 'The WooCommerce store is temporarily unavailable. Try checking readiness again shortly.',
    'zh-CN': 'WooCommerce 商店暂时不可用，请稍后重试检查状态。',
  },
  marketBulkPublish: {
    ru: 'Опубликовать выбранные в магазин',
    en: 'Publish selected to store',
    'zh-CN': '将所选发布到商店',
  },
  marketPublishCard: {
    ru: 'Опубликовать в магазин',
    en: 'Publish to store',
    'zh-CN': '发布到商店',
  },
  marketCheckReadiness: {
    ru: 'Проверить готовность',
    en: 'Check readiness',
    'zh-CN': '检查发布就绪度',
  },
  marketRefreshStatus: {
    ru: 'Проверить статус',
    en: 'Refresh status',
    'zh-CN': '刷新状态',
  },
  marketOpenStore: {
    ru: 'Открыть магазин',
    en: 'Open store',
    'zh-CN': '打开商店',
  },
  marketOpenListing: {
    ru: 'Открыть в магазине',
    en: 'Open in store',
    'zh-CN': '在商店中打开',
  },
  marketOpenAdmin: {
    ru: 'Открыть в админке',
    en: 'Open in admin',
    'zh-CN': '在后台打开',
  },
  marketStatusPublished: {
    ru: 'Опубликовано',
    en: 'Published',
    'zh-CN': '已发布',
  },
  marketStatusUnconfirmed: {
    ru: 'Не подтверждено',
    en: 'Unconfirmed',
    'zh-CN': '待确认',
  },
  marketStatusSubmitted: {
    ru: 'Отправлено',
    en: 'Submitted',
    'zh-CN': '已提交',
  },
  marketStatusFailed: {
    ru: 'Ошибка публикации',
    en: 'Publish failed',
    'zh-CN': '发布失败',
  },
  marketStatusNotSubmitted: {
    ru: 'Не опубликовано',
    en: 'Not published',
    'zh-CN': '未发布',
  },
  marketBulkSummaryTitle: {
    ru: 'Результат публикации в WooCommerce',
    en: 'WooCommerce publish result',
    'zh-CN': 'WooCommerce 发布结果',
  },
  marketBulkSummaryCounts: {
    ru: 'Всего: {{total}} · Опубликовано: {{published}} · Не подтверждено: {{unconfirmed}} · С ошибкой: {{failed}}',
    en: 'Total: {{total}} · Published: {{published}} · Unconfirmed: {{unconfirmed}} · Failed: {{failed}}',
    'zh-CN': '总计: {{total}} · 已发布: {{published}} · 待确认: {{unconfirmed}} · 失败: {{failed}}',
  },
  marketReadinessReady: {
    ru: 'Карточка готова к публикации в магазин',
    en: 'Card is ready for store publishing',
    'zh-CN': '商品卡片已准备好发布到商店',
  },
  marketReadinessBlocked: {
    ru: 'Перед публикацией нужно устранить замечания',
    en: 'Resolve issues before publishing',
    'zh-CN': '发布前请先解决以下问题',
  },
  marketReadinessSeeAbove: {
    ru: 'См. замечания в блоке «Готовность к публикации» выше.',
    en: 'See the issues in the “Ready to publish” section above.',
    'zh-CN': '请查看上方「发布准备情况」中的问题。',
  },
  marketListingIdLabel: {
    ru: 'ID товара',
    en: 'Product ID',
    'zh-CN': '商品 ID',
  },
  marketConfirmedReadback: {
    ru: 'Подтверждено чтением из магазина',
    en: 'Confirmed via store read-back',
    'zh-CN': '已通过商店回读确认',
  },
  marketPublishRequiresApproval: {
    ru: 'Сначала одобрите карточку, затем публикуйте в магазин.',
    en: 'Approve the card first before publishing to the store.',
    'zh-CN': '请先批准卡片，然后再发布到商店。',
  },
} satisfies LocaleDictionary;
