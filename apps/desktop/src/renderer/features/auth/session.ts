import { create } from 'zustand';

/** Roles (TODO.md D8). */
export type Role = 'ADMIN' | 'EDITOR' | 'OPERATOR';

export interface Session {
  /** Opaque session token from the engine (E3.3); sent as `X-RW-Session`. */
  token: string;
  user: { login: string; displayName: string; role: Role };
}

interface SessionState {
  session: Session | null;
  setSession: (session: Session) => void;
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
  clear: () => {
    set({ session: null });
  },
}));
