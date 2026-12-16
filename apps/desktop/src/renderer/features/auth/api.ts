/** Engine calls for first run, login, password change and TOTP (E3.2–E4.3). */
import { useMutation, useQuery } from '@tanstack/react-query';
import { z } from 'zod';

import { useApi } from '../../lib/api/ApiProvider';
import { apiSchema, type ApiSchemas } from '../../lib/api/types';
import { useSession, type Session } from './session';

const RoleSchema = z.enum(['ADMIN', 'EDITOR', 'OPERATOR']);
const NextSchema = z.enum(['CHANGE_PASSWORD', 'TOTP_SETUP', 'TOTP_VERIFY']);

export const UserOutSchema = apiSchema<'UserOut'>()(
  z.object({ id: z.number().int(), login: z.string(), display_name: z.string(), role: RoleSchema }),
);
const SetupStatusSchema = apiSchema<'SetupStatus'>()(z.object({ needs_admin: z.boolean() }));
const LoginResponseSchema = apiSchema<'LoginResponse'>()(
  z.object({ token: z.string().min(32), next: NextSchema, user: UserOutSchema }),
);
const ChangePasswordResponseSchema = apiSchema<'ChangePasswordResponse'>()(
  z.object({ next: NextSchema.nullable() }),
);
const TotpSetupResponseSchema = apiSchema<'TotpSetupResponse'>()(
  z.object({
    qr_svg: z.string().startsWith('<'),
    manual_key: z.string().regex(/^[A-Z2-7]+$/),
    uri: z.string().startsWith('otpauth://totp/'),
  }),
);
const TotpConfirmResponseSchema = apiSchema<'TotpConfirmResponse'>()(
  z.object({ recovery_codes: z.array(z.string().min(1)).min(1) }),
);
const TotpVerifyResponseSchema = apiSchema<'TotpVerifyResponse'>()(
  z.object({ recovery_codes_left: z.number().int().nonnegative() }),
);
const NoContent = z.unknown();

export function useSetupStatus() {
  const api = useApi();
  return useQuery({
    queryKey: ['setupStatus'],
    queryFn: () => api.get('/setup/status', SetupStatusSchema),
  });
}

export function useCreateAdmin() {
  const api = useApi();
  return useMutation({
    mutationFn: (body: ApiSchemas['CreateAdminRequest']) =>
      api.post('/setup/admin', UserOutSchema, body),
  });
}

/** Password login. On success the session is stored at stage PASSWORD_OK with its next step. */
export function useLogin() {
  const api = useApi();
  const setSession = useSession((s) => s.setSession);
  return useMutation({
    mutationFn: (body: ApiSchemas['LoginRequest']) =>
      api.post('/auth/login', LoginResponseSchema, body),
    onSuccess: (data): void => {
      const session: Session = {
        token: data.token,
        user: {
          id: data.user.id,
          login: data.user.login,
          displayName: data.user.display_name,
          role: data.user.role,
        },
        stage: 'PASSWORD_OK',
        next: data.next,
      };
      setSession(session);
    },
  });
}

/** Ends the session in the engine (best effort) and always forgets it locally. */
export function useLogout() {
  const api = useApi();
  const clear = useSession((s) => s.clear);
  return async (): Promise<void> => {
    try {
      if (useSession.getState().session) await api.post('/auth/logout', NoContent);
    } catch {
      // Already expired or the engine is gone: the local session is dropped either way.
    } finally {
      clear();
    }
  };
}

export function useChangePassword() {
  const api = useApi();
  return useMutation({
    mutationFn: (body: ApiSchemas['ChangePasswordRequest']) =>
      api.post('/auth/password', ChangePasswordResponseSchema, body),
  });
}

/**
 * Starts TOTP enrollment. A query rather than a mutation so a double mount (StrictMode) shares
 * one request: every call rotates the pending secret, and a second call would make the first QR
 * useless. Never refetched; leaving the screen forgets it.
 */
export function useTotpSetup() {
  const api = useApi();
  return useQuery({
    queryKey: ['totpSetup'],
    queryFn: () => api.post('/auth/totp/setup', TotpSetupResponseSchema),
    staleTime: Infinity,
    gcTime: 0,
    retry: false,
  });
}

export function useTotpConfirm() {
  const api = useApi();
  return useMutation({
    mutationFn: (body: ApiSchemas['TotpConfirmRequest']) =>
      api.post('/auth/totp/confirm', TotpConfirmResponseSchema, body),
  });
}

export function useTotpVerify() {
  const api = useApi();
  return useMutation({
    mutationFn: (body: ApiSchemas['TotpVerifyRequest']) =>
      api.post('/auth/totp/verify', TotpVerifyResponseSchema, body),
  });
}
