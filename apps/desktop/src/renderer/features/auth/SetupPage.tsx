import { useQueryClient } from '@tanstack/react-query';
import { useState, type SyntheticEvent } from 'react';
import { Button, Form } from 'react-aria-components';
import { useTranslation } from 'react-i18next';
import { Navigate } from 'react-router';

import { FormField } from '../../components/FormField';
import { Notice } from '../../components/Notice';
import { ApiError } from '../../lib/api/errors';
import { describeError } from '../../lib/api/forms';
import { useCreateAdmin, useLogin, useSetupStatus } from './api';
import { NewPasswordFields } from './PasswordFields';
import { STEP_ROUTES, useSession } from './session';

/**
 * First run (E3.2): create the first ADMIN, then log in with the same credentials, which leads to
 * TOTP setup. Only reachable while the engine reports that no user exists.
 */
export function SetupPage() {
  const { t } = useTranslation('auth');
  const session = useSession((s) => s.session);
  const status = useSetupStatus();
  const createAdmin = useCreateAdmin();
  const login = useLogin();
  const queryClient = useQueryClient();
  const [values, setValues] = useState({ login: '', display_name: '', password: '' });
  const [repeat, setRepeat] = useState('');
  const [mismatch, setMismatch] = useState(false);

  if (session?.next) return <Navigate to={STEP_ROUTES[session.next]} replace />;
  if (session?.stage === 'FULL') return <Navigate to="/" replace />;
  if (status.data?.needs_admin === false && !createAdmin.isSuccess) {
    return <Navigate to="/login" replace />;
  }

  const errors = describeError(createAdmin.error ?? login.error);
  const submit = (event: SyntheticEvent): void => {
    event.preventDefault();
    const differ = values.password !== repeat;
    setMismatch(differ);
    if (differ) return;
    createAdmin.mutate(values, {
      onSuccess: () => {
        login.mutate({ login: values.login, password: values.password });
      },
      onError: (error) => {
        // Someone else finished the first run meanwhile: re-check, which leads to the login screen.
        if (error instanceof ApiError && error.code === 'SETUP_ALREADY_DONE') {
          void queryClient.invalidateQueries({ queryKey: ['setupStatus'] });
        }
      },
    });
  };

  return (
    <>
      <h1>{t('setup.title')}</h1>
      <p>{t('setup.intro')}</p>
      {errors.form && <Notice tone="error">{errors.form}</Notice>}
      <Form onSubmit={submit}>
        <FormField
          label={t('fields.login')}
          autoComplete="username"
          isRequired
          value={values.login}
          onChange={(login) => {
            setValues((v) => ({ ...v, login }));
          }}
          description={t('fields.loginHint')}
          error={errors.fields['login']}
        />
        <FormField
          label={t('fields.displayName')}
          autoComplete="name"
          isRequired
          value={values.display_name}
          onChange={(display_name) => {
            setValues((v) => ({ ...v, display_name }));
          }}
          error={errors.fields['display_name']}
        />
        <NewPasswordFields
          label={t('fields.password')}
          repeatLabel={t('fields.passwordRepeat')}
          value={values.password}
          repeat={repeat}
          onChange={(password) => {
            setValues((v) => ({ ...v, password }));
          }}
          onRepeatChange={setRepeat}
          error={errors.fields['password']}
          mismatch={mismatch}
        />
        <Button type="submit" isPending={createAdmin.isPending || login.isPending}>
          {t('setup.submit')}
        </Button>
      </Form>
    </>
  );
}
