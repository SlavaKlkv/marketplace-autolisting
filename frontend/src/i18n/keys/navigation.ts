/** Ключи навигации, темы, шагов мастера и загрузки файлов. */
import type { LocaleDictionary } from '../types';

export const navigationKeys = {
  close: { ru: 'Закрыть', en: 'Close', 'zh-CN': '关闭' },
  sizeUnitMiB: { ru: 'МБ', en: 'MiB', 'zh-CN': 'MiB' },
  sizeUnitGiB: { ru: 'ГБ', en: 'GiB', 'zh-CN': 'GiB' },
  apiRequestFailed: {
    ru: 'Не удалось выполнить действие. Повторите попытку.',
    en: 'Could not complete the action. Please try again.',
    'zh-CN': '无法完成操作，请重试。',
  },
  apiStatus_401: { ru: 'Нужна авторизация.', en: 'Please sign in again.', 'zh-CN': '请重新登录。' },
  apiStatus_403: { ru: 'Доступ запрещён.', en: 'Access denied.', 'zh-CN': '无权访问。' },
  apiStatus_404: {
    ru: 'Данные не найдены.',
    en: 'The requested item was not found.',
    'zh-CN': '未找到请求的内容。',
  },
  apiStatus_409: {
    ru: 'Данные изменились. Обновите страницу и повторите действие.',
    en: 'The data changed. Refresh the page and try again.',
    'zh-CN': '数据已更改，请刷新页面后重试。',
  },
  apiStatus_413: {
    ru: 'Файл слишком большой.',
    en: 'The file is too large.',
    'zh-CN': '文件过大。',
  },
  apiStatus_429: {
    ru: 'Слишком много запросов. Повторите позже.',
    en: 'Too many requests. Please try again later.',
    'zh-CN': '请求过于频繁，请稍后重试。',
  },
  apiStatus_500: {
    ru: 'Ошибка сервера. Повторите позже.',
    en: 'Server error. Please try again later.',
    'zh-CN': '服务器错误，请稍后重试。',
  },
  apiStatus_502: {
    ru: 'Сервис временно недоступен. Повторите позже.',
    en: 'The service is temporarily unavailable. Please try again later.',
    'zh-CN': '服务暂时不可用，请稍后重试。',
  },
  apiStatus_503: {
    ru: 'Сервис перегружен. Повторите позже.',
    en: 'The service is busy. Please try again later.',
    'zh-CN': '服务繁忙，请稍后重试。',
  },
  apiError_STALE_APPROVAL: {
    ru: 'Карточка изменилась. Проверьте её и одобрите новую версию.',
    en: 'The card changed. Review and approve the new version.',
    'zh-CN': '商品卡已更改，请检查并批准新版本。',
  },
  apiError_CLARIFICATION_STALE: {
    ru: 'Товары изменились. Обновите страницу и повторите действие.',
    en: 'The products changed. Refresh the page and try again.',
    'zh-CN': '商品已更改，请刷新页面后重试。',
  },
  apiError_CARD_NOT_FOUND: {
    ru: 'Карточка не найдена.',
    en: 'Card not found.',
    'zh-CN': '未找到商品卡。',
  },
  apiError_JOB_NOT_FOUND: {
    ru: 'Загрузка не найдена.',
    en: 'Upload not found.',
    'zh-CN': '未找到上传任务。',
  },
  apiError_FILE_TOO_LARGE: {
    ru: 'Файл превышает допустимый размер.',
    en: 'The file exceeds the size limit.',
    'zh-CN': '文件超过大小限制。',
  },
  apiError_TASK_SIZE_EXCEEDED: {
    ru: 'Общий размер файлов превышает лимит.',
    en: 'The total file size exceeds the limit.',
    'zh-CN': '文件总大小超过限制。',
  },
  apiError_TOO_MANY_FILES: {
    ru: 'Слишком много файлов.',
    en: 'Too many files were selected.',
    'zh-CN': '选择的文件过多。',
  },
  apiError_UNSUPPORTED_FORMAT: {
    ru: 'Формат файла не поддерживается.',
    en: 'This file format is not supported.',
    'zh-CN': '不支持此文件格式。',
  },
  apiError_INVALID_FILE: {
    ru: 'Файл повреждён или имеет неверный формат.',
    en: 'The file is damaged or has an invalid format.',
    'zh-CN': '文件已损坏或格式无效。',
  },
  apiError_PDF_PAGE_LIMIT: {
    ru: 'В PDF слишком много страниц.',
    en: 'The PDF has too many pages.',
    'zh-CN': 'PDF 页数过多。',
  },
  apiError_PDF_ENCRYPTED: {
    ru: 'PDF защищён паролем.',
    en: 'The PDF is password protected.',
    'zh-CN': 'PDF 受密码保护。',
  },
  apiError_CONNECTION_REQUIRED: {
    ru: 'Подключите магазин перед публикацией.',
    en: 'Connect the store before publishing.',
    'zh-CN': '发布前请连接商店。',
  },
  apiError_READINESS_FAILED: {
    ru: 'Карточка пока не готова к публикации.',
    en: 'The card is not ready to publish yet.',
    'zh-CN': '商品卡尚未准备好发布。',
  },
  apiError_RATE_LIMITED: {
    ru: 'Слишком много запросов. Повторите позже.',
    en: 'Too many requests. Please try again later.',
    'zh-CN': '请求过于频繁，请稍后重试。',
  },
  apiError_SERVER_BUSY: {
    ru: 'Сервис перегружен. Повторите позже.',
    en: 'The service is busy. Please try again later.',
    'zh-CN': '服务繁忙，请稍后重试。',
  },
  apiError_CARD_NOT_APPROVED: {
    ru: 'Публикация доступна только для одобренных карточек.',
    en: 'Publishing is available only for approved cards.',
    'zh-CN': '仅已批准的商品卡可发布。',
  },
  apiError_CLARIFICATION_JOB_MISMATCH: {
    ru: 'Уточнение относится к другой задаче.',
    en: 'The clarification belongs to another job.',
    'zh-CN': '该澄清属于其他任务。',
  },
  apiError_EMPTY_EDIT: {
    ru: 'Пустая правка — пришлите текст.',
    en: 'Empty edit — please provide the text.',
    'zh-CN': '修改为空——请提供文本。',
  },
  apiError_EXPORT_ARTIFACT_NOT_FOUND: {
    ru: 'Артефакт экспорта не найден.',
    en: 'Export artifact not found.',
    'zh-CN': '未找到导出文件。',
  },
  apiError_EXPORT_NO_CARDS: {
    ru: 'В задаче нет карточек для экспорта.',
    en: 'The job has no cards to export.',
    'zh-CN': '该任务没有可导出的商品卡。',
  },
  apiError_EXPORT_STORAGE_NOT_CONFIGURED: {
    ru: 'Хранилище артефактов экспорта не настроено.',
    en: 'Export artifact storage is not configured.',
    'zh-CN': '未配置导出文件存储。',
  },
  apiError_FILE_RETRY_NOT_ACTIVE: {
    ru: 'Повторная обработка файлов сейчас не идёт.',
    en: 'File reprocessing is not currently running.',
    'zh-CN': '当前没有正在进行的文件重新处理。',
  },
  apiError_INVALID_INIT_DATA: {
    ru: 'Отсутствует hash в initData.',
    en: 'initData is missing the hash.',
    'zh-CN': 'initData 缺少 hash。',
  },
  apiError_INVALID_PRICE: {
    ru: 'Не понял цену. Пример: 200 USD',
    en: 'Could not parse the price. Example: 200 USD',
    'zh-CN': '无法解析价格。示例：200 USD',
  },
  apiError_JOB_NOT_CANCELLABLE: {
    ru: 'Обработка уже завершена.',
    en: 'Processing is already finished.',
    'zh-CN': '处理已完成。',
  },
  apiError_JOB_NOT_PAUSABLE: {
    ru: 'Задачу нельзя поставить на паузу в текущем статусе.',
    en: 'The job cannot be paused in its current status.',
    'zh-CN': '当前状态下的任务无法暂停。',
  },
  apiError_JOB_NOT_PAUSED: {
    ru: 'Задача не находится на паузе.',
    en: 'The job is not paused.',
    'zh-CN': '任务未暂停。',
  },
  apiError_JOB_NOT_STOPPABLE: {
    ru: 'Обработка уже завершена.',
    en: 'Processing is already finished.',
    'zh-CN': '处理已完成。',
  },
  apiError_MEDIA_NOT_FOUND: {
    ru: 'Фотография карточки не найдена.',
    en: 'Card photo not found.',
    'zh-CN': '未找到商品卡照片。',
  },
  apiError_SOURCE_EXPIRED: {
    ru: 'Исходный файл удалён по сроку хранения.',
    en: 'The source file was removed due to retention.',
    'zh-CN': '源文件已因保留期限被删除。',
  },
  apiError_NOTHING_TO_RESTART: {
    ru: 'В выбранной области нет неуспешных этапов для перезапуска.',
    en: 'There are no failed stages to restart in the selected scope.',
    'zh-CN': '所选范围内没有可重试的失败阶段。',
  },
  apiError_AI_BUDGET_EXCEEDED: {
    ru: 'Исчерпан бюджет AI для задачи.',
    en: 'The AI budget for the job is exhausted.',
    'zh-CN': '该任务的 AI 预算已用尽。',
  },
  apiError_AI_DECISION_NOT_PENDING: {
    ru: 'Решение по AI-моделям сейчас не требуется.',
    en: 'No AI model decision is currently required.',
    'zh-CN': '当前不需要 AI 模型决策。',
  },
  apiError_JOB_CANCELLED: {
    ru: 'Обработка отменена.',
    en: 'Processing was cancelled.',
    'zh-CN': '处理已取消。',
  },
  apiError_ADMIN_FORBIDDEN: {
    ru: 'Недостаточно прав для административной панели.',
    en: 'Insufficient rights for the admin panel.',
    'zh-CN': '没有管理员面板的权限。',
  },
  // Базовые заголовки приложения и формы загрузки
  appTitle: {
    ru: 'MP AutoListing',
    en: 'MP AutoListing',
    'zh-CN': 'MP AutoListing',
  },
  appSubtitle: {
    ru: 'Карточки для маркетплейсов',
    en: 'Marketplace product cards',
    'zh-CN': '快速生成商品卡',
  },
  navMiniApp: {
    ru: 'Мастер',
    en: 'Wizard',
    'zh-CN': '向导',
  },
  navAdmin: {
    ru: 'Дашборд',
    en: 'Dashboard',
    'zh-CN': '仪表盘',
  },
  miniAppHeading: {
    ru: 'Загрузите каталог или прайс-лист',
    en: 'Upload your catalog or price list',
    'zh-CN': '上传商品目录或价格表',
  },
  miniAppDescription: {
    ru: 'Обработаем файлы, сформируем и дополним карточки, а после вашей проверки — разместим на маркетплейсе.',
    en: 'We process your files, build and enrich product cards, and publish them after your review.',
    'zh-CN': '处理文件、生成并完善商品卡，经您确认后发布到平台。',
  },
  adminHeading: {
    ru: 'Мониторинг обработок',
    en: 'Processing monitor',
    'zh-CN': '处理监控',
  },
  adminDescription: {
    ru: 'Статусы загрузок, шаги пайплайна, использование ИИ, качество извлечения и перезапуск упавших этапов.',
    en: 'Upload statuses, pipeline steps, AI usage, extraction quality, and retries for failed stages.',
    'zh-CN': '上传状态、流水线步骤、AI 使用情况、提取质量以及失败阶段重试。',
  },
  uploadFilesLabel: {
    ru: 'Каталог или прайс-лист',
    en: 'Catalog or price list',
    'zh-CN': '商品目录或价格表',
  },
  uploadFilesAddMore: {
    ru: 'Добавить ещё файлы',
    en: 'Add more files',
    'zh-CN': '继续添加文件',
  },
  uploadFilesClear: {
    ru: 'Очистить список',
    en: 'Clear list',
    'zh-CN': '清空列表',
  },
  uploadFileRemoveAria: {
    ru: 'Убрать файл {{name}}',
    en: 'Remove file {{name}}',
    'zh-CN': '移除文件 {{name}}',
  },
  uploadUnsupportedTitle: {
    ru: 'Эти файлы не добавлены: формат не поддерживается',
    en: 'These files were not added: unsupported format',
    'zh-CN': '以下文件未添加：格式不受支持',
  },
  uploadUnsupportedHint: {
    ru: 'Остальные файлы можно загрузить.',
    en: 'You can upload the remaining files.',
    'zh-CN': '其余文件仍可上传。',
  },
  uploadDuplicateTitle: {
    ru: 'Эти файлы уже в списке — повторно не добавлены',
    en: 'These files are already in the list — not added again',
    'zh-CN': '以下文件已在列表中，未再次添加',
  },
  uploadTooLargeTitle: {
    ru: 'Эти файлы не добавлены: превышен лимит {{maxFileSize}} МБ на файл',
    en: 'These files were not added: exceeds the {{maxFileSize}} MiB per-file limit',
    'zh-CN': '以下文件未添加：超过单文件 {{maxFileSize}} MiB 的限制',
  },
  uploadTotalTooLargeTitle: {
    ru: 'Файлы не добавлены: превышен общий лимит загрузки {{maxTaskSize}}',
    en: 'Files were not added: exceeds the total upload limit of {{maxTaskSize}}',
    'zh-CN': '文件未添加：超过上传总大小限制 {{maxTaskSize}}',
  },
  uploadTooLargeTitleBot: {
    ru: 'Эти файлы не добавлены: бот не принимает файлы больше {{maxFileSize}} МБ',
    en: 'These files were not added: the bot does not accept files over {{maxFileSize}} MiB',
    'zh-CN': '以下文件未添加：机器人不接受大于 {{maxFileSize}} MiB 的文件',
  },
  uploadTotalTooLargeTitleBot: {
    ru: 'Файлы не добавлены: бот не принимает загрузку больше {{maxTaskSize}}',
    en: 'Files were not added: the bot does not accept uploads over {{maxTaskSize}}',
    'zh-CN': '文件未添加：机器人不接受超过 {{maxTaskSize}} 的上传',
  },
  uploadTotalTooLargeHint: {
    ru: 'Уберите лишние файлы из списка, чтобы уложиться в лимит.',
    en: 'Remove extra files from the list to stay within the limit.',
    'zh-CN': '请从列表中移除多余的文件以符合限制。',
  },
  uploadTooLargeHint: {
    ru: 'Уменьшите файл или разделите его на части в пределах лимита.',
    en: 'Reduce the file size or split it into parts within the limit.',
    'zh-CN': '请压缩文件或将其拆分为符合限制的多个部分。',
  },
  uploadTotalTooLargeHintBot: {
    ru: 'Откройте Mini App — там можно загрузить файлы до лимита. Или уберите лишние из списка.',
    en: 'Open the Mini App to upload files up to the limit. Or remove extra files from the list.',
    'zh-CN': '打开 Mini App 以上传限制内的文件，或从列表中移除多余文件。',
  },
  uploadTooLargeHintBot: {
    ru: 'Такой файл можно загрузить только через Mini App — он принимает файлы большего размера.',
    en: 'This file can only be uploaded via the Mini App — it accepts larger files.',
    'zh-CN': '此文件只能通过 Mini App 上传——它支持更大的文件。',
  },
  uploadFileDetailsAria: {
    ru: '{{name}}: нажмите, чтобы узнать подробнее',
    en: '{{name}}: press for details',
    'zh-CN': '{{name}}：点击查看详情',
  },
  uploadTooLargeFileNotice: {
    ru: 'Файл «{{name}}» ({{size}}) больше лимита {{maxFileSize}} МБ.',
    en: 'File "{{name}}" ({{size}}) exceeds the {{maxFileSize}} MiB limit.',
    'zh-CN': '文件“{{name}}”（{{size}}）超过 {{maxFileSize}} MiB 的限制。',
  },
  uploadTooLargeFileNoticeBot: {
    ru: 'Файл «{{name}}» ({{size}}) больше лимита бота {{maxFileSize}} МБ — в чате он не отправится. Загрузите его через Mini App.',
    en: 'File "{{name}}" ({{size}}) exceeds the bot limit of {{maxFileSize}} MiB — it will not be sent in the chat. Upload it via the Mini App.',
    'zh-CN':
      '文件“{{name}}”（{{size}}）超过机器人 {{maxFileSize}} MiB 的限制——无法在聊天中发送。请通过 Mini App 上传。',
  },
  uploadTooLargeTotalNotice: {
    ru: 'Общий размер файлов ({{total}}) больше лимита загрузки {{maxTaskSize}}.',
    en: 'Total size of files ({{total}}) exceeds the upload limit of {{maxTaskSize}}.',
    'zh-CN': '文件总大小（{{total}}）超过上传限制 {{maxTaskSize}}。',
  },
  uploadTooLargeTotalNoticeBot: {
    ru: 'Общий размер файлов ({{total}}) больше лимита бота {{maxTaskSize}} — в чате такая загрузка не отправится. Используйте Mini App.',
    en: 'Total size of files ({{total}}) exceeds the bot limit of {{maxTaskSize}} — such an upload will not be sent in the chat. Use the Mini App.',
    'zh-CN':
      '文件总大小（{{total}}）超过机器人 {{maxTaskSize}} 的限制——无法在聊天中上传。请使用 Mini App。',
  },

  taskInstructionsLabel: {
    ru: 'Пожелания к карточкам',
    en: 'Notes for cards',
    'zh-CN': '生成要求',
  },
  taskInstructionsPlaceholder: {
    ru: 'Например: короткие заголовки, деловой стиль, в буллитах — размеры и комплектация',
    en: 'e.g. concise titles, business tone, dimensions and contents in bullet points',
    'zh-CN': '例如：标题简洁、商务风格、要点中列出尺寸和配置',
  },
  uploadSubmit: {
    ru: 'Создать карточки',
    en: 'Create cards',
    'zh-CN': '生成商品卡',
  },
  uploadCancel: {
    ru: 'Отменить загрузку',
    en: 'Cancel upload',
    'zh-CN': '取消上传',
  },
  uploadCancelled: {
    ru: 'Загрузка отменена. Файлы остались в списке — можно изменить состав и загрузить снова.',
    en: 'Upload cancelled. Your files are still in the list — adjust them and upload again.',
    'zh-CN': '上传已取消。文件仍在列表中——可以调整后重新上传。',
  },
  uploadSelectFiles: {
    ru: 'Добавьте хотя бы один файл каталога',
    en: 'Add at least one catalog file',
    'zh-CN': '请至少添加一个目录文件',
  },
  uploadFailed: {
    ru: 'Не удалось загрузить файлы. Проверьте соединение и попробуйте снова.',
    en: 'Could not upload files. Please check your connection and try again.',
    'zh-CN': '上传失败，请检查网络后重试。',
  },
  localeLabel: {
    ru: 'Язык',
    en: 'Language',
    'zh-CN': '语言',
  },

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

  // Индикатор доступа к AI в шапке
  aiStatusLoading: {
    ru: '…',
    en: '…',
    'zh-CN': '…',
  },
  aiStatusOn: {
    ru: 'вкл',
    en: 'on',
    'zh-CN': '开启',
  },
  aiStatusOff: {
    ru: 'выкл',
    en: 'off',
    'zh-CN': '关闭',
  },
  aiStatusUnavailable: {
    ru: 'недоступен',
    en: 'unavailable',
    'zh-CN': '不可用',
  },
  aiTooltipLoading: {
    ru: 'Статус AI загружается…',
    en: 'Loading AI status…',
    'zh-CN': '正在加载 AI 状态…',
  },
  aiTooltipOn: {
    ru: 'Облачные AI-модели активны',
    en: 'Cloud AI models are active',
    'zh-CN': '云端 AI 模型已启用',
  },
  aiTooltipOff: {
    ru: 'Базовый режим без облачных AI-моделей',
    en: 'Basic mode without cloud AI models',
    'zh-CN': '基础模式（未启用云端 AI 模型）',
  },
  aiTooltipUnavailable: {
    ru: 'Не удалось получить статус AI с сервера',
    en: 'Failed to fetch AI status from server',
    'zh-CN': '无法从服务器获取 AI 状态',
  },
  aiTooltipClose: {
    ru: 'Закрыть подсказку',
    en: 'Close tooltip',
    'zh-CN': '关闭提示',
  },
  aiModalTitle: {
    ru: 'Доступ к AI-моделям',
    en: 'AI model access',
    'zh-CN': 'AI 模型访问权限',
  },
  aiModalDescLoading: {
    ru: 'Получаем статус AI с сервера… Токен можно сохранить уже сейчас.',
    en: 'Fetching AI status from server… You can save your token now.',
    'zh-CN': '正在从服务器获取 AI 状态… 您现在就可以保存令牌。',
  },
  aiModalDescUnavailable: {
    ru: 'Не удалось получить статус AI с сервера. Токен всё равно можно сохранить — он применится после восстановления связи.',
    en: 'Failed to fetch AI status from server. You can still save your token — it will apply once connection is restored.',
    'zh-CN': '无法从服务器获取 AI 状态。您仍可保存令牌，恢复连接后将自动生效。',
  },
  aiModalDescOff: {
    ru: 'Сейчас работает базовый режим (нативный парсер, OCR и детерминированная генерация без облачных AI). Введите токен доступа, чтобы включить AI-модели.',
    en: 'Basic mode is active (native parser, OCR, and deterministic generation without cloud AI). Enter an access token to enable AI models.',
    'zh-CN':
      '当前为基础模式（本地解析、OCR 与确定性生成，未启用云端 AI）。请输入访问令牌以启用 AI 模型。',
  },
  aiModalInvalidToken: {
    ru: 'Сохранённый токен не подошёл. Проверьте значение и сохраните снова.',
    en: 'The saved token is invalid. Please check the value and save again.',
    'zh-CN': '已保存的令牌无效，请检查后重新保存。',
  },
  aiModalTokenLabel: {
    ru: 'Токен доступа',
    en: 'Access token',
    'zh-CN': '访问令牌',
  },
  aiModalTokenPlaceholder: {
    ru: 'Введите AI_ACCESS_TOKEN',
    en: 'Enter AI_ACCESS_TOKEN',
    'zh-CN': '输入 AI_ACCESS_TOKEN',
  },
  aiModalReset: {
    ru: 'Сбросить',
    en: 'Reset',
    'zh-CN': '重置',
  },
  aiModalSave: {
    ru: 'Сохранить',
    en: 'Save',
    'zh-CN': '保存',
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
  dropzoneCompact: {
    ru: 'Добавить ещё файлы',
    en: 'Add more files',
    'zh-CN': '继续添加文件',
  },
  formatsLine: {
    ru: 'Форматы: {{formats}}',
    en: 'Formats: {{formats}}',
    'zh-CN': '支持格式：{{formats}}',
  },
  limitsLine: {
    ru: 'Лимиты: до {{maxFileSize}} МБ на файл · до {{maxPdfPages}} стр для PDF · до {{maxTaskSize}} и {{maxFiles}} файлов на загрузку',
    en: 'Limits: up to {{maxFileSize}} MiB per file · up to {{maxPdfPages}} pages for PDF · up to {{maxTaskSize}} and {{maxFiles}} files per upload',
    'zh-CN':
      '限制：单文件 ≤ {{maxFileSize}} MiB · PDF ≤ {{maxPdfPages}} 页 · 单次上传 ≤ {{maxTaskSize}} 且 ≤ {{maxFiles}} 个文件',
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
  recentFromChat: { ru: 'Из чата', en: 'From chat', 'zh-CN': '来自聊天' },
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
  backToUpload: {
    ru: 'Назад к загрузке',
    en: 'Back to upload',
    'zh-CN': '返回上传',
  },
  errorBoundaryEyebrow: {
    ru: 'Ошибка рендеринга',
    en: 'Render error',
    'zh-CN': '渲染错误',
  },
  errorBoundaryTitle: {
    ru: 'Произошла ошибка интерфейса',
    en: 'Something went wrong in the interface',
    'zh-CN': '界面发生错误',
  },
  errorBoundaryFallback: {
    ru: 'Неизвестная ошибка интерфейса',
    en: 'Unknown interface error',
    'zh-CN': '未知界面错误',
  },
  errorBoundaryReload: {
    ru: 'Перезагрузить',
    en: 'Reload',
    'zh-CN': '重新加载',
  },
  errorBoundaryContinue: {
    ru: 'Попробовать продолжить',
    en: 'Try to continue',
    'zh-CN': '尝试继续',
  },
} satisfies LocaleDictionary;
