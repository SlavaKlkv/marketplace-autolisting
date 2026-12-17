/** Ключи статусов обработки задачи, прогресса и одобрения карточек. */
import type { LocaleDictionary } from '../types';

export const statusKeys = {
  // Шаг 2 и 3: Статусы и прогресс
  reviewHeading: {
    ru: 'Проверка карточек',
    en: 'Review cards',
    'zh-CN': '核对商品卡',
  },
  cancelProcessing: {
    ru: 'Отменить обработку',
    en: 'Cancel processing',
    'zh-CN': '取消处理',
  },
  pauseProcessing: {
    ru: 'Пауза',
    en: 'Pause',
    'zh-CN': '暂停',
  },
  pauseProcessingHint: {
    ru: 'Временно приостановить обработку. Потом можно продолжить с того же места.',
    en: 'Temporarily pause processing. You can resume from the same place later.',
    'zh-CN': '暂时暂停处理。之后可从同一位置继续。',
  },
  resumeProcessing: {
    ru: 'Продолжить',
    en: 'Resume',
    'zh-CN': '继续',
  },
  stopProcessing: {
    ru: 'Остановить',
    en: 'Stop',
    'zh-CN': '停止',
  },
  stopProcessingHint: {
    ru: 'Прервать обработку и сохранить уже созданные карточки для проверки.',
    en: 'Stop processing and keep already created cards for review.',
    'zh-CN': '中断处理并保留已创建的商品卡以供核对。',
  },
  cancelProcessingHint: {
    ru: 'Полностью отменить задачу. Уже созданные карточки не перейдут к проверке.',
    en: 'Cancel the job entirely. Existing cards will not go to review.',
    'zh-CN': '彻底取消任务。已创建的商品卡不会进入核对。',
  },
  wfPausedLabel: {
    ru: 'На паузе',
    en: 'Paused',
    'zh-CN': '已暂停',
  },
  wfPausedDesc: {
    ru: 'Обработка поставлена на паузу. Можно продолжить или остановить с сохранением готовых карточек.',
    en: 'Processing is paused. You can resume or stop while keeping created cards.',
    'zh-CN': '处理已暂停。您可以继续处理，或停止并保留已生成的商品卡。',
  },
  aiDecisionTitle: {
    ru: 'AI временно недоступен',
    en: 'AI is temporarily unavailable',
    'zh-CN': 'AI 暂时不可用',
  },
  aiDecisionShort: {
    ru: 'AI-модели временно недоступны.',
    en: 'AI models are temporarily unavailable.',
    'zh-CN': 'AI 模型暂时不可用。',
  },
  aiDecisionDescription: {
    ru: 'Круг обращения к AI: {{rounds}}. Повтор запущен автоматически — можно не ждать и продолжить без AI.',
    en: 'AI round: {{rounds}}. Retry is running automatically — you can continue without AI instead.',
    'zh-CN': 'AI 请求轮次：{{rounds}}。正在自动重试，您也可以不使用 AI 继续生成商品卡。',
  },
  aiDecisionDeterministic: {
    ru: 'Продолжить без AI',
    en: 'Continue without AI',
    'zh-CN': '不使用 AI 继续',
  },
  processingHeading: {
    ru: 'Обработка файлов',
    en: 'Processing files',
    'zh-CN': '正在处理文件',
  },
  reviewEmpty: {
    ru: 'После загрузки каталога карточки товаров появятся здесь.',
    en: 'Once your catalog is uploaded, product cards will appear here.',
    'zh-CN': '上传目录后，商品卡将显示在这里。',
  },
  reviewNoCardsFound: {
    ru: 'Обработка завершена, но товары для создания карточек не найдены. Проверьте формат файла или загрузите другой каталог.',
    en: 'Processing finished, but no products were found to create cards. Check the file format or upload another catalog.',
    'zh-CN': '处理已完成，但未找到可用于创建商品卡的商品。请检查文件格式或上传其他目录。',
  },
  cardsLoadFailed: {
    ru: 'Не удалось загрузить список товаров. Попробуйте обновить — карточки уже созданы и должны появиться.',
    en: 'Could not load the product list. Try refreshing — the cards were created and should appear.',
    'zh-CN': '无法加载商品列表。请尝试刷新 — 商品卡已创建，应该会显示出来。',
  },
  cardsReload: {
    ru: 'Обновить список',
    en: 'Refresh list',
    'zh-CN': '刷新列表',
  },
  reviewWaitingCards: {
    ru: 'Разбираем страницы каталога и ищем товары — это займёт немного времени.',
    en: 'Reading catalog pages and extracting products — this may take a moment.',
    'zh-CN': '正在解析目录页面并识别商品 — 请稍候。',
  },
  processingStageHint: {
    ru: 'Обработано файлов: {{done}} из {{total}}',
    en: 'Files processed: {{done}} of {{total}}',
    'zh-CN': '已处理文件：{{done}} / {{total}}',
  },
  retryFilesHeading: {
    ru: 'Повтор оставшихся файлов',
    en: 'Retrying remaining files',
    'zh-CN': '重试剩余文件',
  },
  retryFilesProgress: {
    ru: 'Повтор',
    en: 'Retry',
    'zh-CN': '重试',
  },
  retryFilesHint: {
    ru: 'Круг {{round}} из {{max}} · Файлов: {{done}} из {{total}}',
    en: 'Round {{round}} of {{max}} · Files: {{done}} of {{total}}',
    'zh-CN': '第 {{round}} / {{max}} 轮 · 文件：{{done}} / {{total}}',
  },
  skipFileRetries: {
    ru: 'Пропустить повторы',
    en: 'Skip retries',
    'zh-CN': '跳过重试',
  },
  overallProgress: { ru: 'Общий прогресс', en: 'Overall progress', 'zh-CN': '总体进度' },
  fileProgress: { ru: 'Обработка файлов', en: 'File processing', 'zh-CN': '文件处理' },
  matchingProducts: { ru: 'Сопоставление товаров', en: 'Matching products', 'zh-CN': '商品匹配' },
  webEnrichment: { ru: 'Обогащение из сети', en: 'Web enrichment', 'zh-CN': '网络信息补充' },
  matchingInProgress: { ru: 'Выполняется…', en: 'In progress…', 'zh-CN': '进行中…' },
  matchingWaitingCards: {
    ru: 'Объединяем совпадения и готовим товары к созданию карточек…',
    en: 'Merging duplicate products and preparing cards…',
    'zh-CN': '正在合并重复商品并准备生成商品卡…',
  },
  incompleteSources: {
    ru: 'Часть файлов не удалось обработать. Карточки созданы по доступным данным; набор может быть неполным.',
    en: 'Some files could not be processed. Cards use available data and the set may be incomplete.',
    'zh-CN': '部分文件处理失败。商品卡基于现有数据，商品集可能不完整。',
  },
  cardProgress: { ru: 'Создание карточек', en: 'Card creation', 'zh-CN': '商品卡创建' },
  cardCreationProgress: {
    ru: 'Создано карточек: {{done}} из {{total}}',
    en: 'Cards created: {{done}} of {{total}}',
    'zh-CN': '已创建商品卡：{{done}} / {{total}}',
  },
  currentProcessingStage: {
    ru: 'Текущий этап: {{stage}}',
    en: 'Current stage: {{stage}}',
    'zh-CN': '当前阶段：{{stage}}',
  },
  stageSourceParse: { ru: 'Чтение файла', en: 'Reading file', 'zh-CN': '读取文件' },
  stageCatalogExtract: { ru: 'Поиск товаров', en: 'Finding products', 'zh-CN': '提取商品' },
  stageProductStructuring: {
    ru: 'Структурирование товаров',
    en: 'Structuring products',
    'zh-CN': '整理商品',
  },
  stageCardContent: { ru: 'Создание карточек', en: 'Creating cards', 'zh-CN': '创建商品卡' },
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
    ru: 'Открыть по id загрузки',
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
    ru: 'На проверке',
    en: 'Under review',
    'zh-CN': '审核中',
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
} satisfies LocaleDictionary;
