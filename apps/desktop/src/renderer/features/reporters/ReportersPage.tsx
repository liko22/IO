import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Notice } from '../../components/Notice';
import { errorMessage } from '../../lib/api/errors';
import { useSession } from '../auth/session';
import { useReporters, useReporterChange, type Reporter } from './api';

function ReporterForm({ reporter, close }: { reporter?: Reporter; close?: () => void }) {
  const { t } = useTranslation('pages');
  const [name, setName] = useState(reporter?.display_name ?? '');
  const change = useReporterChange();
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        const body = { display_name: name.trim() };
        if (!body.display_name || change.isPending) return;
        change.mutate(
          reporter ? { action: 'rename', id: reporter.id, body } : { action: 'create', body },
          {
            onSuccess: () => {
              setName('');
              close?.();
            },
          },
        );
      }}
    >
      <label className="field">
        {t('reporters.name')}
        <input
          required
          maxLength={200}
          value={name}
          onChange={(event) => {
            setName(event.target.value);
          }}
          disabled={change.isPending}
        />
      </label>
      <button disabled={!name.trim() || change.isPending}>
        {t(reporter ? 'reporters.save' : 'reporters.add')}
      </button>
      {close && (
        <button type="button" onClick={close}>
          {t('reporters.cancel')}
        </button>
      )}
      {change.error && <Notice tone="error">{errorMessage(change.error)}</Notice>}
    </form>
  );
}

function Actions({ reporter }: { reporter: Reporter }) {
  const { t } = useTranslation('pages');
  const [mode, setMode] = useState<'edit' | 'delete' | 'idle'>('idle');
  const change = useReporterChange();
  async function upload() {
    const selected = await window.rw.dialog.openFile({
      kind: 'image',
      title: t('reporters.choose'),
      filterName: t('reporters.filter'),
    });
    if (selected)
      change.mutate({ action: 'photo', id: reporter.id, body: { path: selected.path } });
  }
  if (mode === 'edit')
    return (
      <ReporterForm
        reporter={reporter}
        close={() => {
          setMode('idle');
        }}
      />
    );
  return (
    <fieldset className="field" disabled={change.isPending} aria-label={reporter.display_name}>
      {mode === 'delete' ? (
        <div>
          <button
            onClick={() => {
              change.mutate({ action: 'delete', id: reporter.id });
            }}
          >
            {t('reporters.confirm')}
          </button>{' '}
          <button
            onClick={() => {
              setMode('idle');
            }}
          >
            {t('reporters.cancel')}
          </button>
        </div>
      ) : (
        <div>
          <button onClick={() => void upload()}>{t('reporters.photo')}</button>{' '}
          <button
            onClick={() => {
              setMode('edit');
            }}
          >
            {t('reporters.rename')}
          </button>{' '}
          <button
            onClick={() => {
              setMode('delete');
            }}
          >
            {t('reporters.remove')}
          </button>
        </div>
      )}
      {change.error && <Notice tone="error">{errorMessage(change.error)}</Notice>}
    </fieldset>
  );
}

export function ReportersPage() {
  const { t } = useTranslation('pages');
  const list = useReporters();
  const role = useSession((s) => s.session?.user.role);
  const editable = role === 'ADMIN' || role === 'EDITOR';
  return (
    <>
      <h1>{t('reporters.title')}</h1>
      {editable && <ReporterForm />}
      {list.error && <Notice tone="error">{errorMessage(list.error)}</Notice>}
      {list.data?.length === 0 && <p>{t('reporters.empty')}</p>}
      {list.data && list.data.length > 0 && (
        <table className="data-table">
          <thead>
            <tr>
              <th>{t('reporters.name')}</th>
              <th>{t('reporters.photos')}</th>
              <th>{t('reporters.state')}</th>
              {editable && <th>{t('reporters.actions')}</th>}
            </tr>
          </thead>
          <tbody>
            {list.data.map((row) => (
              <tr key={row.id}>
                <th scope="row">{row.display_name}</th>
                <td>{row.photo_count}</td>
                <td>{t(row.photo_count ? 'reporters.ready' : 'reporters.missing')}</td>
                {editable && (
                  <td>
                    <Actions reporter={row} />
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}
