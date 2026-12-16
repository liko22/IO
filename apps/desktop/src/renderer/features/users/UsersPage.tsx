import { useState, type SyntheticEvent, type ReactNode } from 'react';
import {
  Button,
  Cell,
  Column,
  Dialog,
  Form,
  Heading,
  Modal,
  Row,
  Table,
  TableBody,
  TableHeader,
} from 'react-aria-components';
import { useTranslation } from 'react-i18next';

import { FormField } from '../../components/FormField';
import { Notice } from '../../components/Notice';
import { formatDate } from '../../i18n/format';
import { describeError, type FormErrors } from '../../lib/api/forms';
import type { Role } from '../auth/session';
import { useCreateUser, useResetUser, useUpdateUser, useUsers, type UserAdmin } from './api';

const ROLES: readonly Role[] = ['ADMIN', 'EDITOR', 'OPERATOR'];

type Open = { kind: 'create' } | { kind: 'edit' | 'reset'; user: UserAdmin } | null;

/** User management (E3.5), ADMIN only: list, create, edit role/name/active, reset access. */
export function UsersPage() {
  const { t } = useTranslation(['users', 'nav']);
  const users = useUsers();
  const [open, setOpen] = useState<Open>(null);
  const [done, setDone] = useState<string | null>(null);

  const close = (message?: string): void => {
    setOpen(null);
    if (message) setDone(message);
  };

  return (
    <>
      <h1>{t('title')}</h1>
      {done && <Notice tone="info">{done}</Notice>}
      {users.error && <Notice tone="error">{describeError(users.error).form}</Notice>}
      <p>
        <Button
          onPress={() => {
            setDone(null);
            setOpen({ kind: 'create' });
          }}
        >
          {t('add')}
        </Button>
      </p>
      {users.isPending && <p role="status">{t('loading')}</p>}
      {users.data && (
        <Table aria-label={t('tableLabel')} className="data-table">
          <TableHeader>
            <Column isRowHeader>{t('columns.login')}</Column>
            <Column>{t('columns.displayName')}</Column>
            <Column>{t('columns.role')}</Column>
            <Column>{t('columns.status')}</Column>
            <Column>{t('columns.createdAt')}</Column>
            <Column>{t('columns.actions')}</Column>
          </TableHeader>
          <TableBody items={users.data}>
            {(user) => (
              <Row id={user.id}>
                <Cell>{user.login}</Cell>
                <Cell>{user.display_name}</Cell>
                <Cell>{t(`nav:roles.${user.role}`)}</Cell>
                <Cell>
                  {[
                    t(user.is_active ? 'status.active' : 'status.inactive'),
                    ...(user.locked ? [t('status.locked')] : []),
                    t(user.totp_enabled ? 'status.totpOn' : 'status.totpOff'),
                    ...(user.must_change_password ? [t('status.mustChangePassword')] : []),
                  ].join(', ')}
                </Cell>
                <Cell>{formatDate(new Date(user.created_at))}</Cell>
                <Cell>
                  <Button
                    aria-label={t('editLabel', { login: user.login })}
                    onPress={() => {
                      setDone(null);
                      setOpen({ kind: 'edit', user });
                    }}
                  >
                    {t('edit')}
                  </Button>{' '}
                  <Button
                    aria-label={t('resetLabel', { login: user.login })}
                    onPress={() => {
                      setDone(null);
                      setOpen({ kind: 'reset', user });
                    }}
                  >
                    {t('reset')}
                  </Button>
                </Cell>
              </Row>
            )}
          </TableBody>
        </Table>
      )}
      {open?.kind === 'create' && <CreateUserDialog onClose={close} />}
      {open?.kind === 'edit' && <EditUserDialog user={open.user} onClose={close} />}
      {open?.kind === 'reset' && <ResetUserDialog user={open.user} onClose={close} />}
    </>
  );
}

/** Modal dialog shell; Escape or "Anuluj" closes it without a message. */
function UserDialog({
  title,
  onClose,
  children,
}: {
  title: string;
  onClose: () => void;
  children: ReactNode;
}) {
  return (
    <Modal
      isOpen
      isDismissable
      onOpenChange={(isOpen) => {
        if (!isOpen) onClose();
      }}
      className="modal"
    >
      <Dialog>
        <Heading slot="title">{title}</Heading>
        {children}
      </Dialog>
    </Modal>
  );
}

function FormNotice({ errors }: { errors: FormErrors }) {
  return errors.form ? <Notice tone="error">{errors.form}</Notice> : null;
}

/** Native radios: visible and keyboard-operable with no styling (D17). */
function RolePicker({ value, onChange }: { value: Role; onChange: (role: Role) => void }) {
  const { t } = useTranslation(['users', 'nav']);
  return (
    <fieldset className="field">
      <legend>{t('role')}</legend>
      {ROLES.map((role) => (
        <label key={role}>
          <input
            type="radio"
            name="role"
            value={role}
            checked={value === role}
            onChange={() => {
              onChange(role);
            }}
          />{' '}
          {t(`nav:roles.${role}`)}
        </label>
      ))}
    </fieldset>
  );
}

function DialogButtons({
  submit,
  pending,
  onCancel,
}: {
  submit: string;
  pending: boolean;
  onCancel: () => void;
}) {
  const { t } = useTranslation('users');
  return (
    <p>
      <Button type="submit" isPending={pending}>
        {submit}
      </Button>{' '}
      <Button onPress={onCancel}>{t('cancel')}</Button>
    </p>
  );
}

function CreateUserDialog({ onClose }: { onClose: (message?: string) => void }) {
  const { t } = useTranslation(['users', 'auth']);
  const create = useCreateUser();
  const [values, setValues] = useState({
    login: '',
    display_name: '',
    role: 'OPERATOR' as Role,
    temp_password: '',
  });
  const errors = describeError(create.error);
  const submit = (event: SyntheticEvent): void => {
    event.preventDefault();
    create.mutate(values, {
      onSuccess: (user) => {
        onClose(t('created', { login: user.login }));
      },
    });
  };
  return (
    <UserDialog title={t('createTitle')} onClose={onClose}>
      <FormNotice errors={errors} />
      <Form onSubmit={submit}>
        <FormField
          label={t('auth:fields.login')}
          isRequired
          value={values.login}
          onChange={(login) => {
            setValues((v) => ({ ...v, login }));
          }}
          description={t('auth:fields.loginHint')}
          error={errors.fields['login']}
        />
        <FormField
          label={t('auth:fields.displayName')}
          isRequired
          value={values.display_name}
          onChange={(display_name) => {
            setValues((v) => ({ ...v, display_name }));
          }}
          error={errors.fields['display_name']}
        />
        <RolePicker
          value={values.role}
          onChange={(role) => {
            setValues((v) => ({ ...v, role }));
          }}
        />
        <FormField
          label={t('auth:fields.tempPassword')}
          type="password"
          autoComplete="new-password"
          isRequired
          value={values.temp_password}
          onChange={(temp_password) => {
            setValues((v) => ({ ...v, temp_password }));
          }}
          description={t('tempPasswordHint')}
          error={errors.fields['temp_password']}
        />
        <DialogButtons
          submit={t('create')}
          pending={create.isPending}
          onCancel={() => {
            onClose();
          }}
        />
      </Form>
    </UserDialog>
  );
}

function EditUserDialog({
  user,
  onClose,
}: {
  user: UserAdmin;
  onClose: (message?: string) => void;
}) {
  const { t } = useTranslation(['users', 'auth']);
  const update = useUpdateUser();
  const [values, setValues] = useState({
    display_name: user.display_name,
    role: user.role,
    is_active: user.is_active,
  });
  const errors = describeError(update.error);
  const submit = (event: SyntheticEvent): void => {
    event.preventDefault();
    update.mutate(
      { id: user.id, ...values },
      {
        onSuccess: (saved) => {
          onClose(t('updated', { login: saved.login }));
        },
      },
    );
  };
  return (
    <UserDialog title={t('editTitle', { login: user.login })} onClose={onClose}>
      <FormNotice errors={errors} />
      <Form onSubmit={submit}>
        <FormField
          label={t('auth:fields.displayName')}
          isRequired
          value={values.display_name}
          onChange={(display_name) => {
            setValues((v) => ({ ...v, display_name }));
          }}
          error={errors.fields['display_name']}
        />
        <RolePicker
          value={values.role}
          onChange={(role) => {
            setValues((v) => ({ ...v, role }));
          }}
        />
        <div className="field">
          <label>
            <input
              type="checkbox"
              checked={values.is_active}
              aria-describedby="active-hint"
              onChange={(event) => {
                const is_active = event.target.checked;
                setValues((v) => ({ ...v, is_active }));
              }}
            />{' '}
            {t('active')}
          </label>
          <span id="active-hint">{t('activeHint')}</span>
        </div>
        <DialogButtons
          submit={t('save')}
          pending={update.isPending}
          onCancel={() => {
            onClose();
          }}
        />
      </Form>
    </UserDialog>
  );
}

function ResetUserDialog({
  user,
  onClose,
}: {
  user: UserAdmin;
  onClose: (message?: string) => void;
}) {
  const { t } = useTranslation(['users', 'auth']);
  const reset = useResetUser();
  const [tempPassword, setTempPassword] = useState('');
  const errors = describeError(reset.error);
  const submit = (event: SyntheticEvent): void => {
    event.preventDefault();
    reset.mutate(
      { id: user.id, temp_password: tempPassword },
      {
        onSuccess: (saved) => {
          onClose(t('resetDone', { login: saved.login }));
        },
      },
    );
  };
  return (
    <UserDialog title={t('resetTitle', { login: user.login })} onClose={onClose}>
      <p>{t('resetIntro')}</p>
      <FormNotice errors={errors} />
      <Form onSubmit={submit}>
        <FormField
          label={t('auth:fields.tempPassword')}
          type="password"
          autoComplete="new-password"
          isRequired
          value={tempPassword}
          onChange={setTempPassword}
          description={t('tempPasswordHint')}
          error={errors.fields['temp_password']}
        />
        <DialogButtons
          submit={t('resetSubmit')}
          pending={reset.isPending}
          onCancel={() => {
            onClose();
          }}
        />
      </Form>
    </UserDialog>
  );
}
