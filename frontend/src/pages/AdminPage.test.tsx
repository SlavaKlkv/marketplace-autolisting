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
    expect(screen.getByText('Панель оператора')).toBeInTheDocument();
    expect(screen.getByLabelText('Токен доступа')).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Токен доступа'), { target: { value: 'secret' } });
    expect(screen.getByDisplayValue('secret')).toBeInTheDocument();
  });
});
