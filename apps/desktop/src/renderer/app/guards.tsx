import type { ReactNode } from 'react';
import { Navigate, Outlet, useLocation } from 'react-router';

import { STEP_ROUTES, useSession, type LoginNext, type Role } from '../features/auth/session';
import { ForbiddenPage } from './StatusPages';

/**
 * App routes need a FULL session (password + second factor). A login still in progress goes to
 * its pending step; no session goes to the login screen. The UI only hides things; the engine
 * enforces RBAC and the session stage on every endpoint (AGENTS.md §6.8).
 */
export function RequireAuth() {
  const session = useSession((s) => s.session);
  const location = useLocation();
  if (!session) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  if (session.stage !== 'FULL') {
    return <Navigate to={session.next ? STEP_ROUTES[session.next] : '/login'} replace />;
  }
  return <Outlet />;
}

/** A login step screen: only for a PASSWORD_OK session whose pending step is `step`. */
export function RequireStep({ step, children }: { step: LoginNext; children: ReactNode }) {
  const session = useSession((s) => s.session);
  if (!session) return <Navigate to="/login" replace />;
  if (session.stage === 'FULL') return <Navigate to="/" replace />;
  if (session.next !== step) {
    return <Navigate to={session.next ? STEP_ROUTES[session.next] : '/login'} replace />;
  }
  return children;
}

export function RequireRole({ roles, children }: { roles: readonly Role[]; children: ReactNode }) {
  const role = useSession((s) => s.session?.user.role);
  return role !== undefined && roles.includes(role) ? children : <ForbiddenPage />;
}
