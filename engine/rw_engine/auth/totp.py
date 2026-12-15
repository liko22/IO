"""TOTP second factor (TODO.md E4.1). Pure: the caller passes the current time in.

RFC 6238 with HMAC-SHA-1, 6 digits, 30 s steps; Google/Microsoft Authenticator defaults.
`verify` returns the matched time step; the caller stores it as `users.totp_last_step` in the same
transaction, which makes every code single-use (replay protection).
"""

from __future__ import annotations

import base64
import hmac
import re
import secrets
from urllib.parse import quote

import pyotp

from rw_engine.crypto.field import FieldCipher

DIGITS = 6  # RFC 6238 / TODO.md E4.1
PERIOD_S = 30  # RFC 6238 §4 default step; what authenticator apps assume
WINDOW_STEPS = 1  # ±1 step tolerates ~30 s clock drift between phone and PC (RFC 6238 §5.2)
SECRET_BYTES = 20  # 160 bits, RFC 4226 §4 recommended length for HMAC-SHA-1
ISSUER = "RW Anonimizator"

_CODE = re.compile(rf"[0-9]{{{DIGITS}}}")


def generate_secret() -> str:
    """A new random secret: 32 base32 characters, no padding."""
    return base64.b32encode(secrets.token_bytes(SECRET_BYTES)).decode("ascii")


def provisioning_uri(secret: str, login: str) -> str:
    """The `otpauth://` URI shown as a QR code. Label "RW Anonimizator:<login>" (E4.4)."""
    issuer = quote(ISSUER, safe="")
    label = f"{issuer}:{quote(login, safe='')}"
    return f"otpauth://totp/{label}?secret={secret}&issuer={issuer}&digits={DIGITS}&period={PERIOD_S}"


def step_at(unix_s: int) -> int:
    return unix_s // PERIOD_S


def verify(secret: str, code: str, *, now_s: int, last_step: int | None) -> int | None:
    """The time step `code` belongs to, or None if it's wrong, outside ±1 step, or already used.

    Only steps after `last_step` are considered. All candidate steps are compared in constant
    time, without an early exit; if several match (p ≈ 1e-6), the newest one is returned so that
    accepting it burns every older step.
    """
    candidate = "".join(code.split())
    if not _CODE.fullmatch(candidate):
        return None
    generator = pyotp.TOTP(secret, digits=DIGITS, interval=PERIOD_S)
    current = step_at(now_s)
    matched: int | None = None
    for step in range(current - WINDOW_STEPS, current + WINDOW_STEPS + 1):
        if step < 0 or (last_step is not None and step <= last_step):
            continue
        if hmac.compare_digest(generator.at(step * PERIOD_S), candidate):
            matched = step
    return matched


def _aad(user_id: int) -> bytes:
    return f"users.totp_secret:{user_id}".encode()


def seal_secret(cipher: FieldCipher, user_id: int, secret: str) -> bytes:
    """Encrypt for `users.totp_secret_enc`; the blob only opens for this user's row."""
    return cipher.encrypt(secret.encode("ascii"), aad=_aad(user_id))


def open_secret(cipher: FieldCipher, user_id: int, blob: bytes) -> str:
    return cipher.decrypt(blob, aad=_aad(user_id)).decode("ascii")
