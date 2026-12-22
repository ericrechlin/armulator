# SPDX-License-Identifier: GPL-2.0-or-later
"""Where the ink of a face's letters is, for centring legends and for the tests: points along a glyph's outline in our
font (Jost)."""
from functools import lru_cache
from pathlib import Path

from fontTools.pens.basePen import decomposeQuadraticSegment
from fontTools.pens.recordingPen import RecordingPen
from fontTools.ttLib import TTFont

FONTS = Path(__file__).resolve().parents[2] / "hp30b/faces"


@lru_cache(None)
def font(weight):
    f = TTFont(FONTS / ("PrimeJost-%s.ttf" % weight.title()))
    return f.getGlyphSet(), f.getBestCmap(), f["head"].unitsPerEm, f["OS/2"].sCapHeight


@lru_cache(None)
def outline_points(weight, char):
    """points along the ink's outline of one glyph, in the font's units"""
    glyphs, names, _, _ = font(weight)
    pen, out, last = RecordingPen(), [], None
    glyphs[names[ord(char)]].draw(pen)
    for op, pts in pen.value:
        if op in ("moveTo", "lineTo"):
            out.append(pts[0])
            last = pts[0]
        elif op == "qCurveTo":
            for c, e in decomposeQuadraticSegment(pts):
                out += [tuple((1 - t) ** 2 * last[i] + 2 * t * (1 - t) * c[i] + t * t * e[i] for i in (0, 1))
                        for t in (.25, .5, .75, 1)]
                last = e
    return tuple(out)


def text_points(x, y, size, value, weight="medium", align="center", tall=1.0):
    """the outline points of a face's text: x its alignment point, y the middle of its capitals"""
    glyphs, names, upm, cap = font(weight)
    wide = sum(glyphs[names[ord(c)]].width for c in value) * size / upm
    at, base = x - {"center": wide / 2, "left": 0, "right": wide}[align], y + cap * size / upm / 2 * tall
    for c in value:
        for px, py in outline_points(weight, c):
            yield at + px * size / upm, base - py * size / upm * tall
        at += glyphs[names[ord(c)]].width * size / upm
