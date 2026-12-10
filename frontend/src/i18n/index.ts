/** Ресурсы локализации интерфейса (`ui_locale`: ru, en, zh-CN), независимые от языка карточек. */
import i18n from 'i18next';
import { initReactI18next } from 'react-i18next';

const sharedReviewKeys = {
  // Навигация и тема
  navLabel: {
    ru: 'Режим работы',
    en: 'Workspace mode',
    'zh-CN': '工作模式',
  },
  themeGroupLabel: {
    ru: 'Тема оформления',
    en: 'Color theme',
    'zh-CN': '主题模式',
  },
  themeDark: {
    ru: 'Тёмная тема',
    en: 'Dark theme',
    'zh-CN': '深色主题',
  },
  themeLight: {
    ru: 'Светлая тема',
    en: 'Light theme',
    'zh-CN': '浅色主题',
  },
  themeSystem: {
    ru: 'Как в системе',
    en: 'System theme',
    'zh-CN': '跟随系统',
  },

  // Шаги сценария продавца
  stepUpload: {
    ru: 'Загрузка каталога',
    en: 'Upload catalog',
    'zh-CN': '上传目录',
  },
  stepProcessing: {
    ru: 'Подготовка карточек',
    en: 'Preparing cards',
    'zh-CN': '生成商品卡',
  },
  stepReview: {
    ru: 'Проверка и размещение',
    en: 'Review & publish',
    'zh-CN': '核对并发布',
  },

  // Шаг 1: Загрузка
  dropzoneTitle: {
    ru: 'Перетащите каталог или прайс-лист сюда',
    en: 'Drop your catalog or price list here',
    'zh-CN': '将商品目录或价格表拖放到此处',
  },
  dropzoneHint: {
    ru: 'или нажмите, чтобы выбрать файлы с устройства',
    en: 'or click to choose files from your device',
    'zh-CN': '或点击从设备选择文件',
  },
  dropzoneAction: {
    ru: 'Выбрать файлы',
    en: 'Choose files',
    'zh-CN': '选择文件',
  },
  formatsLine: {
    ru: 'Форматы: {{formats}}',
    en: 'Formats: {{formats}}',
    'zh-CN': '支持格式：{{formats}}',
  },
  limitsLine: {
    ru: 'Лимиты: до {{maxFileSize}} МБ на файл · до {{maxFiles}} файлов · PDF до {{maxPdfPages}} стр.',
    en: 'Limits: up to {{maxFileSize}} MiB/file · up to {{maxFiles}} files · PDF up to {{maxPdfPages}} pages',
    'zh-CN':
      '限制：单文件 ≤ {{maxFileSize}} MiB · ≤ {{maxFiles}} 个文件 · PDF ≤ {{maxPdfPages}} 页',
  },
  instructionsToggle: {
    ru: 'Добавить пожелания к карточкам (необязательно)',
    en: 'Add notes for card generation (optional)',
    'zh-CN': '添加生成要求（可选）',
  },
  recentUploadsTitle: {
    ru: 'Недавние загрузки',
    en: 'Recent uploads',
    'zh-CN': '最近上传',
  },
  recentFilesCount: {
    ru: 'Файлов: {{count}}',
    en: '{{count}} file(s)',
    'zh-CN': '{{count}} 个文件',
  },
  uploadNewCatalog: {
    ru: 'Загрузить новый каталог',
    en: 'Upload another catalog',
    'zh-CN': '上传新目录',
  },

  // Шаг 2 и 3: Статусы и прогресс
  reviewHeading: {
    ru: 'Проверка карточек',
    en: 'Review cards',
    'zh-CN': '核对商品卡',
  },
  processingHeading: {
    ru: 'Готовим карточки товаров',
    en: 'Preparing your product cards',
    'zh-CN': '正在生成商品卡',
  },
  reviewEmpty: {
    ru: 'После загрузки каталога карточки товаров появятся здесь.',
    en: 'Once your catalog is uploaded, product cards will appear here.',
    'zh-CN': '上传目录后，商品卡将显示在这里。',
  },
  reviewWaitingCards: {
    ru: 'Разбираем страницы каталога и ищем товары — это займёт немного времени.',
    en: 'Reading catalog pages and extracting products — this may take a moment.',
    'zh-CN': '正在解析目录页面并识别商品 — 请稍候。',
  },
  processingStageHint: {
    ru: 'Этап {{done}} из {{total}}',
    en: 'Step {{done}} of {{total}}',
    'zh-CN': '第 {{done}} / {{total}} 步',
  },
  cardsSummaryLine: {
    ru: 'Найдено товаров: {{total}} · Одобрено: {{approved}}',
    en: 'Products found: {{total}} · Approved: {{approved}}',
    'zh-CN': '已识别商品：{{total}} · 已批准：{{approved}}',
  },
  cardUntitled: {
    ru: 'Товар без названия',
    en: 'Untitled product',
    'zh-CN': '未命名商品',
  },
  openOtherUpload: {
    ru: 'Открыть по коду загрузки',
    en: 'Open by upload code',
    'zh-CN': '通过上传编号打开',
  },
  hideOpenOther: {
    ru: 'Скрыть',
    en: 'Hide',
    'zh-CN': '收起',
  },
  jobIdLabel: {
    ru: 'ID загрузки',
    en: 'Upload ID',
    'zh-CN': '上传 ID',
  },
  jobIdPlaceholder: {
    ru: 'Вставьте ID загрузки',
    en: 'Paste upload ID',
    'zh-CN': '粘贴上传 ID',
  },
  loadJob: {
    ru: 'Открыть',
    en: 'Open',
    'zh-CN': '打开',
  },

  // Человеческие статусы обработки (workflow_status)
  wfAwaitingUploadLabel: {
    ru: 'Ожидает загрузки',
    en: 'Awaiting upload',
    'zh-CN': '等待上传',
  },
  wfScanningLabel: {
    ru: 'Проверка файлов',
    en: 'Scanning files',
    'zh-CN': '正在扫描文件',
  },
  wfPendingLabel: {
    ru: 'В очереди',
    en: 'Queued',
    'zh-CN': '排队中',
  },
  wfPendingDesc: {
    ru: 'Файлы приняты, скоро начнём разбор каталога.',
    en: 'Files received, starting catalog parsing shortly.',
    'zh-CN': '文件已接收，即将开始解析目录。',
  },
  wfProcessingLabel: {
    ru: 'Идёт обработка',
    en: 'Processing',
    'zh-CN': '处理中',
  },
  wfProcessingDesc: {
    ru: 'Извлекаем товары, фотографии и характеристики из каталога.',
    en: 'Extracting products, images, and specs from your catalog.',
    'zh-CN': '正在从目录中提取商品、图片和规格参数。',
  },
  wfWaitingUserLabel: {
    ru: 'Нужно ваше уточнение',
    en: 'Needs your input',
    'zh-CN': '需要您确认',
  },
  wfWaitingUserDesc: {
    ru: 'По некоторым товарам есть вопросы — проверьте карточки ниже.',
    en: 'Some products need clarification — please check the cards below.',
    'zh-CN': '部分商品需要您确认，请查看下方商品卡。',
  },
  wfCompletedLabel: {
    ru: 'Готово к проверке',
    en: 'Ready for review',
    'zh-CN': '可开始核对',
  },
  wfCompletedDesc: {
    ru: 'Обработка завершена — можно проверить и одобрить карточки.',
    en: 'Processing finished — you can review and approve cards now.',
    'zh-CN': '处理完成 — 现在可以核对并批准商品卡。',
  },
  wfPartialLabel: {
    ru: 'Готово с замечаниями',
    en: 'Completed with notes',
    'zh-CN': '部分完成',
  },
  wfPartialDesc: {
    ru: 'Часть данных не удалось распознать — проверьте карточки перед публикацией.',
    en: 'Some items could not be parsed — review cards before publishing.',
    'zh-CN': '部分内容未能识别 — 发布前请核对商品卡。',
  },
  wfApprovedLabel: {
    ru: 'Одобрено',
    en: 'Approved',
    'zh-CN': '已批准',
  },
  wfExportingLabel: {
    ru: 'Экспорт',
    en: 'Exporting',
    'zh-CN': '导出中',
  },
  wfDoneLabel: {
    ru: 'Завершено',
    en: 'Done',
    'zh-CN': '已完成',
  },
  wfFailedLabel: {
    ru: 'Не удалось обработать',
    en: 'Processing failed',
    'zh-CN': '处理失败',
  },
  wfFailedDesc: {
    ru: 'Попробуйте загрузить файл повторно или обратитесь к оператору.',
    en: 'Please try uploading the file again or contact support.',
    'zh-CN': '请重新上传文件或联系运营人员。',
  },
  wfCancelledLabel: {
    ru: 'Отменено',
    en: 'Cancelled',
    'zh-CN': '已取消',
  },
  wfCancelledDesc: {
    ru: 'Обработка была остановлена.',
    en: 'Processing was stopped.',
    'zh-CN': '处理已停止。',
  },

  // Человеческие статусы карточки (approval_status)
  cardStatusPending: {
    ru: 'На проверке',
    en: 'In review',
    'zh-CN': '待核对',
  },
  cardStatusApproved: {
    ru: 'Одобрена',
    en: 'Approved',
    'zh-CN': '已批准',
  },
  cardStatusRejected: {
    ru: 'Отклонена',
    en: 'Rejected',
    'zh-CN': '已拒绝',
  },

  // Список карточек и детальный просмотр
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
    ru: 'Например: Электрика / Автоматы',
    en: 'e.g. Electrical / Circuit breakers',
    'zh-CN': '例如：电气 / 断路器',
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

  // Админ-панель (сохраняем совместимость)
  adminTokenLabel: {
    ru: 'Токен доступа',
    en: 'Access token',
    'zh-CN': '访问令牌',
  },
  adminTokenPlaceholder: {
    ru: 'Токен (в DEV можно оставить пустым)',
    en: 'Token (can be empty in DEV)',
    'zh-CN': '令牌（开发环境可留空）',
  },
  adminLoadJobs: {
    ru: 'Показать загрузки',
    en: 'Show uploads',
    'zh-CN': '显示上传',
  },
  adminJobsHeading: {
    ru: 'Загрузки',
    en: 'Uploads',
    'zh-CN': '上传列表',
  },
  adminJobsEmpty: {
    ru: 'Пока пусто — нажмите «Показать загрузки»',
    en: 'Nothing yet — click “Show uploads”',
    'zh-CN': '暂无数据 — 请点击“显示上传”',
  },
  adminOpenJob: {
    ru: 'Открыть',
    en: 'Open',
    'zh-CN': '打开',
  },
  adminCollapseJob: {
    ru: 'Свернуть',
    en: 'Collapse',
    'zh-CN': '收起',
  },
  adminJobDetailHeading: {
    ru: 'Детали загрузки',
    en: 'Upload details',
    'zh-CN': '上传详情',
  },
  adminRestartFailed: {
    ru: 'Повторить с ошибками',
    en: 'Retry failed steps',
    'zh-CN': '重试失败步骤',
  },
  adminStagesHeading: {
    ru: 'Шаги обработки',
    en: 'Processing steps',
    'zh-CN': '处理步骤',
  },
  adminIssuesHeading: {
    ru: 'Проблемы',
    en: 'Issues',
    'zh-CN': '问题',
  },
  adminIssuesEmpty: {
    ru: 'Проблем нет',
    en: 'No issues',
    'zh-CN': '暂无问题',
  },
  adminEvidenceHeading: {
    ru: 'Источники полей',
    en: 'Field sources',
    'zh-CN': '字段来源',
  },
  adminPricesHeading: {
    ru: 'Цены',
    en: 'Prices',
    'zh-CN': '价格',
  },
  adminPricesEmpty: {
    ru: 'Цен пока нет',
    en: 'No prices yet',
    'zh-CN': '暂无价格',
  },
  adminJobIdLabel: {
    ru: 'ID загрузки',
    en: 'Upload ID',
    'zh-CN': '上传 ID',
  },
  adminJobsLoaded: {
    ru: 'Найдено загрузок: {{count}}',
    en: 'Uploads found: {{count}}',
    'zh-CN': '找到上传：{{count}}',
  },
  adminRestarted: {
    ru: 'Повторено шагов: {{count}}',
    en: 'Retried steps: {{count}}',
    'zh-CN': '已重试步骤：{{count}}',
  },
  adminLoadFailed: {
    ru: 'Не удалось загрузить данные панели',
    en: 'Could not load admin data',
    'zh-CN': '管理面板加载失败',
  },
  adminStagesEmpty: {
    ru: 'Шагов пока нет',
    en: 'No steps yet',
    'zh-CN': '暂无处理步骤',
  },
  adminEvidenceEmpty: {
    ru: 'Источников пока нет',
    en: 'No field sources yet',
    'zh-CN': '暂无字段来源',
  },
  adminAttemptLabel: {
    ru: 'Попытка {{count}}',
    en: 'Attempt {{count}}',
    'zh-CN': '第 {{count}} 次',
  },
  adminAiCallsLabel: {
    ru: 'AI-вызовов: {{count}}',
    en: 'AI calls: {{count}}',
    'zh-CN': 'AI 调用：{{count}}',
  },
  adminScopeConfirmed: {
    ru: 'Подтверждена',
    en: 'Confirmed',
    'zh-CN': '已确认',
  },
  adminScopeUnconfirmed: {
    ru: 'Не подтверждена',
    en: 'Unconfirmed',
    'zh-CN': '未确认',
  },
} as const;

function pick(locale: 'ru' | 'en' | 'zh-CN') {
  return Object.fromEntries(
    Object.entries(sharedReviewKeys).map(([key, values]) => [key, values[locale]]),
  );
}

const resources = {
  ru: {
    translation: {
      appTitle: 'AutoListing',
      appSubtitle: 'Карточки для маркетплейсов',
      navMiniApp: 'Продавец',
      navAdmin: 'Оператор',
      miniAppHeading: 'Загрузите каталог или прайс-лист',
      miniAppDescription:
        'Обработаем файлы, сформируем и дополним карточки, а после вашей проверки — разместим на маркетплейсе.',
      adminHeading: 'Панель оператора',
      adminDescription: 'Статус обработок, проблемы и повтор шагов с ошибкой.',
      uploadFilesLabel: 'Каталог или прайс-лист',
      uploadFilesAddMore: 'Добавить ещё файлы',
      uploadFilesClear: 'Очистить список',
      uploadFileRemoveAria: 'Убрать файл {{name}}',
      taskInstructionsLabel: 'Пожелания к карточкам',
      taskInstructionsPlaceholder:
        'Например: выделить бренд, пропускать архивные модели, названия писать короче',
      uploadSubmit: 'Создать карточки',
      uploadSelectFiles: 'Добавьте хотя бы один файл каталога',
      uploadFailed: 'Не удалось загрузить файлы. Проверьте соединение и попробуйте снова.',
      localeLabel: 'Язык',
      ...pick('ru'),
    },
  },
  en: {
    translation: {
      appTitle: 'AutoListing',
      appSubtitle: 'Marketplace product cards',
      navMiniApp: 'Seller',
      navAdmin: 'Operator',
      miniAppHeading: 'Upload your catalog or price list',
      miniAppDescription:
        'We process your files, build and enrich product cards, and publish them after your review.',
      adminHeading: 'Operator panel',
      adminDescription: 'Processing status, issues, and retries for failed steps.',
      uploadFilesLabel: 'Catalog or price list',
      uploadFilesAddMore: 'Add more files',
      uploadFilesClear: 'Clear list',
      uploadFileRemoveAria: 'Remove file {{name}}',
      taskInstructionsLabel: 'Notes for cards',
      taskInstructionsPlaceholder:
        'e.g. highlight brand name, skip discontinued SKUs, keep titles concise',
      uploadSubmit: 'Create cards',
      uploadSelectFiles: 'Add at least one catalog file',
      uploadFailed: 'Could not upload files. Please check your connection and try again.',
      localeLabel: 'Language',
      ...pick('en'),
    },
  },
  'zh-CN': {
    translation: {
      appTitle: 'AutoListing',
      appSubtitle: '快速生成商品卡',
      navMiniApp: '卖家端',
      navAdmin: '运营端',
      miniAppHeading: '上传商品目录或价格表',
      miniAppDescription: '处理文件、生成并完善商品卡，经您确认后发布到平台。',
      adminHeading: '运营面板',
      adminDescription: '查看处理状态、问题，并重试失败步骤。',
      uploadFilesLabel: '商品目录或价格表',
      uploadFilesAddMore: '继续添加文件',
      uploadFilesClear: '清空列表',
      uploadFileRemoveAria: '移除文件 {{name}}',
      taskInstructionsLabel: '生成要求',
      taskInstructionsPlaceholder: '例如：突出品牌名、跳过停产款、标题简洁',
      uploadSubmit: '生成商品卡',
      uploadSelectFiles: '请至少添加一个目录文件',
      uploadFailed: '上传失败，请检查网络后重试。',
      localeLabel: '语言',
      ...pick('zh-CN'),
    },
  },
};

void i18n.use(initReactI18next).init({
  resources,
  lng: 'ru',
  fallbackLng: 'ru',
  interpolation: {
    escapeValue: false,
  },
});

export default i18n;
