import { useState, type SyntheticEvent } from 'react';
import { Button, Form } from 'react-aria-components';
import { useTranslation } from 'react-i18next';

import { FormField } from '../../components/FormField';
import { Notice } from '../../components/Notice';
import { describeError } from '../../lib/api/forms';
import { useChangePassword } from './api';
import { CancelLogin } from './CancelLogin';
import { NewPasswordFields } from './PasswordFields';
import { useSession } from './session';

/** Forced change of a temporary password at login (E3.5), before TOTP. */
export function ChangePasswordStep() {
  const { t } = useTranslation('auth');
  const change = useChangePassword();
  const setNext = useSession((s) => s.setNext);
  const promote = useSession((s) => s.promote);
  const [values, setValues] = useState({ current_password: '', new_password: '' });
  const [repeat, setRepeat] = useState('');
  const [mismatch, setMismatch] = useState(false);

  const errors = describeError(change.error);
  const submit = (event: SyntheticEvent): void => {
    event.preventDefault();
    const differ = values.new_password !== repeat;
    setMismatch(differ);
    if (differ) return;
    change.mutate(values, {
      onSuccess: ({ next }) => {
        if (next) setNext(next);
        else promote();
      },
    });
  };

  return (
    <>
      <h1>{t('changePassword.title')}</h1>
      <p>{t('changePassword.intro')}</p>
      {errors.form && <Notice tone="error">{errors.form}</Notice>}
      <Form onSubmit={submit}>
        <FormField
          label={t('fields.tempPassword')}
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
          label={t('fields.newPassword')}
          repeatLabel={t('fields.newPasswordRepeat')}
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
          {t('changePassword.submit')}
        </Button>
      </Form>
      <CancelLogin />
    </>
  );
}
