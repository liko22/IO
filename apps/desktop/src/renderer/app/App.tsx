import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import type { AppInfo } from '../../shared/ipc';
import { EngineGate, useEngine } from './EngineGate';

function Placeholder() {
  const { t } = useTranslation();
  const engine = useEngine();
  const [info, setInfo] = useState<AppInfo | null>(null);
  const [engineVersion, setEngineVersion] = useState<string | null>(null);

  useEffect(() => {
    void window.rw.appInfo().then(setInfo);
  }, []);

  useEffect(() => {
    // Temporary until the typed API client (E1.2): proves renderer → engine (CORS + token) works.
    void fetch(`${engine.baseUrl}/health`, { headers: { Authorization: `Bearer ${engine.token}` } })
      .then((res) => res.json() as Promise<{ version: string }>)
      .then((body) => {
        setEngineVersion(body.version);
      });
  }, [engine]);

  return (
    <main>
      <h1>{t('placeholder.heading')}</h1>
      <p>{t('placeholder.description')}</p>
      {info && <p>{t('placeholder.version', { version: info.version })}</p>}
      {engineVersion && <p>{t('placeholder.engineVersion', { version: engineVersion })}</p>}
    </main>
  );
}

export function App() {
  return (
    <EngineGate>
      <Placeholder />
    </EngineGate>
  );
}
