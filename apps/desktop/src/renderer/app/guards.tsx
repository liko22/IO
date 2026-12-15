import type { ReactNode } from 'react';
import { Navigate, Outlet, useLocation } from 'react-router';

import { useSession, type Role } from '../features/auth/session';
import { ForbiddenPage } from './StatusPages';

/**
 * Logged-out users go to the login screen. The UI only hides things; the engine enforces RBAC
 * on every endpoint (AGENTS.md §6.8).
 */
export function RequireAuth() {
  const session = useSession((s) => s.session);
  const location = useLocation();
  if (!session) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  return <Outlet />;
}

export function RequireRole({ roles, children }: { roles: readonly Role[]; children: ReactNode }) {
  const role = useSession((s) => s.session?.user.role);
  return role !== undefined && roles.includes(role) ? children : <ForbiddenPage />;
}
