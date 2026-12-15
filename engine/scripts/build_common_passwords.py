"""Rebuild rw_engine/auth/data/common_passwords.txt (TODO.md E3.1). Never downloads anything.

Usage (run from engine/; the input is a SecLists file you downloaded yourself):
    uv run python scripts/build_common_passwords.py <path to 10k-most-common.txt>

Takes the first 1000 entries of SecLists' Common-Credentials/10k-most-common.txt (MIT) and
appends scripts/pl_common_passwords.txt (own material). Entries are stripped, lowercased,
printable ASCII only (the Polish list is ASCII on purpose), deduplicated, in first-seen order.
"""

from __future__ import annotations

import hashlib
import sys
from datetime import date
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
OUT = ENGINE / "rw_engine" / "auth" / "data" / "common_passwords.txt"
PL = ENGINE / "scripts" / "pl_common_passwords.txt"
SECLISTS_URL = (
    "https://raw.githubusercontent.com/danielmiessler/SecLists/master/"
    "Passwords/Common-Credentials/10k-most-common.txt"
)
TOP_N = 1000


def _entries(lines: list[str]) -> list[str]:
    out = []
    for line in lines:
        entry = line.strip().lower()
        if entry and not entry.startswith("#") and entry.isascii() and entry.isprintable():
            out.append(entry)
    return out


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        sys.stderr.write(__doc__ or "")
        return 2
    raw = Path(argv[0]).read_bytes()
    seclists = _entries(raw.decode("ascii").splitlines())[:TOP_N]
    polish = _entries(PL.read_text(encoding="utf-8").splitlines())
    merged = list(dict.fromkeys(seclists + polish))
    header = [
        "# Common passwords rejected by the password policy (TODO.md E3.1). Lowercase, one per line.",
        f"# Part 1: first {TOP_N} entries of SecLists 10k-most-common.txt (MIT, Daniel Miessler)",
        f"#   {SECLISTS_URL}",
        f"#   retrieved {date.today().isoformat()}, sha256 {hashlib.sha256(raw).hexdigest()}",
        "# Part 2: scripts/pl_common_passwords.txt (own material, Polish patterns).",
        "# Rebuild: uv run python scripts/build_common_passwords.py <10k-most-common.txt>",
    ]
    OUT.write_text("\n".join([*header, *merged]) + "\n", encoding="utf-8", newline="\n")
    sys.stdout.write(
        f"{len(merged)} entries ({len(seclists)} SecLists + {len(polish)} Polish, deduplicated)\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
