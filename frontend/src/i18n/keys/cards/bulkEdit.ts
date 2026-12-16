/** Card i18n keys — bulkEdit domain. */
import type { LocaleDictionary } from '../../types';

export const cardBulkEditKeys = {
  bulkEdit: {
    ru: 'Массово изменить',
    en: 'Bulk edit',
    'zh-CN': '批量编辑',
  },
  bulkEditTitle: {
    ru: 'Массовое редактирование ({{count}})',
    en: 'Bulk edit ({{count}})',
    'zh-CN': '批量编辑（{{count}}）',
  },
  bulkEditFieldLabel: {
    ru: 'Поле',
    en: 'Field',
    'zh-CN': '字段',
  },
  bulkEditValueLabel: {
    ru: 'Новое значение',
    en: 'New value',
    'zh-CN': '新值',
  },
  bulkEditValuePlaceholder: {
    ru: 'Например, USD',
    en: 'e.g. USD',
    'zh-CN': '例如 USD',
  },
  bulkEditFieldCurrency: {
    ru: 'Валюта',
    en: 'Currency',
    'zh-CN': '货币',
  },
  bulkEditFieldPrice: {
    ru: 'Цена',
    en: 'Price',
    'zh-CN': '价格',
  },
  bulkEditFieldTitle: {
    ru: 'Заголовок',
    en: 'Title',
    'zh-CN': '标题',
  },
  bulkEditFieldDescription: {
    ru: 'Описание',
    en: 'Description',
    'zh-CN': '描述',
  },
  bulkEditPreview: {
    ru: 'Предпросмотр',
    en: 'Preview',
    'zh-CN': '预览',
  },
  bulkEditApply: {
    ru: 'Применить',
    en: 'Apply',
    'zh-CN': '应用',
  },
  bulkEditClose: {
    ru: 'Закрыть',
    en: 'Close',
    'zh-CN': '关闭',
  },
  bulkEditCancel: {
    ru: 'Отмена',
    en: 'Cancel',
    'zh-CN': '取消',
  },
  bulkEditPreviewHeading: {
    ru: 'Предпросмотр изменений',
    en: 'Preview changes',
    'zh-CN': '更改预览',
  },
  bulkEditNoChanges: {
    ru: 'Без изменений',
    en: 'No changes',
    'zh-CN': '无更改',
  },
  bulkEditConfirmTitle: {
    ru: 'Применить массовые изменения?',
    en: 'Apply bulk changes?',
    'zh-CN': '确认应用批量更改？',
  },
  bulkEditConfirmMessage: {
    ru: 'Будет обновлено карточек: {{count}}. При конфликте версий изменения будут отклонены.',
    en: '{{count}} cards will be updated. Version conflicts will be rejected.',
    'zh-CN': '将更新 {{count}} 张商品卡。如发生版本冲突，更改将被拒绝。',
  },
  bulkEditPreviewError: {
    ru: 'Не удалось построить предпросмотр изменений. Попробуйте ещё раз.',
    en: 'Could not build change preview. Please try again.',
    'zh-CN': '无法生成更改预览，请重试。',
  },
  bulkEditApplyError: {
    ru: 'Не удалось применить изменения. Обновите предпросмотр и попробуйте снова.',
    en: 'Could not apply changes. Refresh the preview and try again.',
    'zh-CN': '无法应用更改，请刷新预览后重试。',
  },
  bulkEditApplied: {
    ru: 'Массовые изменения применены (карточек: {{count}})',
    en: 'Bulk changes applied ({{count}} cards)',
    'zh-CN': '已应用批量更改（{{count}} 张商品卡）',
  },
  bulkEditCancelled: {
    ru: 'Массовое редактирование отменено',
    en: 'Bulk edit cancelled',
    'zh-CN': '已取消批量编辑',
  },
} satisfies LocaleDictionary;
