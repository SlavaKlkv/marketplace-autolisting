/** Ключи списка карточек, редактора, медиа, обогащения, готовности и уточнений. */
import type { LocaleDictionary } from '../types';

export const cardKeys = {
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
  cardSourcesTitle: {
    ru: 'Источник',
    en: 'Source',
    'zh-CN': '来源',
  },
  cardSourcesTitlePlural: {
    ru: 'Источники ({{count}})',
    en: 'Sources ({{count}})',
    'zh-CN': '来源 ({{count}})',
  },
  cardSourcePreviewHint: {
    ru: 'Открыть предпросмотр в этом окне',
    en: 'Open preview in this window',
    'zh-CN': '在当前窗口预览',
  },
  cardSourceOpenFile: {
    ru: 'Скачать оригинал',
    en: 'Download original',
    'zh-CN': '下载原文件',
  },
  cardSourceExpired: {
    ru: 'Исходный файл удалён по сроку хранения.',
    en: 'The original file has expired and was removed.',
    'zh-CN': '原始文件已过期并被自动清理。',
  },
  cardSourceTruncated: {
    ru: 'Показан фрагмент файла. Скачайте оригинал, чтобы увидеть полностью.',
    en: 'Showing a portion of the file. Download the original to view everything.',
    'zh-CN': '仅显示部分内容，请下载原文件查看完整内容。',
  },
  cardSourcePageShort: {
    ru: 'стр. {{page}}',
    en: 'p. {{page}}',
    'zh-CN': '第 {{page}} 页',
  },
  cardSourceSheetShort: {
    ru: 'лист «{{sheet}}»',
    en: 'sheet "{{sheet}}"',
    'zh-CN': '工作表「{{sheet}}」',
  },
  cardSourcePreviewError: {
    ru: 'Не удалось загрузить предпросмотр исходного файла.',
    en: 'Failed to load source file preview.',
    'zh-CN': '无法加载源文件预览。',
  },
  cardSourceLocationsShowMore: {
    ru: 'Ещё {{count}}',
    en: '+{{count}} more',
    'zh-CN': '还有 {{count}} 项',
  },
  cardSourceLocationsShowLess: {
    ru: 'Свернуть',
    en: 'Collapse',
    'zh-CN': '收起',
  },
  extractionRouteDeterministic: {
    ru: 'Извлечено напрямую',
    en: 'Direct extract',
    'zh-CN': '直接提取',
  },
  extractionRouteDeterministicHint: {
    ru: 'Высокое доверие: извлечено напрямую из таблицы или текстового слоя',
    en: 'High trust: extracted directly from table or text layer',
    'zh-CN': '高可信度：直接从表格或文本层提取',
  },
  extractionRouteOcr: {
    ru: 'Отсканировано',
    en: 'Scanned',
    'zh-CN': '扫描识别',
  },
  extractionRouteOcrHint: {
    ru: 'Распознано со скана или фото — стоит сверить цифры и артикулы',
    en: 'Recognized from scan or photo — check numbers and SKUs',
    'zh-CN': '从扫描件或图片识别，建议核对数字与货号',
  },
  extractionRouteLlm: {
    ru: 'Распознано ИИ',
    en: 'AI vision',
    'zh-CN': 'AI 识别',
  },
  extractionRouteLlmHint: {
    ru: 'Требует проверки: распознано ИИ с изображения, возможны неточности',
    en: 'Needs verification: extracted by AI from image, may contain inaccuracies',
    'zh-CN': '需核对：由 AI 从图像识别，可能存在误差',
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
  categorySuggestionsLabel: {
    ru: 'Варианты:',
    en: 'Suggestions:',
    'zh-CN': '建议类目：',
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
  mediaNoPhoto: {
    ru: 'Фото не прикреплены',
    en: 'No photos attached',
    'zh-CN': '暂无图片',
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
  rejectCard: {
    ru: 'Отклонить',
    en: 'Reject',
    'zh-CN': '拒绝',
  },
  enrichmentHeading: {
    ru: 'Предложения по улучшению',
    en: 'Suggested improvements',
    'zh-CN': '优化建议',
  },
  enrichmentEmpty: {
    ru: 'Дополнительных предложений пока нет',
    en: 'No additional suggestions yet',
    'zh-CN': '暂无补充建议',
  },
  acceptSuitable: {
    ru: 'Применить подходящие',
    en: 'Apply suitable',
    'zh-CN': '采纳合适项',
  },
  mediaHeading: {
    ru: 'Фотографии товара',
    en: 'Product photos',
    'zh-CN': '商品图片',
  },
  mediaEmpty: {
    ru: 'Фотографии ещё не прикреплены',
    en: 'No photos attached yet',
    'zh-CN': '暂无图片',
  },
  mediaPrimary: {
    ru: 'главное фото',
    en: 'main photo',
    'zh-CN': '主图',
  },
  mediaExcluded: {
    ru: 'скрыто',
    en: 'hidden',
    'zh-CN': '已隐藏',
  },
  mediaTapToAdd: {
    ru: 'Нажмите, чтобы выбрать фото',
    en: 'Tap to choose photos',
    'zh-CN': '点击选择照片',
  },
  mediaTapHint: {
    ru: 'Можно выбрать одно или несколько фото (JPEG, PNG, WEBP)',
    en: 'Select one or multiple photos (JPEG, PNG, WEBP)',
    'zh-CN': '可选择一张或多张照片（JPEG、PNG、WEBP）',
  },
  mediaAddMore: {
    ru: 'Добавить фото',
    en: 'Add photos',
    'zh-CN': '添加照片',
  },
  mediaUploading: {
    ru: 'Загружаем фото {{current}} из {{total}}…',
    en: 'Uploading photo {{current}} of {{total}}…',
    'zh-CN': '正在上传第 {{current}} / {{total}} 张照片…',
  },
  mediaUploaded: {
    ru: 'Фотографии добавлены',
    en: 'Photos added',
    'zh-CN': '照片已添加',
  },
  mediaSetPrimary: {
    ru: 'Сделать главным',
    en: 'Set as main',
    'zh-CN': '设为主图',
  },
  mediaOrganizeHeading: {
    ru: 'Разложить фото и товары',
    en: 'Organize photos and products',
    'zh-CN': '整理照片和商品',
  },
  mediaTargetCard: {
    ru: 'Другая карточка',
    en: 'Target card',
    'zh-CN': '目标商品卡',
  },
  mediaToMove: {
    ru: 'Фото для переноса',
    en: 'Photo to move',
    'zh-CN': '要移动的照片',
  },
  mediaMove: {
    ru: 'Перенести фото',
    en: 'Move photo',
    'zh-CN': '移动照片',
  },
  cardsMerge: {
    ru: 'Объединить карточки',
    en: 'Merge cards',
    'zh-CN': '合并商品卡',
  },
  mediaDelete: {
    ru: 'Удалить',
    en: 'Delete',
    'zh-CN': '删除',
  },
  mediaDeleted: {
    ru: 'Фото удалено',
    en: 'Photo deleted',
    'zh-CN': '照片已删除',
  },
  mediaPrimaryUpdated: {
    ru: 'Главное фото обновлено',
    en: 'Main photo updated',
    'zh-CN': '主图已更新',
  },
  mediaGalleryAria: {
    ru: 'Выбрать фотографии товара',
    en: 'Choose product photos',
    'zh-CN': '选择商品照片',
  },
  mediaOpenLightbox: {
    ru: 'Открыть увеличенный просмотр',
    en: 'Open enlarged photo view',
    'zh-CN': '打开大图预览',
  },
  mediaLightboxAria: {
    ru: 'Увеличенный просмотр фотографий',
    en: 'Enlarged photo gallery',
    'zh-CN': '大图相册',
  },
  mediaLightboxClose: {
    ru: 'Закрыть просмотр',
    en: 'Close gallery',
    'zh-CN': '关闭预览',
  },
  mediaLightboxPrev: {
    ru: 'Предыдущее фото',
    en: 'Previous photo',
    'zh-CN': '上一张',
  },
  mediaLightboxNext: {
    ru: 'Следующее фото',
    en: 'Next photo',
    'zh-CN': '下一张',
  },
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
  clarificationHeading: {
    ru: 'Вопросы и правки',
    en: 'Questions & edits',
    'zh-CN': '确认与修改',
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
  staleApproval: {
    ru: 'Карточка обновилась — откройте её снова и повторите действие',
    en: 'The card was updated — open it again and confirm',
    'zh-CN': '商品卡已更新，请重新打开后再确认',
  },
  regenerateCard: {
    ru: 'Перегенерировать текст',
    en: 'Regenerate text',
    'zh-CN': '重新生成文案',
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
  cardRegenerated: {
    ru: 'Карточка перегенерирована',
    en: 'Card regenerated',
    'zh-CN': '商品卡已重新生成',
  },
  cardFieldRegenerated: {
    ru: 'Поле перегенерировано',
    en: 'Field regenerated',
    'zh-CN': '字段已重新生成',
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
    ru: 'Поле из v{{version}} подставлено',
    en: 'Field from v{{version}} applied',
    'zh-CN': '已应用 v{{version}} 的字段',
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
  aiDecisionRetry: {
    ru: 'Повторить с ИИ',
    en: 'Retry with AI',
    'zh-CN': '使用 AI 重试',
  },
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
  exportsHeading: {
    ru: 'Экспорт карточек',
    en: 'Export cards',
    'zh-CN': '导出商品卡',
  },
  exportsRun: {
    ru: 'Экспортировать',
    en: 'Export',
    'zh-CN': '导出',
  },
  exportsRefresh: {
    ru: 'Обновить экспорт',
    en: 'Refresh export',
    'zh-CN': '更新导出',
  },
  exportsEmpty: {
    ru: 'Экспортов пока нет',
    en: 'No exports yet',
    'zh-CN': '暂无导出',
  },
  exportsDownload: {
    ru: 'Скачать',
    en: 'Download',
    'zh-CN': '下载',
  },
  exportsCreated: {
    ru: 'Экспорт создан',
    en: 'Export created',
    'zh-CN': '导出已创建',
  },
  exportsUpdated: {
    ru: 'Новые файлы экспорта созданы',
    en: 'New export files created',
    'zh-CN': '已生成新的导出文件',
  },
  exportsUpToDate: {
    ru: 'Экспорт уже актуален — изменений в карточках нет',
    en: 'Export is already up to date — no card changes',
    'zh-CN': '导出已是最新 — 商品卡无变更',
  },
  exportsError: {
    ru: 'Не удалось обновить экспорт',
    en: 'Failed to update export',
    'zh-CN': '无法更新导出',
  },
  instructionsEditHeading: {
    ru: 'Инструкции задачи',
    en: 'Task instructions',
    'zh-CN': '任务说明',
  },
  instructionsEditPlaceholder: {
    ru: 'Введите дополнительные инструкции для задачи',
    en: 'Enter additional instructions for the task',
    'zh-CN': '输入任务的附加说明',
  },
  instructionsSave: {
    ru: 'Сохранить инструкции',
    en: 'Save instructions',
    'zh-CN': '保存说明',
  },
  instructionsSaved: {
    ru: 'Инструкции обновлены',
    en: 'Instructions updated',
    'zh-CN': '说明已更新',
  },
  fxRefreshHeading: {
    ru: 'Курсы валют (FX)',
    en: 'Exchange rates (FX)',
    'zh-CN': '汇率 (FX)',
  },
  fxRefreshButton: {
    ru: 'Обновить курсы',
    en: 'Refresh rates',
    'zh-CN': '刷新汇率',
  },
  fxRefreshed: {
    ru: 'Курсы обновлены (новых версий: {{newVersions}}, без изменений: {{unchanged}})',
    en: 'Rates refreshed (new versions: {{newVersions}}, unchanged: {{unchanged}})',
    'zh-CN': '汇率已刷新（新版本：{{newVersions}}，未变更：{{unchanged}}）',
  },
  fxRatesUpdated: {
    ru: 'Курсы валют обновлены',
    en: 'Exchange rates updated',
    'zh-CN': '汇率已更新',
  },
  fxRefreshError: {
    ru: 'Не удалось обновить курсы валют',
    en: 'Failed to refresh exchange rates',
    'zh-CN': '刷新汇率失败',
  },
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
} satisfies LocaleDictionary;
