from __future__ import annotations

import re

import pytest

from rw_engine.auth.rbac import MATRIX, Permission, is_allowed
from rw_engine.config import REPO_ROOT
from rw_engine.enums import Role

ADM, EDI, OPR = Role.ADMIN, Role.EDITOR, Role.OPERATOR

# TODO.md E3.4, verbatim, plus `account.self` (agreed addition to D16: self-service routes).
EXPECTED = {
    "users.manage": {ADM},
    "reporters.manage": {ADM, EDI},
    "reporters.view": {ADM, EDI, OPR},
    "jobs.create": {ADM, EDI, OPR},
    "jobs.view_all": {ADM, EDI},
    "jobs.view_own": {ADM, EDI, OPR},
    "jobs.export": {ADM, EDI},
    "account.self": {ADM, EDI, OPR},
}


def test_matrix_is_exactly_the_agreed_table() -> None:
    assert {p.value: set(roles) for p, roles in MATRIX.items()} == EXPECTED
    assert set(MATRIX) == set(Permission)  # every permission has a row


def test_admin_can_do_everything_operator_cannot_manage_or_export() -> None:
    assert all(is_allowed(ADM, p) for p in Permission)
    denied = {p.value for p in Permission if not is_allowed(OPR, p)}
    assert denied == {"users.manage", "reporters.manage", "jobs.view_all", "jobs.export"}


def test_unknown_permission_is_denied() -> None:
    assert not is_allowed(ADM, "users.delete_everything")  # type: ignore[arg-type]


def _security_md_matrix() -> dict[str, set[Role]]:
    text = (REPO_ROOT / "docs" / "SECURITY.md").read_text(encoding="utf-8")
    section = text.split("<!-- rbac-matrix:start -->")[1].split("<!-- rbac-matrix:end -->")[0]
    rows = [line for line in section.splitlines() if line.startswith("| `")]
    parsed: dict[str, set[Role]] = {}
    for row in rows:
        cells = [c.strip() for c in row.strip("|").split("|")]
        permission = re.fullmatch(r"`([a-z_.]+)`", cells[0])
        assert permission, row
        parsed[permission.group(1)] = {
            role for role, cell in zip((ADM, EDI, OPR), cells[1:4], strict=True) if cell == "✓"
        }
    return parsed


def test_security_md_shows_the_same_matrix() -> None:
    assert _security_md_matrix() == {p.value: set(r) for p, r in MATRIX.items()}


@pytest.mark.parametrize("role", list(Role))
def test_every_role_has_account_self(role: Role) -> None:
    assert is_allowed(role, Permission.ACCOUNT_SELF)
