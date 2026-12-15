"""QR code rendering for TOTP enrollment, entirely local (AGENTS.md §6.1: no QR web services)."""

from __future__ import annotations

import segno

# Medium error correction (~15 %): survives a slightly blurry phone-camera shot of a monitor.
ERROR_CORRECTION = "m"
QUIET_ZONE_MODULES = 4  # the QR spec's required margin


def qr_svg(text: str) -> str:
    """An inline SVG element (no XML declaration, no fixed size, with a viewBox) encoding `text`.
    The UI adds role="img" and a Polish aria-label (E4.4)."""
    code = segno.make(text, error=ERROR_CORRECTION, micro=False)
    svg: str = code.svg_inline(scale=1, border=QUIET_ZONE_MODULES, omitsize=True)
    return svg
