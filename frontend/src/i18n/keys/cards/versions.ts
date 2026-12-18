/** Card i18n keys — versions domain. */
import type { LocaleDictionary } from '../../types';

export const cardVersionsKeys = {
  regenerateCard: {
    ru: 'Перегенерировать текст',
    en: 'Regenerate text',
    'zh-CN': '重新生成文案',
  },
  cardRegenerated: {
    ru: 'Карточка перегенерирована',
    en: 'Card regenerated',
    'zh-CN': '商品卡已重新生成',
  },
  cardRegeneratedHint: {
    ru: 'ИИ обновил текст карточки',
    en: 'AI refreshed the card text',
    'zh-CN': 'AI 已更新商品卡文案',
  },
  cardFieldRegenerated: {
    ru: 'Поле перегенерировано',
    en: 'Field regenerated',
    'zh-CN': '字段已重新生成',
  },
  cardFieldRegeneratedHint: {
    ru: 'ИИ обновил текст поля',
    en: 'AI refreshed the field',
    'zh-CN': 'AI 已更新该字段文案',
  },
  cardVersionsHeading: {
    ru: 'История версий',
    en: 'Version history',
    'zh-CN': '版本历史',
  },
  cardVersionsEmpty: {
    ru: 'История версий пуста',
    en: 'No version history',
    'zh-CN': '暂无版本历史',
  },
  cardVersionsShow: {
    ru: 'Показать историю',
    en: 'Show history',
    'zh-CN': '显示历史',
  },
  cardVersionsHide: {
    ru: 'Скрыть историю',
    en: 'Hide history',
    'zh-CN': '隐藏历史',
  },
  cardVersionsExpandAll: {
    ru: 'Развернуть все',
    en: 'Expand all',
    'zh-CN': '全部展开',
  },
  cardVersionsCollapseAll: {
    ru: 'Свернуть все',
    en: 'Collapse all',
    'zh-CN': '全部收起',
  },
  cardVersionsCurrent: {
    ru: 'Текущая',
    en: 'Current',
    'zh-CN': '当前',
  },
  cardVersionsRestoreAll: {
    ru: 'Подставить всю версию',
    en: 'Apply whole version',
    'zh-CN': '应用整个版本',
  },
  cardVersionsRestoreEditable: {
    ru: 'Применить редактируемые поля',
    en: 'Apply editable fields',
    'zh-CN': '应用可编辑字段',
  },
  cardVersionsRestoreFx: {
    ru: 'Подставить курсы',
    en: 'Apply rates',
    'zh-CN': '应用汇率',
  },
  cardVersionsCopyField: {
    ru: 'Копировать',
    en: 'Copy',
    'zh-CN': '复制',
  },
  cardVersionsCopied: {
    ru: 'Скопировано',
    en: 'Copied',
    'zh-CN': '已复制',
  },
  cardVersionsRestoreField: {
    ru: 'Подставить',
    en: 'Apply',
    'zh-CN': '应用',
  },
  cardVersionsRestored: {
    ru: 'Значения из v{{version}} подставлены',
    en: 'Values from v{{version}} applied',
    'zh-CN': '已应用 v{{version}} 的内容',
  },
  cardVersionsFieldRestored: {
    ru: 'v{{version}} генерация применена',
    en: 'v{{version}} generation applied',
    'zh-CN': '已应用 v{{version}} 的生成',
  },
  cardVersionsSameAsCurrent: {
    ru: 'Совпадает с текущим',
    en: 'Matches current',
    'zh-CN': '与当前一致',
  },
  cardVersionsChangedBadge: {
    ru: 'Отличается',
    en: 'Differs',
    'zh-CN': '有差异',
  },
  cardVersionsValueInVersion: {
    ru: 'В версии',
    en: 'In version',
    'zh-CN': '此版本',
  },
  cardVersionsValueCurrent: {
    ru: 'Сейчас',
    en: 'Current',
    'zh-CN': '当前',
  },
  cardVersionsEmptyValue: {
    ru: 'Пусто',
    en: 'Empty',
    'zh-CN': '空',
  },
  cardVersionsShowMore: {
    ru: 'Показать ещё ({{count}})',
    en: 'Show more ({{count}})',
    'zh-CN': '显示更多（{{count}}）',
  },
  cardVersionsShowLess: {
    ru: 'Свернуть список',
    en: 'Show less',
    'zh-CN': '收起列表',
  },
  cardVersionsLimitHint: {
    ru: 'Хранится до {{max}} последних версий',
    en: 'Keeps up to {{max}} latest versions',
    'zh-CN': '最多保留最近 {{max}} 个版本',
  },
  cardVersionsLoadError: {
    ru: 'Не удалось загрузить содержимое версии',
    en: 'Failed to load version details',
    'zh-CN': '无法加载版本详情',
  },
  cardVersionFieldTitle: {
    ru: 'Название',
    en: 'Title',
    'zh-CN': '标题',
  },
  cardVersionFieldShortDescription: {
    ru: 'Краткое описание',
    en: 'Short description',
    'zh-CN': '简短描述',
  },
  cardVersionFieldDescription: {
    ru: 'Описание',
    en: 'Description',
    'zh-CN': '描述',
  },
  cardVersionFieldBullets: {
    ru: 'Преимущества',
    en: 'Highlights',
    'zh-CN': '卖点',
  },
  cardVersionFieldPrice: {
    ru: 'Цена',
    en: 'Price',
    'zh-CN': '价格',
  },
  cardVersionFieldFx: {
    ru: 'Курсы валют',
    en: 'Exchange rates',
    'zh-CN': '汇率',
  },
  cardVersionFieldCategory: {
    ru: 'Категория',
    en: 'Category',
    'zh-CN': '类目',
  },
  cardVersionFieldAttributes: {
    ru: 'Характеристики',
    en: 'Specifications',
    'zh-CN': '规格参数',
  },
  cardVersionSourceGeneration: {
    ru: 'Генерация',
    en: 'Generation',
    'zh-CN': '初始生成',
  },
  cardVersionSourceManualEdit: {
    ru: 'Правка',
    en: 'Manual edit',
    'zh-CN': '手动编辑',
  },
  cardVersionSourceFxChange: {
    ru: 'Курсы валют',
    en: 'FX update',
    'zh-CN': '汇率更新',
  },
  cardVersionSourceRegenerate: {
    ru: 'Перегенерация',
    en: 'Regeneration',
    'zh-CN': '重新生成',
  },
  cardVersionSourceRestore: {
    ru: 'Восстановление',
    en: 'Restore',
    'zh-CN': '恢复版本',
  },
  cardVersionSourceFieldReview: {
    ru: 'Кандидат поля',
    en: 'Field candidate',
    'zh-CN': '候选字段',
  },
  cardVersionSourceClarification: {
    ru: 'Уточнение',
    en: 'Clarification',
    'zh-CN': '补充说明',
  },
  cardVersionSourceMedia: {
    ru: 'Фотографии',
    en: 'Photos',
    'zh-CN': '图片',
  },
  cardVersionSourceMatch: {
    ru: 'Сопоставление',
    en: 'Product match',
    'zh-CN': '商品匹配',
  },
} satisfies LocaleDictionary;
