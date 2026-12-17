import { useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { Notice } from '../../components/Notice';
import { formatDateTime } from '../../i18n/format';
import { ApiError, errorMessage } from '../../lib/api/errors';
import { useSession } from '../auth/session';
import { active, useJobs, useJobAction, statsSchema, type Job } from './api';
import { ImportForm } from './ImportForm';

function JobRow({ job }: { job: Job }) {
  const { t } = useTranslation('pages');
  const role = useSession((s) => s.session?.user.role);
  const action = useJobAction(job);
  const stats = statsSchema.safeParse(job.stats).data;
  const progress = Math.round(job.progress * 100);
  return (
    <tr>
      <th scope="row" className="file-path">
        {job.source_name}
      </th>
      <td>
        {formatDateTime(new Date(job.created_at))}
        <br />
        {job.created_by.display_name}
      </td>
      <td>
        <div aria-live="polite">
          {t(`jobs.${job.status}`)}{' '}
          {job.status === 'RUNNING' && job.stage && t(`jobs.${job.stage}`)}
        </div>
        {active(job) && (
          <>
            <progress aria-label={t('jobs.progress')} max={100} value={progress} /> {progress}%
          </>
        )}
        {job.error_code && (
          <Notice tone="error">{errorMessage(new ApiError(422, job.error_code))}</Notice>
        )}
        {stats && (
          <>
            <div>{t('jobs.blurred', { count: stats.faces.masked_tracks })}</div>
            {!!stats.faces.reporter_tracks_unmasked && (
              <div>{t('jobs.unmasked', { value: stats.faces.reporter_tracks_unmasked })}</div>
            )}
            {stats.audio && <div>{t('jobs.beeps', { count: stats.audio.segments })}</div>}
            {stats.faces.fully_masked_frames > 0 && (
              <Notice tone="info">
                {t('jobs.fallbackVideo', { value: stats.faces.fully_masked_frames })}
              </Notice>
            )}
            {stats.audio?.fail_closed_audio ? (
              <Notice tone="info">{t('jobs.fallbackAudio')}</Notice>
            ) : (
              stats.fail_closed.audio_segments > 0 && (
                <Notice tone="info">
                  {t('jobs.unknown', { value: stats.fail_closed.audio_segments })}
                </Notice>
              )
            )}
          </>
        )}
        {job.exported_at && <p>{t('jobs.saved')}</p>}
        {action.error && <Notice tone="error">{errorMessage(action.error)}</Notice>}
      </td>
      <td>
        {active(job) && (
          <button
            disabled={action.isPending}
            onClick={() => {
              action.mutate({ cancel: true });
            }}
          >
            {t('jobs.cancel')}
          </button>
        )}
        {job.output_ready && (role === 'ADMIN' || role === 'EDITOR') && (
          <button
            disabled={action.isPending}
            onClick={() => {
              action.mutate({ title: t('jobs.save') });
            }}
          >
            {t('jobs.export')}
          </button>
        )}
      </td>
    </tr>
  );
}

export function JobsPage() {
  const { t } = useTranslation('pages');
  const jobs = useJobs();
  const heading = useRef<HTMLHeadingElement>(null);
  return (
    <>
      <h1>{t('jobs.title')}</h1>
      <ImportForm started={() => heading.current?.focus()} />
      <h2 tabIndex={-1} ref={heading}>
        {t('jobs.list')}
      </h2>
      {jobs.error && <Notice tone="error">{errorMessage(jobs.error)}</Notice>}
      {jobs.data?.length === 0 && <p>{t('jobs.empty')}</p>}
      {jobs.data && jobs.data.length > 0 && (
        <table className="data-table">
          <thead>
            <tr>
              <th>{t('jobs.file')}</th>
              <th>{t('jobs.created')}</th>
              <th>{t('jobs.state')}</th>
              <th>{t('jobs.actions')}</th>
            </tr>
          </thead>
          <tbody>
            {jobs.data.map((job) => (
              <JobRow key={job.id} job={job} />
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}
