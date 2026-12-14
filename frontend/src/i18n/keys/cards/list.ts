/** Card i18n keys — list domain. */
import type { LocaleDictionary } from '../../types';

export const cardListKeys = {
  cardsListLabel: {
    ru: 'Товары из каталога',
    en: 'Catalog products',
    'zh-CN': '目录商品',
  },
  bulkApprove: {
    ru: 'Одобрить выбранные',
    en: 'Approve selected',
    'zh-CN': '批准所选',
  },
  bulkReject: {
    ru: 'Отклонить выбранные',
    en: 'Reject selected',
    'zh-CN': '拒绝所选',
  },
  selectAllCards: {
    ru: 'Выбрать все',
    en: 'Select all',
    'zh-CN': '全选',
  },
  collapseCardsList: {
    ru: 'Свернуть',
    en: 'Collapse',
    'zh-CN': '收起',
  },
  expandCardsList: {
    ru: 'Развернуть',
    en: 'Expand',
    'zh-CN': '展开',
  },
  openCard: {
    ru: 'Проверить',
    en: 'Review',
    'zh-CN': '核对',
  },
  openCardActive: {
    ru: 'Открыта',
    en: 'Open',
    'zh-CN': '已打开',
  },
  backToCatalog: {
    ru: 'Назад к списку',
    en: 'Back to list',
    'zh-CN': '返回列表',
  },
  cardsPaginationLabel: {
    ru: 'Страница {{page}} из {{total}}',
    en: 'Page {{page}} of {{total}}',
    'zh-CN': '第 {{page}} / {{total}} 页',
  },
  cardsPerPageLabel: {
    ru: 'по {{perPage}} на странице',
    en: '{{perPage}} per page',
    'zh-CN': '每页 {{perPage}} 项',
  },
  paginationSummary: {
    ru: 'Показаны {{from}}–{{to}} из {{total}}',
    en: 'Showing {{from}}–{{to}} of {{total}}',
    'zh-CN': '显示第 {{from}}–{{to}} 项，共 {{total}} 项',
  },
  paginationPerPageLabel: {
    ru: 'На странице',
    en: 'Per page',
    'zh-CN': '每页',
  },
  paginationPerPageAriaLabel: {
    ru: 'Записей на странице',
    en: 'Items per page',
    'zh-CN': '每页条数',
  },
  paginationPrevPage: {
    ru: 'Предыдущая страница',
    en: 'Previous page',
    'zh-CN': '上一页',
  },
  paginationNextPage: {
    ru: 'Следующая страница',
    en: 'Next page',
    'zh-CN': '下一页',
  },
  paginationPageNumber: {
    ru: 'Страница {{page}}',
    en: 'Page {{page}}',
    'zh-CN': '第 {{page}} 页',
  },
  paginationJumpAriaLabel: {
    ru: 'Страница {{page}}. Ввести номер страницы',
    en: 'Page {{page}}. Enter page number',
    'zh-CN': '第 {{page}} 页，输入页码',
  },
  paginationJumpTitle: {
    ru: 'Перейти к странице по номеру',
    en: 'Go to page number',
    'zh-CN': '跳转到指定页',
  },
  paginationJumpInputAriaLabel: {
    ru: 'Номер страницы от 1 до {{total}}',
    en: 'Page number from 1 to {{total}}',
    'zh-CN': '页码（1 至 {{total}}）',
  },
  paginationJumpInputTitle: {
    ru: 'Введите номер от 1 до {{total}} и нажмите Enter или кнопку перехода',
    en: 'Enter a number from 1 to {{total}} and press Enter or confirm',
    'zh-CN': '输入 1 至 {{total}} 的页码并按回车或确认',
  },
  paginationJumpSubmitAriaLabel: {
    ru: 'Подтвердить номер страницы',
    en: 'Confirm page number',
    'zh-CN': '确认页码',
  },
  paginationJumpSubmitTitle: {
    ru: 'Подтвердить',
    en: 'Confirm',
    'zh-CN': '确认',
  },
  paginationJumpInvalid: {
    ru: 'Введите целый номер страницы от 1 до {{total}}',
    en: 'Enter a whole page number from 1 to {{total}}',
    'zh-CN': '请输入 1 至 {{total}} 之间的整数页码',
  },
  previousCard: {
    ru: 'Предыдущая карточка',
    en: 'Previous card',
    'zh-CN': '上一张商品卡',
  },
  nextCard: {
    ru: 'Следующая карточка',
    en: 'Next card',
    'zh-CN': '下一张商品卡',
  },
} satisfies LocaleDictionary;
