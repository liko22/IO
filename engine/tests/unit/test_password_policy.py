from __future__ import annotations

import unicodedata

import pytest
from hypothesis import given
from hypothesis import strategies as st

from rw_engine.auth.password_policy import check, common_passwords, normalize
from rw_engine.config import Settings
from rw_engine.errors import ErrorCode

MIN, MAX = 12, 256


def codes(password: str, login: str = "jan.nowak") -> list[ErrorCode]:
    return [v.code for v in check(password, login=login, min_length=MIN, max_length=MAX)]


def test_defaults_come_from_settings() -> None:
    s = Settings()
    assert (s.password_min_length, s.password_max_length) == (12, 256)


def test_a_good_password_passes() -> None:
    assert codes("Rower-Na-Wiśle-2026") == []


@pytest.mark.parametrize(("length", "ok"), [(11, False), (12, True), (256, True), (257, False)])
def test_length_boundaries(length: int, ok: bool) -> None:
    password = ("Kw7$" * 100)[:length]
    result = check(password, login="jan.nowak", min_length=MIN, max_length=MAX)
    assert (result == []) is ok
    if length < MIN:
        assert result[0].code is ErrorCode.PASSWORD_TOO_SHORT
        assert result[0].params == {"min_length": 12}
    if length > MAX:
        assert result[0].code is ErrorCode.PASSWORD_TOO_LONG
        assert result[0].params == {"max_length": 256}


def test_length_counts_characters_after_nfkc() -> None:
    decomposed = unicodedata.normalize("NFD", "zażółćgęśla")  # 11 characters, 15 code points NFD
    assert len(decomposed) > 11
    assert codes(decomposed) == [ErrorCode.PASSWORD_TOO_SHORT]
    assert normalize(decomposed) == "zażółćgęśla"


@pytest.mark.parametrize("password", ["administrator1", "ADMINISTRATOR1", " Administrator1 "])
def test_password_equal_to_login_in_any_case(password: str) -> None:
    assert ErrorCode.PASSWORD_EQUALS_LOGIN in codes(password, login="administrator1")


@pytest.mark.parametrize("password", ["Qwertyuiop12", "POLSKA123456", "zaq1@WSXcde3", "1q2w3e4r5t6y7u"])
def test_common_passwords_are_rejected_in_any_case(password: str) -> None:
    assert codes(password) == [ErrorCode.PASSWORD_TOO_COMMON]


def test_all_violations_are_reported_together() -> None:
    assert codes("Polska", login="polska") == [
        ErrorCode.PASSWORD_TOO_SHORT,
        ErrorCode.PASSWORD_EQUALS_LOGIN,
        ErrorCode.PASSWORD_TOO_COMMON,
    ]


def test_bundled_list_is_loaded_and_clean() -> None:
    entries = common_passwords()
    assert len(entries) >= 1000
    assert all(e and e == e.strip().casefold() and not e.startswith("#") for e in entries)
    assert {"password", "123456", "qwerty", "haslo123", "zaq12wsx", "kochamcie"} <= entries


@given(st.text(max_size=400), st.text(max_size=80))
def test_check_never_raises(password: str, login: str) -> None:
    for violation in check(password, login=login, min_length=MIN, max_length=MAX):
        assert isinstance(violation.code, ErrorCode)


@given(st.text(alphabet=st.characters(codec="utf-8", categories=["L", "N"]), min_size=40, max_size=200))
def test_long_random_passwords_pass(password: str) -> None:
    assert codes(password) == []
