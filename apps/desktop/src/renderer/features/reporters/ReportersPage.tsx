import { useTranslation } from 'react-i18next';

/** Placeholder until the feature task builds this screen. */
export function ReportersPage() {
  const { t } = useTranslation('pages');
  return (
    <>
      <h1>{t('reporters.title')}</h1>
      <p>{t('reporters.body')}</p>
    </>
  );
}
