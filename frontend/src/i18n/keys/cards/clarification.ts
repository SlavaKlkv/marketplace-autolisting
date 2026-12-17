/** Card i18n keys — clarification domain. */
import type { LocaleDictionary } from '../../types';

export const cardClarificationKeys = {
  clarificationFirstProduct: { ru: 'Первый товар', en: 'First product', 'zh-CN': '第一个商品' },
  clarificationSecondProduct: { ru: 'Второй товар', en: 'Second product', 'zh-CN': '第二个商品' },
  clarificationAttachSelected: {
    ru: 'Привязать к выбранным ({{count}})',
    en: 'Attach to selected ({{count}})',
    'zh-CN': '关联到已选商品（{{count}}）',
  },
  clarificationHeading: {
    ru: 'Вопросы и правки',
    en: 'Questions & edits',
    'zh-CN': '确认与修改',
  },
  clarificationOptionsShowMore: {
    ru: 'Показать ещё ({{count}})',
    en: 'Show more ({{count}})',
    'zh-CN': '显示更多（{{count}}）',
  },
  clarificationOptionsShowLess: {
    ru: 'Свернуть',
    en: 'Show less',
    'zh-CN': '收起',
  },
  clarificationOpenImage: {
    ru: 'Открыть изображение: {{alt}}',
    en: 'Open image: {{alt}}',
    'zh-CN': '打开图片：{{alt}}',
  },
  clarificationImageAria: {
    ru: 'Увеличенное изображение',
    en: 'Enlarged image',
    'zh-CN': '放大图片',
  },
  clarificationImageClose: {
    ru: 'Закрыть изображение',
    en: 'Close image',
    'zh-CN': '关闭图片',
  },
  clarificationAnswerPlaceholder: {
    ru: 'Напишите ответ',
    en: 'Write your answer',
    'zh-CN': '请输入回答',
  },
  sendAnswer: {
    ru: 'Отправить',
    en: 'Send',
    'zh-CN': '提交',
  },
  freeRequestLabel: {
    ru: 'Что поправить в карточке',
    en: 'Request a change',
    'zh-CN': '需要修改的内容',
  },
  freeRequestPlaceholder: {
    ru: 'Например: поправь название, убери лишний цвет или уточни размер',
    en: 'e.g. shorten title, remove unused color, clarify dimensions',
    'zh-CN': '例如：精简标题、删除多余颜色或补充尺寸',
  },
  sendRequest: {
    ru: 'Отправить правку',
    en: 'Send request',
    'zh-CN': '发送修改',
  },
  requestSent: {
    ru: 'Правка применена — карточка обновлена',
    en: 'Request applied — card updated',
    'zh-CN': '修改已应用 — 商品卡已更新',
  },
  clarificationAnswerSent: {
    ru: 'Ответ принят',
    en: 'Answer saved',
    'zh-CN': '回答已保存',
  },
  clarificationMerged: {
    ru: 'Товары объединены',
    en: 'Products merged',
    'zh-CN': '商品已合并',
  },
  clarificationKeptSeparate: {
    ru: 'Товары оставлены разными',
    en: 'Products kept separate',
    'zh-CN': '商品保持独立',
  },
} satisfies LocaleDictionary;
