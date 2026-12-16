import { useState } from 'react';
import { Button } from 'react-aria-components';
import { useTranslation } from 'react-i18next';

import { Notice } from '../../components/Notice';
import { useSession } from './session';

/**
 * The 10 one-time recovery codes, shown once right after TOTP is confirmed. They live only in
 * this component's props (never in the store). The user must confirm they saved them before the
 * app opens; the engine session is already FULL at this point.
 */
export function RecoveryCodes({ codes, login }: { codes: readonly string[]; login: string }) {
  const { t } = useTranslation('auth');
  const promote = useSession((s) => s.promote);
  const [acknowledged, setAcknowledged] = useState(false);
  const [notice, setNotice] = useState<{ tone: 'info' | 'error'; text: string } | null>(null);

  const text = `${t('recovery.fileHeader', { login })}\n\n${codes.join('\n')}\n`;

  const save = async (): Promise<void> => {
    try {
      const saved = await window.rw.dialog.saveText({
        kind: 'recoveryCodes',
        title: t('recovery.saveTitle'),
        filterName: t('recovery.saveFilter'),
        defaultName: t('recovery.fileName'),
        content: text,
      });
      if (saved) setNotice({ tone: 'info', text: t('recovery.saved', { path: saved.path }) });
    } catch {
      setNotice({ tone: 'error', text: t('recovery.saveFailed') });
    }
  };

  return (
    <>
      <h1>{t('recovery.title')}</h1>
      <p>{t('recovery.intro')}</p>
      <ul aria-label={t('recovery.listLabel')} className="recovery-codes">
        {codes.map((code) => (
          <li key={code}>
            <code>{code}</code>
          </li>
        ))}
      </ul>
      <p>
        <Button
          onPress={() => {
            void window.rw.clipboard.writeText({ text }).then(() => {
              setNotice({ tone: 'info', text: t('totp.copied') });
            });
          }}
        >
          {t('recovery.copy')}
        </Button>{' '}
        <Button onPress={() => void save()}>{t('recovery.save')}</Button>
      </p>
      {notice && <Notice tone={notice.tone}>{notice.text}</Notice>}
      <p>
        <label>
          <input
            type="checkbox"
            checked={acknowledged}
            onChange={(event) => {
              setAcknowledged(event.target.checked);
            }}
          />{' '}
          {t('recovery.acknowledge')}
        </label>
      </p>
      <Button isDisabled={!acknowledged} onPress={promote}>
        {t('recovery.continue')}
      </Button>
    </>
  );
}
