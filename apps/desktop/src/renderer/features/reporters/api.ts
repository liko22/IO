import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { z } from 'zod';
import { useApi } from '../../lib/api/ApiProvider';
import { apiSchema, type ApiSchemas } from '../../lib/api/types';

const reporter = apiSchema<'Summary'>()(
  z.object({ id: z.number().int(), display_name: z.string(), photo_count: z.number().int() }),
);
export type Reporter = ApiSchemas['Summary'];
export function useReporters() {
  const api = useApi();
  return useQuery({
    queryKey: ['reporters'],
    queryFn: () => api.get('/reporters', z.array(reporter)),
  });
}

type Change =
  | { action: 'create'; body: ApiSchemas['ReporterName'] }
  | { action: 'rename'; id: number; body: ApiSchemas['ReporterName'] }
  | { action: 'delete'; id: number }
  | { action: 'photo'; id: number; body: ApiSchemas['PhotoRequest'] };
export function useReporterChange() {
  const api = useApi();
  const cache = useQueryClient();
  return useMutation({
    mutationFn: async (change: Change) => {
      if (change.action === 'create') return api.post('/reporters', reporter, change.body);
      const path = '/reporters/' + String(change.id);
      if (change.action === 'rename') return api.patch(path, reporter, change.body);
      if (change.action === 'delete') return api.del(path, z.number().int());
      return api.post(path + '/photos', reporter, change.body);
    },
    onSuccess: () => cache.invalidateQueries({ queryKey: ['reporters'] }),
  });
}
