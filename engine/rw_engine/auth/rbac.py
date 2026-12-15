"""Role-based access control: the single permission matrix (TODO.md E3.4, docs/SECURITY.md).

Pure. The engine enforces it on every route through `api.permissions.require`; the UI only hides
things (AGENTS.md §6.8). A test keeps this table and the one in docs/SECURITY.md identical.
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType

from rw_engine.enums import Role


class Permission(StrEnum):
    USERS_MANAGE = "users.manage"
    REPORTERS_MANAGE = "reporters.manage"
    REPORTERS_VIEW = "reporters.view"
    JOBS_CREATE = "jobs.create"
    JOBS_VIEW_ALL = "jobs.view_all"
    JOBS_VIEW_OWN = "jobs.view_own"
    JOBS_EXPORT = "jobs.export"
    #: Own account: /auth/me, logout, TOTP setup/verify, password change (agreed addition to D16).
    ACCOUNT_SELF = "account.self"


_ALL = frozenset(Role)
_ADMIN = frozenset({Role.ADMIN})
_ADMIN_EDITOR = frozenset({Role.ADMIN, Role.EDITOR})

MATRIX: Mapping[Permission, frozenset[Role]] = MappingProxyType(
    {
        Permission.USERS_MANAGE: _ADMIN,
        Permission.REPORTERS_MANAGE: _ADMIN_EDITOR,
        Permission.REPORTERS_VIEW: _ALL,
        Permission.JOBS_CREATE: _ALL,
        Permission.JOBS_VIEW_ALL: _ADMIN_EDITOR,
        Permission.JOBS_VIEW_OWN: _ALL,
        Permission.JOBS_EXPORT: _ADMIN_EDITOR,
        Permission.ACCOUNT_SELF: _ALL,
    }
)


def is_allowed(role: Role, permission: Permission) -> bool:
    """Fail closed: anything not in the matrix is denied."""
    return role in MATRIX.get(permission, frozenset())
