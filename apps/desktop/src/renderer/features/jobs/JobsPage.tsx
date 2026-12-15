import { useTranslation } from 'react-i18next';

/** Placeholder until the feature task builds this screen. */
export function JobsPage() {
  const { t } = useTranslation('pages');
  return (
    <>
      <h1>{t('jobs.title')}</h1>
      <p>{t('jobs.body')}</p>
    </>
  );
}
