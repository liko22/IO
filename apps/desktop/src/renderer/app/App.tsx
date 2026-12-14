import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import type { AppInfo } from '../../shared/ipc';

export function App() {
  const { t } = useTranslation();
  const [info, setInfo] = useState<AppInfo | null>(null);

  useEffect(() => {
    void window.rw.appInfo().then(setInfo);
  }, []);

  return (
    <main>
      <h1>{t('placeholder.heading')}</h1>
      <p>{t('placeholder.description')}</p>
      {info && <p>{t('placeholder.version', { version: info.version })}</p>}
    </main>
  );
}
