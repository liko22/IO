"""Turn segno's inline SVG back into pixels so a real QR decoder can read it (tests only).

segno draws each dark run as a horizontal stroke: ``M x y.5`` / ``m dx dy`` move the pen,
``h n`` draws n modules. Anything else in the path is unexpected and fails loudly.
"""

from __future__ import annotations

import re

import numpy as np
import numpy.typing as npt

_VIEWBOX = re.compile(r'viewBox="0 0 (\d+) (\d+)"')
_PATH = re.compile(r'<path[^>]* d="([^"]+)"')
_TOKEN = re.compile(r"([MmHhVvZz])\s*(-?[\d.]+)?(?:\s+(-?[\d.]+))?")


def rasterize(svg: str, scale: int = 8) -> npt.NDArray[np.uint8]:
    """Grayscale image (dark modules = 0, light = 255) of the QR drawn by `svg`."""
    size = _VIEWBOX.search(svg)
    path = _PATH.search(svg)
    assert size and path, "not a segno inline SVG"
    width, height = int(size.group(1)), int(size.group(2))
    grid = np.full((height, width), 255, dtype=np.uint8)
    x = y = 0.0
    for command, a, b in _TOKEN.findall(path.group(1)):
        if command == "M":
            x, y = float(a), float(b)
        elif command == "m":
            x, y = x + float(a), y + float(b)
        elif command == "h":
            run = float(a)
            grid[int(y), int(x) : int(x + run)] = 0
            x += run
        else:
            raise AssertionError(f"unexpected SVG path command {command!r}")
    return np.kron(grid, np.ones((scale, scale), dtype=np.uint8))
