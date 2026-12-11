import { describe, expect, it } from 'vitest';

import i18n from '../i18n';
import { getStatusColor, getWorkflowStatusMeta } from './statusLabels';

describe('statusLabels', () => {
  const t = i18n.getFixedT('ru');

  it('корректно маппит READY_FOR_REVIEW и остальные WorkflowStatus без падения в "Идёт обработка"', () => {
    expect(getWorkflowStatusMeta('READY_FOR_REVIEW', t)).toMatchObject({
      label: 'Готово к проверке',
      color: 'teal',
    });
    expect(getWorkflowStatusMeta('AWAITING_UPLOAD', t)).toMatchObject({
      label: 'Ожидает загрузки',
      color: 'gray',
    });
    expect(getWorkflowStatusMeta('SCANNING', t)).toMatchObject({
      label: 'Проверка файлов',
      color: 'gray',
    });
    expect(getWorkflowStatusMeta('AWAITING_CLARIFICATION', t)).toMatchObject({
      label: 'Нужно ваше уточнение',
      color: 'yellow',
    });
    expect(getWorkflowStatusMeta('PARTIALLY_APPROVED', t)).toMatchObject({
      label: 'Готово с замечаниями',
      color: 'yellow',
    });
    expect(getWorkflowStatusMeta('APPROVED', t)).toMatchObject({
      label: 'Одобрено',
      color: 'teal',
    });
    expect(getWorkflowStatusMeta('EXPORTING', t)).toMatchObject({
      label: 'Экспорт',
      color: 'gray',
    });
    expect(getWorkflowStatusMeta('DONE', t)).toMatchObject({
      label: 'Завершено',
      color: 'teal',
    });
  });

  it('возвращает корректные цвета для getStatusColor', () => {
    expect(getStatusColor('READY_FOR_REVIEW')).toBe('teal');
    expect(getStatusColor('COMPLETED')).toBe('teal');
    expect(getStatusColor('COMPLETED_WITH_ERRORS')).toBe('yellow');
    expect(getStatusColor('FAILED')).toBe('red');
    expect(getStatusColor('IN_PROGRESS')).toBe('gray');
  });
});
