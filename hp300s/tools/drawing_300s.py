# SPDX-License-Identifier: GPL-2.0-or-later
"""Dimensions shared by the two cases, and lettering in the supplied Jost."""
import functools
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hp30b/tools"))
import gen_face as G  # noqa: E402

# Both calculators have the same physical size. Use the higher-resolution
# SmartCalc photograph for the outline, including the narrow outer rim.
UPRIGHT = (1284, 2586)
LANDSCAPE = (2376, 1488)
advance = functools.lru_cache(None)(G.advance)


def lettering(f, x, y, size, ink, value, width):
    """Keep the cap height even where a word needs narrower letters."""
    across = min(1, width / (advance(value) * size))
    old = f.yscale
    if across < 1:
        # The face format has a height scale. Restore just the vertical
        # dimension after squeezing the text to its available width.
        f.yscale = (old or 1) / across
    f.text(x, y, size * across, ink, value)
    f.yscale = old
