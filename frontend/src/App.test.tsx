import './i18n';

import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { App } from './App';

describe('App shell', () => {
  it('отображает Mini App, переключает вкладку админ-панели и локаль интерфейса', () => {
    render(<App />);

    expect(screen.getByRole('heading', { name: 'MP AutoListing' })).toBeInTheDocument();
    expect(screen.getByText('Загрузка каталога')).toBeInTheDocument();

    fireEvent.click(screen.getByText('Админка'));
    expect(screen.getByText('Панель оператора')).toBeInTheDocument();

    fireEvent.click(screen.getByText('EN'));
    expect(screen.getByText('Operator panel')).toBeInTheDocument();

    fireEvent.click(screen.getByText('中文'));
    expect(screen.getByText('运营面板')).toBeInTheDocument();
  });
});
