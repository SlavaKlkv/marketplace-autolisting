import './i18n';

import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';

import logoUrl from './assets/logo.png';
import { App } from './App';

const favicon = document.querySelector<HTMLLinkElement>('link[rel="icon"]');
if (favicon) {
  favicon.href = logoUrl;
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
