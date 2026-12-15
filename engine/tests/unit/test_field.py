from __future__ import annotations

import secrets

import pytest
from hypothesis import given
from hypothesis import strategies as st

from rw_engine.crypto.field import NONCE_BYTES, VERSION, CryptoError, FieldCipher
from rw_engine.errors import ErrorCode

SECRET = bytes(range(32))
CIPHER = FieldCipher.from_secret(SECRET)
AAD = b"users.totp_secret:42"


def _fails(blob: bytes, aad: bytes = AAD, cipher: FieldCipher = CIPHER) -> None:
    with pytest.raises(CryptoError) as err:
        cipher.decrypt(blob, aad=aad)
    assert err.value.code is ErrorCode.FIELD_DECRYPT_FAILED


def test_round_trip_and_layout() -> None:
    blob = CIPHER.encrypt(b"JBSWY3DPEHPK3PXP", aad=AAD)
    assert blob[0] == VERSION
    assert len(blob) == 1 + NONCE_BYTES + len(b"JBSWY3DPEHPK3PXP") + 16
    assert b"JBSWY3DPEHPK3PXP" not in blob
    assert CIPHER.decrypt(blob, aad=AAD) == b"JBSWY3DPEHPK3PXP"


def test_fresh_nonce_every_time() -> None:
    assert CIPHER.encrypt(b"same", aad=AAD) != CIPHER.encrypt(b"same", aad=AAD)


def test_key_is_derived_not_the_raw_secret() -> None:
    blob = FieldCipher(SECRET).encrypt(b"x", aad=AAD)
    _fails(blob)  # a cipher keyed with the raw secret is a different key


def test_wrong_aad_wrong_key_truncation_and_version_fail() -> None:
    blob = CIPHER.encrypt(b"secret", aad=AAD)
    _fails(blob, aad=b"users.totp_secret:43")  # moved to another row
    _fails(blob, cipher=FieldCipher.from_secret(secrets.token_bytes(32)))
    _fails(blob[:-1])
    _fails(blob[: 1 + NONCE_BYTES + 15])
    _fails(b"")
    _fails(bytes([0x02]) + blob[1:])


@given(st.data())
def test_any_single_bit_flip_is_detected(data: st.DataObject) -> None:
    blob = CIPHER.encrypt(data.draw(st.binary(max_size=64)), aad=AAD)
    bit = data.draw(st.integers(0, len(blob) * 8 - 1))
    tampered = bytearray(blob)
    tampered[bit // 8] ^= 1 << (bit % 8)
    _fails(bytes(tampered))


@given(st.binary(max_size=512), st.binary(max_size=64))
def test_round_trip_any_payload(plaintext: bytes, aad: bytes) -> None:
    assert CIPHER.decrypt(CIPHER.encrypt(plaintext, aad=aad), aad=aad) == plaintext


def test_aes256_key_length_enforced() -> None:
    with pytest.raises(ValueError, match="32-byte"):
        FieldCipher(b"x" * 16)
