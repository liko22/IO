import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { Navigate, useLocation } from 'react-router';

import { useHealth } from '../../lib/api/health';
import { useSession } from './session';

/** Placeholder until E3.6. Shows the app and engine versions, proving the API round trip. */
export function LoginPage() {
  const { t } = useTranslation('pages');
  const session = useSession((s) => s.session);
  const location = useLocation();
  const health = useHealth();
  const appInfo = useQuery({ queryKey: ['appInfo'], queryFn: () => window.rw.appInfo() });

  if (session) {
    const from = (location.state as { from?: unknown } | null)?.from;
    return <Navigate to={typeof from === 'string' ? from : '/'} replace />;
  }
  return (
    <>
      <h1>{t('login.title')}</h1>
      <p>{t('login.body')}</p>
      {appInfo.data && <p>{t('login.version', { version: appInfo.data.version })}</p>}
      {health.data && <p>{t('login.engineVersion', { version: health.data.version })}</p>}
    </>
  );
}
