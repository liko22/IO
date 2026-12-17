import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { z } from 'zod';
import { useApi } from '../../lib/api/ApiProvider';
import { apiSchema, type ApiSchemas } from '../../lib/api/types';

const issue = apiSchema<'IssueOut'>()(
  z.object({
    code: z.string(),
    severity: z.enum(['error', 'warning']),
    params: z.record(z.string(), z.unknown()),
  }),
);
const probe = apiSchema<'ProbeResponse'>()(
  z.object({
    info: z.object({
      container: z.string(),
      duration_ms: z.number(),
      size_bytes: z.number(),
      video: z
        .object({
          codec: z.string(),
          width: z.number(),
          height: z.number(),
          rotation_deg: z.number(),
          fps: z.number().nullable(),
          is_vfr: z.boolean(),
        })
        .nullable(),
      audio: z
        .object({ codec: z.string(), sample_rate: z.number(), channels: z.number() })
        .nullable(),
    }),
    issues: z.array(issue),
  }),
);
const status = z.enum(['QUEUED', 'RUNNING', 'DONE', 'FAILED', 'CANCELLED']);
const created = apiSchema<'CreatedJobOut'>()(
  z.object({ id: z.number().int(), status, created_at: z.string(), warnings: z.array(issue) }),
);
const job = apiSchema<'JobOut'>()(
  z.object({
    id: z.number().int(),
    status,
    stage: z.enum(['PROBE', 'ANALYZE_VIDEO', 'ANALYZE_AUDIO', 'RENDER']).nullable(),
    progress: z.number(),
    eta_s: z.number().nullable(),
    created_at: z.string(),
    started_at: z.string().nullable(),
    finished_at: z.string().nullable(),
    created_by: z.object({ id: z.number().int(), display_name: z.string() }),
    source_name: z.string(),
    error_code: z.string().nullable(),
    warnings: z.array(z.string()),
    stats: z.record(z.string(), z.unknown()).nullable(),
    exported_at: z.string().nullable(),
    output_ready: z.boolean(),
  }),
);

export const statsSchema = z.object({
  faces: z.object({
    masked_tracks: z.number(),
    reporter_tracks_unmasked: z.number().optional(),
    fully_masked_frames: z.number(),
  }),
  audio: z.object({ segments: z.number(), fail_closed_audio: z.boolean() }).optional(),
  fail_closed: z.object({ audio_segments: z.number() }),
});

export type Job = ApiSchemas['JobOut'];
export const active = (item: Job) => item.status === 'RUNNING' || item.status === 'QUEUED';

export function useJobs() {
  const api = useApi();
  return useQuery({
    queryKey: ['jobs'],
    queryFn: () => api.get('/jobs', z.array(job)),
    refetchInterval: (query) => (query.state.data?.some(active) ? 1000 : false),
  });
}

export function useProbe() {
  const api = useApi();
  return useMutation({ mutationFn: (path: string) => api.post('/media/probe', probe, { path }) });
}

export function useCreateJob() {
  const api = useApi();
  const cache = useQueryClient();
  return useMutation({
    mutationFn: (body: ApiSchemas['CreateJobRequest']) => api.post('/jobs', created, body),
    onSuccess: () => cache.invalidateQueries({ queryKey: ['jobs'] }),
  });
}

export function useJobAction(item: Job) {
  const api = useApi();
  const cache = useQueryClient();
  return useMutation({
    mutationFn: async (action: { cancel: true } | { title: string }) => {
      const url = '/jobs/' + String(item.id);
      if ('cancel' in action) return api.post(url + '/cancel', job);
      const extension = z
        .enum(['mp4', 'mov', 'mp3'])
        .parse(item.source_name.split('.').pop()?.toLowerCase());
      const target = await window.rw.dialog.saveMedia({ title: action.title, extension });
      if (!target) return null;
      return api.post(url + '/export', job, {
        target_path: target.path,
      } satisfies ApiSchemas['ExportRequest']);
    },
    onSuccess: () => cache.invalidateQueries({ queryKey: ['jobs'] }),
  });
}
