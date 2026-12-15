import './styles.css';

import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { I18nProvider } from 'react-aria-components';

import { App } from './app/App';
import { initI18n, LOCALE } from './i18n';

const container = document.getElementById('root');
if (!container) throw new Error('#root missing in index.html');

void initI18n().then(() => {
  createRoot(container).render(
    <StrictMode>
      <I18nProvider locale={LOCALE}>
        <App />
      </I18nProvider>
    </StrictMode>,
  );
});
