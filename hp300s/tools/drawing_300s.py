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
    if value == "M+":
        # The font has its plus on the line of the small letters. Centre
        # the bar and the upright on the M instead.
        left = x - advance(value)*size*across/2
        f.text(left, y, size*across, ink, "M", align="left")
        f.text(left + advance("M")*size*across, y-.0895*size, size*across, ink, "+", align="left")
    else:
        f.text(x, y, size * across, ink, value)
    f.yscale = old


def exchange(f, x, y, scale, ink):
    """One open double arrow, as on both S/D keys."""
    for side in (-1, 1):
        tip = x + side*3.8*scale
        wing = x + side*1.9*scale
        for sign in (-1, 1):
            f.line(tip, y, wing, y+sign*2.45*scale, .82*scale, ink)
        f.line(x-3*scale, y+side*scale, x+3*scale, y+side*scale, .82*scale, ink)


def comma(f, x, y, height, ink):
    """The comma above the right parenthesis, a round ball with a tail curving to its foot."""
    f.path(ink, [(c, *(at + v*height for at, v in zip((x, y)*2, points))) for c, *points in (
        ("M", -.33, -.18), ("Q", -.33, -.5, 0, -.5), ("Q", .33, -.5, .33, -.12), ("Q", .33, .28, -.12, .5),
        ("L", -.2, .4), ("Q", .06, .24, .09, .1), ("Q", .04, .13, -.02, .13), ("Q", -.33, .13, -.33, -.18))])


def minus(f, x, y, size, ink, memory, length=.68):
    """Horizontal stroke centred on the capitals, between parentheses or after M."""
    if memory:
        # A shorter stroke keeps its distance to the M, and the pair its middle.
        x += (.68-length)*size/2
        f.text(x-.37*size, y, size, ink, "M")
        x += (.13+length/2)*size
    else:
        for sign, shape in ((-1, G.S.LPAREN), (1, G.S.RPAREN)):
            G.symbol(f, shape, x+sign*.52*size, y, .86*size, ink, ink)
    f.fill(x-length*size/2, y-.05*size, length*size, .1*size, ink)
