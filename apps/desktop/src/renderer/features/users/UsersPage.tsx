import { useTranslation } from 'react-i18next';

/** Placeholder until the feature task builds this screen. */
export function UsersPage() {
  const { t } = useTranslation('pages');
  return (
    <>
      <h1>{t('users.title')}</h1>
      <p>{t('users.body')}</p>
    </>
  );
}
