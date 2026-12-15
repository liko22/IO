import { Link } from 'react-aria-components';
import { useTranslation } from 'react-i18next';

export function ForbiddenPage() {
  const { t } = useTranslation('pages');
  return (
    <>
      <h1>{t('forbidden.title')}</h1>
      <p>{t('forbidden.body')}</p>
    </>
  );
}

export function NotFoundPage() {
  const { t } = useTranslation('pages');
  return (
    <>
      <h1>{t('notFound.title')}</h1>
      <p>{t('notFound.body')}</p>
      <Link href="/">{t('notFound.home')}</Link>
    </>
  );
}
