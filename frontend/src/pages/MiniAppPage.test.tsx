import '../i18n';

import { MantineProvider } from '@mantine/core';
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { MiniAppPage } from './MiniAppPage';

describe('MiniAppPage', () => {
  it('показывает загрузку и блок согласования карточек', () => {
    render(
      <MantineProvider>
        <MiniAppPage />
      </MantineProvider>,
    );
    expect(screen.getByText('Загрузка каталога')).toBeInTheDocument();
    expect(screen.getByText('Проверка карточек')).toBeInTheDocument();
    expect(
      screen.getByText('После отправки файлов статус и карточки появятся здесь автоматически.'),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByText('Открыть другую загрузку'));
    fireEvent.change(screen.getByLabelText('Код загрузки'), {
      target: { value: '00000000-0000-0000-0000-000000000001' },
    });
    expect(screen.getByDisplayValue('00000000-0000-0000-0000-000000000001')).toBeInTheDocument();
  });
});
