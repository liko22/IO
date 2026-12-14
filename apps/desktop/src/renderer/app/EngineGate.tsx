import { createContext, useContext, useEffect, useState, type ReactNode } from 'react';
import { Button } from 'react-aria-components';
import { useTranslation } from 'react-i18next';

import type { EngineStatus } from '../../shared/ipc';

export type ReadyEngine = Extract<EngineStatus, { state: 'ready' }>;

const EngineContext = createContext<ReadyEngine | null>(null);

/** The running engine's base URL and token. Only usable below <EngineGate>. */
export function useEngine(): ReadyEngine {
  const engine = useContext(EngineContext);
  if (!engine) throw new Error('useEngine() used outside <EngineGate>');
  return engine;
}

/** Renders children only while the engine is ready; otherwise a status or error screen. */
export function EngineGate({ children }: { children: ReactNode }) {
  const { t } = useTranslation();
  const [status, setStatus] = useState<EngineStatus>({ state: 'starting' });

  useEffect(() => {
    // A pushed event is always newer than the initial snapshot; never let the snapshot
    // overwrite it if the reply arrives late.
    let pushed = false;
    const unsubscribe = window.rw.engine.onStatus((next) => {
      pushed = true;
      setStatus(next);
    });
    void window.rw.engine.status().then((snapshot) => {
      if (!pushed) setStatus(snapshot);
    });
    return unsubscribe;
  }, []);

  if (status.state === 'ready') {
    return <EngineContext.Provider value={status}>{children}</EngineContext.Provider>;
  }

  return (
    <main className="engine-gate">
      <h1>{t('appName')}</h1>
      {status.state === 'failed' ? (
        <div role="alert">
          <p>{t(`engine.errors.${status.code}`)}</p>
          <Button onPress={() => void window.rw.engine.retry()}>{t('engine.retry')}</Button>
        </div>
      ) : (
        <p role="status">{t('engine.starting')}</p>
      )}
    </main>
  );
}
