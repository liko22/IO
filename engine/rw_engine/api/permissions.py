"""The single permission dependency (AGENTS.md §6.8, TODO.md E3.4).

Every route is either in PUBLIC_ROUTES or declares exactly one `require(Permission.X)`; a test walks
all routes and enforces this. Order of checks: launch token (middleware) → session (401) →
session stage (403 AUTH_SECOND_FACTOR_REQUIRED) → permission (403 AUTH_FORBIDDEN).
"""

from __future__ import annotations

from collections.abc import Callable
from functools import cache

from fastapi import Depends

from rw_engine.api.session_deps import any_session, full_session
from rw_engine.auth.rbac import Permission, is_allowed
from rw_engine.auth.sessions import AuthContext
from rw_engine.errors import ApiError, ErrorCode

#: Routes that need the launch token but no user session.
PUBLIC_ROUTES: frozenset[tuple[str, str]] = frozenset(
    {
        ("GET", "/health"),
        ("GET", "/setup/status"),
        ("POST", "/setup/admin"),
        ("POST", "/auth/login"),
    }
)

#: Routes that accept a session before TOTP (PASSWORD_OK). E4.2 (TOTP setup), E4.3 (TOTP verify) and
#: E3.5 (password change) add theirs with `require(..., allow_partial=True)`; a test checks the two
#: stay in sync. Logout is here so a user can cancel halfway.
PARTIAL_SESSION_ROUTES: frozenset[tuple[str, str]] = frozenset(
    {
        ("POST", "/auth/logout"),
        ("POST", "/auth/totp/setup"),
        ("POST", "/auth/totp/confirm"),
        ("POST", "/auth/totp/verify"),
        ("POST", "/auth/password"),
    }
)


@cache
def require(permission: Permission, *, allow_partial: bool = False) -> Callable[..., AuthContext]:
    """Dependency for a route that needs `permission`; use it as
    ``context: Annotated[AuthContext, Depends(require(Permission.X))]``."""
    session_dependency = any_session if allow_partial else full_session

    # A default value, not Annotated: with postponed annotations FastAPI would look the closure
    # variable up in module globals, fail, and silently treat `context` as a query parameter.
    def dependency(context: AuthContext = Depends(session_dependency)) -> AuthContext:
        if not is_allowed(context.role, permission):
            raise ApiError(403, ErrorCode.AUTH_FORBIDDEN, {"permission": permission.value})
        return context

    marked: Callable[..., AuthContext] = dependency
    marked.required_permission = permission  # type: ignore[attr-defined]  # read by the RBAC tests
    marked.allow_partial = allow_partial  # type: ignore[attr-defined]
    return marked
