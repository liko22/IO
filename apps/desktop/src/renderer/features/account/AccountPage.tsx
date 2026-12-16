import { useState, type SyntheticEvent } from 'react';
import { Button, Form } from 'react-aria-components';
import { useTranslation } from 'react-i18next';

import { FormField } from '../../components/FormField';
import { Notice } from '../../components/Notice';
import { describeError } from '../../lib/api/forms';
import { useChangePassword } from '../auth/api';
import { NewPasswordFields } from '../auth/PasswordFields';
import { useSession } from '../auth/session';

const EMPTY = { current_password: '', new_password: '' };

/** "Moje konto": who am I, and change my own password (E3.5 `POST /auth/password`). */
export function AccountPage() {
  const { t } = useTranslation(['account', 'auth', 'nav']);
  const user = useSession((s) => s.session?.user);
  const change = useChangePassword();
  const [values, setValues] = useState(EMPTY);
  const [repeat, setRepeat] = useState('');
  const [mismatch, setMismatch] = useState(false);

  const errors = describeError(change.error);
  const submit = (event: SyntheticEvent): void => {
    event.preventDefault();
    const differ = values.new_password !== repeat;
    setMismatch(differ);
    if (differ) return;
    change.mutate(values, {
      onSuccess: () => {
        setValues(EMPTY);
        setRepeat('');
      },
    });
  };

  return (
    <>
      <h1>{t('title')}</h1>
      {user && (
        <section aria-labelledby="account-details">
          <h2 id="account-details">{t('details')}</h2>
          <dl>
            <dt>{t('login')}</dt>
            <dd>{user.login}</dd>
            <dt>{t('displayName')}</dt>
            <dd>{user.displayName}</dd>
            <dt>{t('role')}</dt>
            <dd>{t(`nav:roles.${user.role}`)}</dd>
          </dl>
        </section>
      )}
      <section aria-labelledby="account-password">
        <h2 id="account-password">{t('changePassword')}</h2>
        {change.isSuccess && <Notice tone="info">{t('changed')}</Notice>}
        {errors.form && <Notice tone="error">{errors.form}</Notice>}
        <Form onSubmit={submit}>
          <FormField
            label={t('auth:fields.currentPassword')}
            type="password"
            autoComplete="current-password"
            isRequired
            value={values.current_password}
            onChange={(current_password) => {
              setValues((v) => ({ ...v, current_password }));
            }}
            error={errors.fields['current_password']}
          />
          <NewPasswordFields
            label={t('auth:fields.newPassword')}
            repeatLabel={t('auth:fields.newPasswordRepeat')}
            value={values.new_password}
            repeat={repeat}
            onChange={(new_password) => {
              setValues((v) => ({ ...v, new_password }));
            }}
            onRepeatChange={setRepeat}
            error={errors.fields['new_password']}
            mismatch={mismatch}
          />
          <Button type="submit" isPending={change.isPending}>
            {t('submit')}
          </Button>
        </Form>
      </section>
    </>
  );
}
