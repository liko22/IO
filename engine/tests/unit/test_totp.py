from __future__ import annotations

import base64
import secrets
from urllib.parse import parse_qs, unquote, urlsplit

import pyotp
import pytest
from hypothesis import given
from hypothesis import strategies as st

from rw_engine.auth import totp
from rw_engine.crypto.field import CryptoError, FieldCipher
from rw_engine.errors import ErrorCode

RFC_SECRET = base64.b32encode(b"12345678901234567890").decode()  # RFC 6238 App. B, SHA-1 seed


def code_at(secret: str, unix_s: int) -> str:
    return pyotp.TOTP(secret).at(unix_s)


@pytest.mark.parametrize(
    ("unix_s", "code"),
    [
        (59, "287082"),
        (1111111109, "081804"),
        (1111111111, "050471"),
        (1234567890, "005924"),
        (2000000000, "279037"),
        (20000000000, "353130"),
    ],
)
def test_rfc6238_sha1_vectors_truncated_to_6_digits(unix_s: int, code: str) -> None:
    assert RFC_SECRET == "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    assert totp.verify(RFC_SECRET, code, now_s=unix_s, last_step=None) == totp.step_at(unix_s)


def first(step: int) -> int:
    return step * totp.PERIOD_S


def last(step: int) -> int:
    return step * totp.PERIOD_S + totp.PERIOD_S - 1


def test_window_is_plus_minus_one_step() -> None:
    step = totp.step_at(1_765_800_000)
    code = code_at(RFC_SECRET, step * totp.PERIOD_S)
    for t in (first(step - 1), last(step - 1), first(step), last(step), first(step + 1), last(step + 1)):
        assert totp.verify(RFC_SECRET, code, now_s=t, last_step=None) == step, t
    for t in (last(step - 2), first(step + 2)):
        assert totp.verify(RFC_SECRET, code, now_s=t, last_step=None) is None, t


def test_replayed_code_is_rejected() -> None:
    now = 1_765_800_015
    step = totp.step_at(now)
    code = code_at(RFC_SECRET, now)
    used = totp.verify(RFC_SECRET, code, now_s=now, last_step=None)
    assert used == step
    assert totp.verify(RFC_SECRET, code, now_s=now, last_step=used) is None
    assert totp.verify(RFC_SECRET, code, now_s=now + 30, last_step=used) is None  # still in window


def test_older_code_is_rejected_after_a_newer_one_was_used() -> None:
    now = 1_765_800_015
    step = totp.step_at(now)
    older = code_at(RFC_SECRET, (step - 1) * totp.PERIOD_S)
    newer = code_at(RFC_SECRET, (step + 1) * totp.PERIOD_S)
    used = totp.verify(RFC_SECRET, newer, now_s=now, last_step=None)
    assert used == step + 1
    assert totp.verify(RFC_SECRET, older, now_s=now, last_step=used) is None
    following = code_at(RFC_SECRET, (step + 2) * totp.PERIOD_S)
    assert totp.verify(RFC_SECRET, following, now_s=now + 60, last_step=used) == step + 2


@pytest.mark.parametrize("code", ["", "12345", "1234567", "abcdef", "28708a", "２８７０８２", "287082\n0"])
def test_malformed_codes_are_rejected(code: str) -> None:
    assert totp.verify(RFC_SECRET, code, now_s=59, last_step=None) is None


def test_wrong_code_is_rejected_and_spaces_are_ignored() -> None:
    assert totp.verify(RFC_SECRET, "287083", now_s=59, last_step=None) is None
    assert totp.verify(RFC_SECRET, " 287 082 ", now_s=59, last_step=None) == 1


def test_generated_secrets_are_160_bit_base32_and_unique() -> None:
    generated = {totp.generate_secret() for _ in range(1000)}
    assert len(generated) == 1000
    for s in list(generated)[:20]:
        assert len(s) == 32 and s.isupper() and "=" not in s
        assert len(base64.b32decode(s)) == 20


def test_provisioning_uri_has_the_exact_format() -> None:
    secret = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"
    uri = totp.provisioning_uri(secret, "jan.nowak")
    assert uri == (
        "otpauth://totp/RW%20Anonimizator:jan.nowak"
        f"?secret={secret}&issuer=RW%20Anonimizator&digits=6&period=30"
    )
    parts = urlsplit(uri)
    assert (parts.scheme, parts.netloc, unquote(parts.path)) == (
        "otpauth",
        "totp",
        "/RW Anonimizator:jan.nowak",
    )
    query = parse_qs(parts.query)
    assert query == {"secret": [secret], "issuer": ["RW Anonimizator"], "digits": ["6"], "period": ["30"]}
    # An independent parser (pyotp) reads the same parameters back.
    parsed = pyotp.parse_uri(uri)
    assert isinstance(parsed, pyotp.TOTP)
    assert (parsed.secret, parsed.digits, parsed.interval, parsed.issuer) == (
        secret,
        6,
        30,
        "RW Anonimizator",
    )


def test_secret_is_sealed_per_user() -> None:
    cipher = FieldCipher.from_secret(secrets.token_bytes(32))
    secret = totp.generate_secret()
    blob = totp.seal_secret(cipher, 7, secret)
    assert secret.encode() not in blob
    assert totp.open_secret(cipher, 7, blob) == secret
    with pytest.raises(CryptoError) as err:
        totp.open_secret(cipher, 8, blob)  # copied onto another user's row
    assert err.value.code is ErrorCode.FIELD_DECRYPT_FAILED


@given(st.binary(min_size=20, max_size=20), st.integers(min_value=60, max_value=2**34))
def test_current_code_always_verifies(raw: bytes, now: int) -> None:
    secret = base64.b32encode(raw).decode()
    step = totp.verify(secret, code_at(secret, now), now_s=now, last_step=None)
    # Another step in the window can share the code (p ≈ 1e-6); then the newest match is burned.
    assert step is not None and abs(step - totp.step_at(now)) <= 1


@given(st.text(max_size=20), st.integers(min_value=0, max_value=2**34), st.none() | st.integers(0, 2**30))
def test_verify_never_raises(code: str, now: int, last_step: int | None) -> None:
    totp.verify(RFC_SECRET, code, now_s=now, last_step=last_step)
