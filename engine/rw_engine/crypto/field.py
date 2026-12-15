"""Field-level AES-256-GCM encryption for secrets stored in the database (TOTP secrets, embeddings).

Blob layout: ``version (1 byte, 0x01) || nonce (12 bytes, random) || ciphertext || tag (16 bytes)``.
The associated data (AAD) binds a ciphertext to its place, e.g. ``b"users.totp_secret:42"``, so a
value copied into another row or column fails to decrypt.
"""

from __future__ import annotations

import secrets

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from rw_engine.errors import EngineError, ErrorCode

VERSION = 0x01
NONCE_BYTES = 12
TAG_BYTES = 16
_HKDF_SALT = b"RWAnonimizator"
_HKDF_INFO = b"rw-field-v1"


class CryptoError(EngineError):
    """Decryption failed: tampered data, wrong AAD, or wrong key (`FIELD_DECRYPT_FAILED`)."""


class FieldCipher:
    def __init__(self, key: bytes) -> None:
        if len(key) != 32:
            raise ValueError("AES-256 needs a 32-byte key")
        self._aead = AESGCM(key)

    @classmethod
    def from_secret(cls, secret: bytes) -> FieldCipher:
        """Derive the AES key from the keyring secret (HKDF-SHA256), never using it directly."""
        hkdf = HKDF(algorithm=hashes.SHA256(), length=32, salt=_HKDF_SALT, info=_HKDF_INFO)
        return cls(hkdf.derive(secret))

    def encrypt(self, plaintext: bytes, *, aad: bytes) -> bytes:
        nonce = secrets.token_bytes(NONCE_BYTES)
        return bytes([VERSION]) + nonce + self._aead.encrypt(nonce, plaintext, aad)

    def decrypt(self, blob: bytes, *, aad: bytes) -> bytes:
        if len(blob) < 1 + NONCE_BYTES + TAG_BYTES or blob[0] != VERSION:
            raise CryptoError(ErrorCode.FIELD_DECRYPT_FAILED)
        nonce, ciphertext = blob[1 : 1 + NONCE_BYTES], blob[1 + NONCE_BYTES :]
        try:
            return self._aead.decrypt(nonce, ciphertext, aad)
        except InvalidTag:
            raise CryptoError(ErrorCode.FIELD_DECRYPT_FAILED) from None
