import { useTranslation } from 'react-i18next';

/** Placeholder until the feature task builds this screen. */
export function AccountPage() {
  const { t } = useTranslation('pages');
  return (
    <>
      <h1>{t('account.title')}</h1>
      <p>{t('account.body')}</p>
    </>
  );
}
