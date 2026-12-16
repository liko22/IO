import { useState, type SyntheticEvent } from 'react';
import { Button, Form } from 'react-aria-components';
import { useTranslation } from 'react-i18next';
import { Navigate, useLocation } from 'react-router';

import { FormField } from '../../components/FormField';
import { Notice } from '../../components/Notice';
import { describeError } from '../../lib/api/forms';
import { useLogin, useSetupStatus } from './api';
import { STEP_ROUTES, useSession } from './session';

export function LoginPage() {
  const { t } = useTranslation('auth');
  const session = useSession((s) => s.session);
  const location = useLocation();
  const status = useSetupStatus();
  const login = useLogin();
  const [values, setValues] = useState({ login: '', password: '' });

  if (session?.stage === 'FULL') {
    const from = (location.state as { from?: unknown } | null)?.from;
    return <Navigate to={typeof from === 'string' ? from : '/'} replace />;
  }
  if (session?.next) return <Navigate to={STEP_ROUTES[session.next]} replace />;
  if (status.data?.needs_admin) return <Navigate to="/setup" replace />;

  const errors = describeError(login.error);
  const submit = (event: SyntheticEvent): void => {
    event.preventDefault();
    login.mutate(values, {
      onError: () => {
        setValues((v) => ({ ...v, password: '' }));
      },
    });
  };

  return (
    <>
      <h1>{t('login.title')}</h1>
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
        />
        <FormField
          label={t('fields.password')}
          type="password"
          autoComplete="current-password"
          isRequired
          value={values.password}
          onChange={(password) => {
            setValues((v) => ({ ...v, password }));
          }}
        />
        <Button type="submit" isPending={login.isPending}>
          {t('login.submit')}
        </Button>
      </Form>
    </>
  );
}
