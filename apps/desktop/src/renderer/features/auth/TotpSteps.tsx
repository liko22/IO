import { useTranslation } from 'react-i18next';

import { CancelLogin } from './CancelLogin';

/** Placeholder until E4.4 adds TOTP enrollment. */
export function TotpSetupStep() {
  const { t } = useTranslation('auth');
  return (
    <>
      <h1>{t('step.totpSetupTitle')}</h1>
      <p>{t('step.pending')}</p>
      <CancelLogin />
    </>
  );
}

/** Placeholder until E4.4 adds TOTP verification. */
export function TotpVerifyStep() {
  const { t } = useTranslation('auth');
  return (
    <>
      <h1>{t('step.totpVerifyTitle')}</h1>
      <p>{t('step.pending')}</p>
      <CancelLogin />
    </>
  );
}
