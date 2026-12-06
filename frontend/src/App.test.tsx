import './i18n';

import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { App } from './App';

describe('App shell', () => {
  it('отображает Mini App, переключает вкладку админ-панели и локаль интерфейса', () => {
    render(<App />);

    expect(screen.getByRole('heading', { name: 'Marketplace AutoListing' })).toBeInTheDocument();
    expect(screen.getByText('Рабочая область загрузки (Mini App)')).toBeInTheDocument();

    fireEvent.click(screen.getByText('Админ-панель'));
    expect(screen.getByText('Внутренняя панель диагностики обработки')).toBeInTheDocument();

    fireEvent.click(screen.getByText('EN'));
    expect(screen.getByText('Internal Processing Diagnostics Panel')).toBeInTheDocument();

    fireEvent.click(screen.getByText('中文'));
    expect(screen.getByText('内部处理诊断面板')).toBeInTheDocument();
  });
});
