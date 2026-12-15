import { useQuery } from '@tanstack/react-query';
import { z } from 'zod';

import { useApi } from './ApiProvider';

export const HealthSchema = z.object({ status: z.literal('ok'), version: z.string().min(1) });

export function useHealth() {
  const api = useApi();
  return useQuery({ queryKey: ['health'], queryFn: () => api.get('/health', HealthSchema) });
}
