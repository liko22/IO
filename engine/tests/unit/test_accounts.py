from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from rw_engine.auth.accounts import check_display_name, check_login, normalize_login
from rw_engine.errors import ErrorCode


def test_login_is_trimmed_and_lowercased() -> None:
    assert normalize_login("  Jan.Nowak ") == "jan.nowak"


@pytest.mark.parametrize(
    ("login", "ok"),
    [
        ("ab", False),
        ("abc", True),
        ("a" * 64, True),
        ("a" * 65, False),
        ("jan.nowak-2_b", True),
        ("łukasz", False),
        ("jan nowak", False),
        ("jan@redakcja", False),
        ("", False),
    ],
)
def test_login_rule(login: str, ok: bool) -> None:
    violations = check_login(login)
    assert (violations == []) is ok
    if not ok:
        assert [v.code for v in violations] == [ErrorCode.LOGIN_INVALID]
        assert violations[0].params == {"min_length": 3, "max_length": 64}


@pytest.mark.parametrize(
    ("name", "ok"), [("", False), ("   ", False), ("Zofia Żak", True), ("x" * 200, True), ("x" * 201, False)]
)
def test_display_name_rule(name: str, ok: bool) -> None:
    violations = check_display_name(name)
    assert (violations == []) is ok
    if not ok:
        assert violations[0].code is ErrorCode.DISPLAY_NAME_INVALID
        assert violations[0].params == {"max_length": 200}


@given(st.text(max_size=300))
def test_checks_never_raise(text: str) -> None:
    check_login(normalize_login(text))
    check_display_name(text)
