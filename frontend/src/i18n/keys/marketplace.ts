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
  marketIssueHintFingerprintMissing: {
    ru: 'Одобрите карточку — так зафиксируется согласованный fingerprint.',
    en: 'Approve the card to lock the agreed fingerprint.',
    'zh-CN': '请先批准卡片以锁定一致的 fingerprint。',
  },
  marketIssueHintFingerprintConflict: {
    ru: 'Карточка изменилась после одобрения. Одобрите её снова.',
    en: 'The card changed after approval. Approve it again.',
    'zh-CN': '卡片在批准后已更改，请重新批准。',
  },
  marketIssueHintPriceNotConfirmed: {
    ru: 'Откройте поле цены и подтвердите сумму продажи.',
    en: 'Open the price field and confirm the selling price.',
    'zh-CN': '打开价格字段并确认售价。',
  },
  marketIssueHintPriceMissing: {
    ru: 'Укажите цену продажи в карточке.',
    en: 'Enter the selling price on the card.',
    'zh-CN': '请在卡片中填写售价。',
  },
  marketIssueHintPriceInvalid: {
    ru: 'Исправьте цену: положительное число, не больше 2 знаков после запятой.',
    en: 'Fix the price: a positive number with at most 2 decimal places.',
    'zh-CN': '请修正价格：正数，最多两位小数。',
  },
  marketIssueHintCurrencyMismatch: {
    ru: 'Смените валюту карточки на валюту магазина или наоборот в настройках магазина.',
    en: 'Change the card currency to match the store, or update the store currency.',
    'zh-CN': '请将卡片货币改为与商店一致，或调整商店货币。',
  },
  marketIssueHintCurrencyInvalid: {
    ru: 'Укажите валюту в формате ISO 4217 (например, RUB).',
    en: 'Use an ISO 4217 currency code (for example, RUB).',
    'zh-CN': '请使用 ISO 4217 货币代码（例如 RUB）。',
  },
  marketIssueHintCurrencyUnsupported: {
    ru: 'Выберите валюту, которую поддерживает выбранная площадка.',
    en: 'Pick a currency supported by the selected marketplace.',
    'zh-CN': '请选择该平台支持的货币。',
  },
  marketIssueHintTitleMissing: {
    ru: 'Заполните заголовок товара.',
    en: 'Fill in the product title.',
    'zh-CN': '请填写商品标题。',
  },
  marketIssueHintTitleTooLong: {
    ru: 'Сократите заголовок до допустимой длины.',
    en: 'Shorten the title to the allowed length.',
    'zh-CN': '请将标题缩短到允许长度。',
  },
  marketIssueHintSkuInvalid: {
    ru: 'Исправьте SKU: латиница, цифры, «-» и «_», до 64 символов.',
    en: 'Fix the SKU: letters, digits, "-" and "_", up to 64 characters.',
    'zh-CN': '请修正 SKU：字母、数字、「-」和「_」，最多 64 个字符。',
  },
  marketIssueHintDescriptionMissing: {
    ru: 'Добавьте описание товара (можно опубликовать и без него).',
    en: 'Add a product description (publishing without one is still allowed).',
    'zh-CN': '请添加商品描述（也可以不填直接发布）。',
  },
  marketIssueHintImagesMissing: {
    ru: 'Добавьте хотя бы одно фото товара.',
    en: 'Add at least one product photo.',
    'zh-CN': '请至少添加一张商品图片。',
  },
  marketIssueHintQuantityInvalid: {
    ru: 'Количество не может быть отрицательным.',
    en: 'Quantity cannot be negative.',
    'zh-CN': '数量不能为负数。',
  },
  marketIssueHintVersionConflict: {
    ru: 'Обновите карточку и повторите проверку готовности.',
    en: 'Refresh the card and check readiness again.',
    'zh-CN': '请刷新卡片后再次检查就绪状态。',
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
