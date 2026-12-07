import '../i18n';

import { MantineProvider } from '@mantine/core';
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { AdminPage } from './AdminPage';

describe('AdminPage', () => {
  it('рендерит диагностическую панель и поле токена', () => {
    render(
      <MantineProvider>
        <AdminPage />
      </MantineProvider>,
    );
    expect(screen.getByText('Внутренняя панель диагностики обработки')).toBeInTheDocument();
    expect(screen.getByLabelText('Admin token')).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Admin token'), { target: { value: 'secret' } });
    expect(screen.getByDisplayValue('secret')).toBeInTheDocument();
  });
});
