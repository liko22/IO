import { create } from 'zustand';

import type { ApiSchemas } from '../../lib/api/types';

/** Roles (TODO.md D8). */
export type Role = ApiSchemas['Role'];
/** What the user must do after a correct password before the session is FULL (E3.3). */
export type LoginNext = ApiSchemas['LoginNext'];

export interface SessionUser {
  id: number;
  login: string;
  displayName: string;
  role: Role;
}

export interface Session {
  /** Opaque session token from the engine (E3.3); sent as `X-RW-Session`. */
  token: string;
  user: SessionUser;
  /** `PASSWORD_OK` until the second factor (or first TOTP setup) is done; then `FULL`. */
  stage: 'PASSWORD_OK' | 'FULL';
  /** The pending login step while `stage` is `PASSWORD_OK`. */
  next: LoginNext | null;
}

interface SessionState {
  session: Session | null;
  setSession: (session: Session) => void;
  /** Moves a pending login to its next step (e.g. after the forced password change). */
  setNext: (next: LoginNext | null) => void;
  /** The engine upgraded the session to FULL (TOTP confirmed or verified). */
  promote: () => void;
  clear: () => void;
}

/**
 * The logged-in user. Memory only, deliberately not persisted: closing or reloading the window
 * logs the user out, and the token never lands in renderer storage.
 */
export const useSession = create<SessionState>()((set) => ({
  session: null,
  setSession: (session) => {
    set({ session });
  },
  setNext: (next) => {
    set(({ session }) => ({ session: session && { ...session, next } }));
  },
  promote: () => {
    set(({ session }) => ({ session: session && { ...session, stage: 'FULL', next: null } }));
  },
  clear: () => {
    set({ session: null });
  },
}));

/** Route of each pending login step. */
export const STEP_ROUTES: Readonly<Record<LoginNext, string>> = {
  CHANGE_PASSWORD: '/login/password',
  TOTP_SETUP: '/login/totp-setup',
  TOTP_VERIFY: '/login/totp-verify',
};
