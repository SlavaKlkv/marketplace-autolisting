import { Component, type ErrorInfo, type ReactNode } from 'react';
import i18next from 'i18next';

interface ErrorBoundaryProps {
  children: ReactNode;
}

interface ErrorBoundaryState {
  hasError: boolean;
  errorMessage: string;
}

/** Глобальный перехватчик ошибок рендера React с возможностью перезагрузки или продолжения. */
export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  constructor(props: ErrorBoundaryProps) {
    super(props);
    this.state = { hasError: false, errorMessage: '' };
  }

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return {
      hasError: true,
      errorMessage: error.message || i18next.t('errorBoundaryFallback'),
    };
  }

  override componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error('ErrorBoundary caught an error:', error, info);
  }

  private handleReload = (): void => {
    window.location.reload();
  };

  private handleReset = (): void => {
    this.setState({ hasError: false, errorMessage: '' });
  };

  override render(): ReactNode {
    if (this.state.hasError) {
      return (
        <div
          style={{
            minHeight: '100vh',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            padding: '1.5rem',
            background: 'var(--bg)',
            color: 'var(--text)',
          }}
        >
          <section
            className="mp-surface"
            role="alert"
            style={{
              maxWidth: '32rem',
              width: '100%',
              padding: '1.5rem',
            }}
          >
            <p
              style={{
                margin: '0 0 0.25rem',
                fontSize: '0.75rem',
                fontWeight: 600,
                textTransform: 'uppercase',
                letterSpacing: '0.06em',
                color: 'var(--text-muted)',
              }}
            >
              {i18next.t('errorBoundaryEyebrow')}
            </p>
            <h2 style={{ margin: '0 0 0.75rem', fontSize: '1.25rem', lineHeight: 1.3 }}>
              {i18next.t('errorBoundaryTitle')}
            </h2>
            <p style={{ margin: '0 0 1.25rem', fontSize: '0.875rem', color: 'var(--text-muted)' }}>
              {this.state.errorMessage}
            </p>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem' }}>
              <button
                type="button"
                onClick={this.handleReload}
                style={{
                  padding: '0.5rem 0.9rem',
                  borderRadius: 'var(--radius-sm)',
                  border: '1px solid var(--accent)',
                  background: 'var(--accent)',
                  color: 'var(--bg)',
                  fontWeight: 600,
                  cursor: 'pointer',
                }}
              >
                {i18next.t('errorBoundaryReload')}
              </button>
              <button
                type="button"
                onClick={this.handleReset}
                style={{
                  padding: '0.5rem 0.9rem',
                  borderRadius: 'var(--radius-sm)',
                  border: '1px solid var(--line)',
                  background: 'transparent',
                  color: 'var(--text)',
                  fontWeight: 500,
                  cursor: 'pointer',
                }}
              >
                {i18next.t('errorBoundaryContinue')}
              </button>
            </div>
          </section>
        </div>
      );
    }

    return this.props.children;
  }
}
