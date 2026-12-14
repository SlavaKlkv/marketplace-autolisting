import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import '../i18n';
import { ErrorBoundary } from './ErrorBoundary';

function BrokenComponent({ shouldThrow }: { shouldThrow: boolean }) {
  if (shouldThrow) {
    throw new Error('Test render boom');
  }
  return <div>Healthy content</div>;
}

describe('ErrorBoundary', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('перехватывает ошибку рендера и позволяет продолжить работу после сброса', () => {
    const errorSpy = vi.spyOn(console, 'error').mockImplementation(() => {});
    let shouldThrow = true;

    const { rerender } = render(
      <ErrorBoundary>
        <BrokenComponent shouldThrow={shouldThrow} />
      </ErrorBoundary>,
    );

    expect(screen.getByRole('alert')).toBeInTheDocument();
    expect(screen.getByText('Test render boom')).toBeInTheDocument();

    shouldThrow = false;
    rerender(
      <ErrorBoundary>
        <BrokenComponent shouldThrow={shouldThrow} />
      </ErrorBoundary>,
    );

    fireEvent.click(
      screen.getByRole('button', { name: /попробовать продолжить|try to continue/i }),
    );
    expect(screen.getByText('Healthy content')).toBeInTheDocument();
    expect(errorSpy).toHaveBeenCalled();
  });
});
