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
    expect(screen.getByText('Рабочая область загрузки (Mini App)')).toBeInTheDocument();
    expect(screen.getByText('Согласование карточек')).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('ID задачи'), {
      target: { value: '00000000-0000-0000-0000-000000000001' },
    });
    expect(screen.getByDisplayValue('00000000-0000-0000-0000-000000000001')).toBeInTheDocument();
  });
});
