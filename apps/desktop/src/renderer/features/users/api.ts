/** Engine calls for user management (E3.5). ADMIN only; the engine enforces it. */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { z } from 'zod';

import { useApi } from '../../lib/api/ApiProvider';
import { apiSchema, type ApiSchemas } from '../../lib/api/types';

export const UserAdminSchema = apiSchema<'UserAdminOut'>()(
  z.object({
    id: z.number().int(),
    login: z.string(),
    display_name: z.string(),
    role: z.enum(['ADMIN', 'EDITOR', 'OPERATOR']),
    is_active: z.boolean(),
    totp_enabled: z.boolean(),
    must_change_password: z.boolean(),
    locked: z.boolean(),
    created_at: z.string(),
  }),
);
export type UserAdmin = z.infer<typeof UserAdminSchema>;

const USERS_KEY = ['users'] as const;

export function useUsers() {
  const api = useApi();
  return useQuery({
    queryKey: USERS_KEY,
    queryFn: () => api.get('/admin/users', z.array(UserAdminSchema)),
  });
}

/** Mutations refresh the list on success. */
function useUserMutation<V>(run: (variables: V) => Promise<UserAdmin>) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: run,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: USERS_KEY }),
  });
}

export function useCreateUser() {
  const api = useApi();
  return useUserMutation((body: ApiSchemas['CreateUserRequest']) =>
    api.post('/admin/users', UserAdminSchema, body),
  );
}

export function useUpdateUser() {
  const api = useApi();
  return useUserMutation(({ id, ...body }: { id: number } & ApiSchemas['UpdateUserRequest']) =>
    api.patch(`/admin/users/${String(id)}`, UserAdminSchema, body),
  );
}

export function useResetUser() {
  const api = useApi();
  return useUserMutation(({ id, ...body }: { id: number } & ApiSchemas['ResetUserRequest']) =>
    api.post(`/admin/users/${String(id)}/reset`, UserAdminSchema, body),
  );
}
