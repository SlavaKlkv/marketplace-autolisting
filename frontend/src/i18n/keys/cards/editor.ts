/** Card i18n keys — editor domain. */
import type { LocaleDictionary } from '../../types';

export const cardEditorKeys = {
  cardLocaleLabel: {
    ru: 'Язык карточки',
    en: 'Card language',
    'zh-CN': '商品卡语言',
  },
  cardLocaleTranslating: {
    ru: 'Переводим…',
    en: 'Translating…',
    'zh-CN': '正在翻译…',
  },
  sideBySideHeading: {
    ru: 'Карточка товара',
    en: 'Product card',
    'zh-CN': '商品卡详情',
  },
  originalColumn: {
    ru: 'Из каталога',
    en: 'From catalog',
    'zh-CN': '目录原文',
  },
  localizedColumn: {
    ru: 'Для маркетплейса',
    en: 'For marketplace',
    'zh-CN': '平台展示',
  },
  marketplaceTargetLabel: {
    ru: 'Площадка',
    en: 'Marketplace',
    'zh-CN': '平台',
  },
  factLabelSku: {
    ru: 'Артикул',
    en: 'SKU',
    'zh-CN': '货号',
  },
  factLabelBrand: {
    ru: 'Бренд',
    en: 'Brand',
    'zh-CN': '品牌',
  },
  factLabelPrice: {
    ru: 'Цена',
    en: 'Price',
    'zh-CN': '价格',
  },
  factLabelCategory: {
    ru: 'Категория',
    en: 'Category',
    'zh-CN': '类目',
  },
  categoryOriginDeterministic: {
    ru: 'По правилу',
    en: 'Rule-based',
    'zh-CN': '规则匹配',
  },
  categoryOriginExternalWeb: {
    ru: 'Найдено в сети',
    en: 'Found on web',
    'zh-CN': '网络搜索',
  },
  categoryOriginGenerated: {
    ru: 'Сгенерировано ИИ',
    en: 'AI generated',
    'zh-CN': 'AI生成',
  },
  categoryOriginSourceDocument: {
    ru: 'Из документа',
    en: 'From document',
    'zh-CN': '文档来源',
  },
  categoryOriginUserInput: {
    ru: 'Вручную',
    en: 'Manual',
    'zh-CN': '手动填写',
  },
  categorySuggestionsShow: {
    ru: 'Варианты ({{count}})',
    en: 'Suggestions ({{count}})',
    'zh-CN': '建议类目 ({{count}})',
  },
  categorySuggestionsHide: {
    ru: 'Скрыть варианты',
    en: 'Hide suggestions',
    'zh-CN': '隐藏建议类目',
  },
  categorySuggestionSourceDomain: {
    ru: 'источник: {{domain}}',
    en: 'source: {{domain}}',
    'zh-CN': '来源：{{domain}}',
  },
  factLabelTitle: {
    ru: 'Название',
    en: 'Title',
    'zh-CN': '标题',
  },
  factLabelDescription: {
    ru: 'Описание',
    en: 'Description',
    'zh-CN': '描述',
  },
  factLabelModel: {
    ru: 'Модель',
    en: 'Model',
    'zh-CN': '型号',
  },
  factLabelColor: {
    ru: 'Цвет',
    en: 'Color',
    'zh-CN': '颜色',
  },
  factLabelMaterial: {
    ru: 'Материал',
    en: 'Material',
    'zh-CN': '材质',
  },
  factLabelDimensions: {
    ru: 'Размеры',
    en: 'Dimensions',
    'zh-CN': '尺寸',
  },
  factLabelWeight: {
    ru: 'Вес',
    en: 'Weight',
    'zh-CN': '重量',
  },
  factLabelWarranty: {
    ru: 'Гарантия',
    en: 'Warranty',
    'zh-CN': '保修',
  },
  saveChanges: {
    ru: 'Сохранить изменения',
    en: 'Save changes',
    'zh-CN': '保存修改',
  },
  resetChanges: {
    ru: 'Сбросить',
    en: 'Reset',
    'zh-CN': '重置',
  },
  cardSaved: {
    ru: 'Изменения сохранены',
    en: 'Changes saved',
    'zh-CN': '修改已保存',
  },
  unsavedChangesHint: {
    ru: 'Сохраните правки перед одобрением карточки',
    en: 'Save changes before approving the card',
    'zh-CN': '批准商品卡前请先保存修改',
  },
  titlePlaceholder: {
    ru: 'Введите название товара',
    en: 'Enter product title',
    'zh-CN': '请输入商品标题',
  },
  descriptionPlaceholder: {
    ru: 'Добавьте описание товара',
    en: 'Add product description',
    'zh-CN': '请输入商品描述',
  },
  priceAmountLabel: {
    ru: 'Цена',
    en: 'Price',
    'zh-CN': '价格',
  },
  priceAmountPlaceholder: {
    ru: 'Не указана',
    en: 'Not set',
    'zh-CN': '未填写',
  },
  priceCurrencyLabel: {
    ru: 'Валюта',
    en: 'Currency',
    'zh-CN': '币种',
  },
  priceInvalidError: {
    ru: 'Введите корректную неотрицательную сумму',
    en: 'Enter a valid non-negative amount',
    'zh-CN': '请输入有效的非负金额',
  },
  categoryPlaceholder: {
    ru: 'Электроника / Гаджеты',
    en: 'Electronics / Gadgets',
    'zh-CN': '电子产品 / 数码设备',
  },
  fieldPlaceholderEmpty: {
    ru: 'Не указано',
    en: 'Not specified',
    'zh-CN': '未填写',
  },
  priceNotSet: {
    ru: 'Цена не указана',
    en: 'Price not set',
    'zh-CN': '未设置价格',
  },
  categoryNotSet: {
    ru: 'Без категории',
    en: 'No category',
    'zh-CN': '无类目',
  },
  specsHeading: {
    ru: 'Характеристики',
    en: 'Specifications',
    'zh-CN': '规格参数',
  },
  descriptionHeading: {
    ru: 'Описание',
    en: 'Description',
    'zh-CN': '商品描述',
  },
  originalSourceHeading: {
    ru: 'Оригинал',
    en: 'Original',
    'zh-CN': '原文',
  },
  cardFactsHeading: {
    ru: 'Поля карточки',
    en: 'Card fields',
    'zh-CN': '商品字段',
  },
  originalMarker: {
    ru: 'Оригинал',
    en: 'Original',
    'zh-CN': '原文',
  },
  approveCard: {
    ru: 'Одобрить карточку',
    en: 'Approve card',
    'zh-CN': '批准商品卡',
  },
  rejectCard: {
    ru: 'Отклонить',
    en: 'Reject',
    'zh-CN': '拒绝',
  },
  approveCardSuccess: {
    ru: 'Карточка одобрена',
    en: 'Card approved',
    'zh-CN': '商品卡已批准',
  },
  rejectCardSuccess: {
    ru: 'Карточка отклонена',
    en: 'Card rejected',
    'zh-CN': '商品卡已拒绝',
  },
  staleApproval: {
    ru: 'Карточка обновилась — откройте её снова и повторите действие',
    en: 'The card was updated — open it again and confirm',
    'zh-CN': '商品卡已更新，请重新打开后再确认',
  },
  regenerateField: {
    ru: 'Перегенерировать',
    en: 'Regenerate',
    'zh-CN': '重新生成',
  },
  regenerateTitleAria: {
    ru: 'Перегенерировать название',
    en: 'Regenerate title',
    'zh-CN': '重新生成标题',
  },
  regenerateDescriptionAria: {
    ru: 'Перегенерировать описание',
    en: 'Regenerate description',
    'zh-CN': '重新生成描述',
  },
  fieldReviewAccept: {
    ru: 'Принять',
    en: 'Accept',
    'zh-CN': '采纳',
  },
  fieldReviewReject: {
    ru: 'Отклонить',
    en: 'Reject',
    'zh-CN': '拒绝',
  },
} satisfies LocaleDictionary;
