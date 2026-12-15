"""One-time TOTP recovery codes (TODO.md E4.2). Pure.

12 Crockford base32 characters = 60 random bits, shown as ``XXXX-XXXX-XXXX``. Only a SHA-256 of
the normalized code is stored. With 60 random bits there is nothing for a slow hash (Argon2) to
protect against, and a fast hash keeps the login check (E4.3) to one indexed lookup.
"""

from __future__ import annotations

import hashlib
import secrets

ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # Crockford base32: no I, L, O, U
CODE_CHARS = 12
COUNT = 10
_LOOKALIKES = str.maketrans({"O": "0", "I": "1", "L": "1"})


def display(raw: str) -> str:
    return "-".join(raw[i : i + 4] for i in range(0, len(raw), 4))


def generate(count: int = COUNT) -> list[str]:
    """`count` distinct codes in display form, shown to the user exactly once."""
    codes: set[str] = set()
    while len(codes) < count:
        codes.add("".join(secrets.choice(ALPHABET) for _ in range(CODE_CHARS)))
    return [display(c) for c in codes]


def normalize(typed: str) -> str:
    """What the user typed → canonical form: case, dashes, spaces and O/I/L lookalikes forgiven."""
    return "".join(typed.split()).replace("-", "").upper().translate(_LOOKALIKES)


def hash_code(typed: str) -> str:
    return hashlib.sha256(normalize(typed).encode("utf-8")).hexdigest()
