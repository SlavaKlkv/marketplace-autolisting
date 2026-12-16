/** Card i18n keys — instructions domain. */
import type { LocaleDictionary } from '../../types';

export const cardInstructionsKeys = {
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
} satisfies LocaleDictionary;
