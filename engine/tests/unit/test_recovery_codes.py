from __future__ import annotations

import re

from hypothesis import given
from hypothesis import strategies as st

from rw_engine.auth import recovery_codes as rc

DISPLAY = re.compile(r"[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}")  # Crockford


def test_ten_unique_codes_in_display_format() -> None:
    codes = rc.generate()
    assert len(codes) == 10 == len(set(codes))
    assert all(DISPLAY.fullmatch(c) for c in codes), codes


def test_codes_carry_60_random_bits() -> None:
    assert rc.CODE_CHARS * 5 == 60
    assert len({rc.generate(1)[0] for _ in range(2000)}) == 2000


def test_normalize_forgives_case_dashes_spaces_and_lookalikes() -> None:
    assert rc.normalize(" abcd-efgh-jk0o ") == "ABCDEFGHJK00"
    assert rc.normalize("1iLl-0oOo-5555") == "111100005555"
    assert rc.normalize("ABCD EFGH JKMN") == "ABCDEFGHJKMN"


def test_hash_is_deterministic_and_matches_typed_variants() -> None:
    code = rc.generate(1)[0]
    assert rc.hash_code(code) == rc.hash_code(code.lower().replace("-", " "))
    assert len(rc.hash_code(code)) == 64
    assert rc.hash_code(code) != rc.hash_code(rc.generate(1)[0])
    assert code.replace("-", "") not in rc.hash_code(code)


@given(st.text(alphabet="0123456789ABCDEFGHJKMNPQRSTVWXYZ", min_size=12, max_size=12))
def test_display_and_normalize_round_trip(raw: str) -> None:
    assert rc.normalize(rc.display(raw)) == raw


@given(st.text(max_size=64))
def test_normalize_never_raises(text: str) -> None:
    rc.normalize(text)
