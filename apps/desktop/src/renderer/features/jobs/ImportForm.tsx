import { DropZone } from 'react-aria-components';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { FileField } from '../../components/FileField';
import { Notice } from '../../components/Notice';
import { formatDuration, formatNumber, formatBytes } from '../../i18n/format';
import { ApiError, errorMessage } from '../../lib/api/errors';
import type { ApiSchemas } from '../../lib/api/types';
import { useReporters } from '../reporters/api';
import { useProbe, useCreateJob } from './api';

export function ImportForm({ started }: { started: () => void }) {
  const { t } = useTranslation('pages');
  const probe = useProbe();
  const create = useCreateJob();
  const reporters = useReporters();
  const [faces, setFaces] = useState(true);
  const [speech, setSpeech] = useState(true);
  const [selected, setSelected] = useState<number[]>([]);
  const [language, setLanguage] = useState<ApiSchemas['Language']>('auto');
  const info = probe.data?.info;
  const video = info?.video;
  const audio = info?.audio;
  const maskVideo = !!video && faces;
  const maskAudio = !!audio && speech;
  const invalid = probe.data?.issues.some((issue) => issue.severity === 'error');
  const ready = reporters.data?.filter((person) => person.photo_count > 0) ?? [];
  const disabled = !info || invalid || (!maskVideo && !maskAudio) || create.isPending;
  function choose(path: string) {
    if (create.isPending) return;
    create.reset();
    setSelected([]);
    setFaces(true);
    setSpeech(true);
    probe.mutate(path);
  }
  function submit() {
    if (!probe.variables || disabled) return;
    create.mutate(
      {
        path: probe.variables,
        settings: {
          faces: maskVideo,
          audio_pii: maskAudio,
          language,
          reporter_ids: maskVideo
            ? ready.filter((p) => selected.includes(p.id)).map((p) => p.id)
            : [],
        },
      },
      {
        onSuccess: () => {
          probe.reset();
          started();
        },
      },
    );
  }
  return (
    <section aria-label={t('jobs.new')}>
      <h2>{t('jobs.new')}</h2>
      <fieldset className="field" disabled={create.isPending}>
        <DropZone
          aria-label={t('jobs.source')}
          isDisabled={create.isPending}
          onDrop={(event) => {
            const item = event.items[0];
            if (item?.kind === 'file') {
              void item.getFile().then((file) => {
                const path = window.rw.dialog.droppedFile(file);
                if (path) choose(path);
              });
            }
          }}
        >
          <FileField
            kind="media"
            label={t('jobs.source')}
            value={probe.variables ?? null}
            onChange={choose}
          />
        </DropZone>
        {probe.isPending && <p role="status">{t('jobs.checking')}</p>}
        {probe.error && <Notice tone="error">{errorMessage(probe.error)}</Notice>}
        {info && (
          <>
            <p>
              {[
                info.container.toUpperCase(),
                formatBytes(info.size_bytes),
                formatDuration(info.duration_ms / 1000),
                video?.codec.toUpperCase(),
                video && String(video.width) + ' × ' + String(video.height),
                video?.fps && t('jobs.fps', { value: formatNumber(video.fps) }),
                audio?.codec.toUpperCase(),
                audio &&
                  t('jobs.audio', {
                    rate: formatNumber(audio.sample_rate),
                    channels: audio.channels,
                  }),
              ]
                .filter(Boolean)
                .join(' · ')}
            </p>
            {probe.data?.issues.map((issue, index) => (
              <Notice key={index} tone={issue.severity === 'error' ? 'error' : 'info'}>
                {t(`jobs.${issue.severity}`)}{' '}
                {errorMessage(new ApiError(422, issue.code, issue.params))}
              </Notice>
            ))}
            {video && (
              <label>
                <input
                  type="checkbox"
                  checked={faces}
                  onChange={(e) => {
                    setFaces(e.target.checked);
                  }}
                />{' '}
                {t('jobs.faces')}
              </label>
            )}
            {maskVideo && reporters.error && (
              <Notice tone="error">{errorMessage(reporters.error)}</Notice>
            )}
            {maskVideo && ready.length > 0 && (
              <fieldset>
                <legend>{t('jobs.exclude')}</legend>
                {ready.map((person) => (
                  <label key={person.id}>
                    <input
                      type="checkbox"
                      checked={selected.includes(person.id)}
                      onChange={(e) => {
                        setSelected(
                          e.target.checked
                            ? [...selected, person.id]
                            : selected.filter((id) => id !== person.id),
                        );
                      }}
                    />{' '}
                    {person.display_name}{' '}
                  </label>
                ))}
              </fieldset>
            )}
            {audio && (
              <label>
                <input
                  type="checkbox"
                  checked={speech}
                  onChange={(e) => {
                    setSpeech(e.target.checked);
                  }}
                />{' '}
                {t('jobs.speech')}
              </label>
            )}
            {maskAudio && (
              <label>
                {t('jobs.language')}{' '}
                <select
                  value={language}
                  onChange={(e) => {
                    setLanguage(e.target.value as ApiSchemas['Language']);
                  }}
                >
                  {(['auto', 'pl', 'en'] as const).map((lang) => (
                    <option key={lang} value={lang}>
                      {t(`jobs.${lang}`)}
                    </option>
                  ))}
                </select>
              </label>
            )}
            {!invalid && !maskVideo && !maskAudio && (
              <Notice tone="error">{errorMessage(new ApiError(422, 'JOB_NOTHING_TO_DO'))}</Notice>
            )}
          </>
        )}
        {create.error && <Notice tone="error">{errorMessage(create.error)}</Notice>}
        <button type="button" disabled={disabled} onClick={submit}>
          {t('jobs.start')}
        </button>
      </fieldset>
    </section>
  );
}
