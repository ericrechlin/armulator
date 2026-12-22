# SPDX-License-Identifier: GPL-2.0-or-later
"""A face is edited by hand, so a word in it is one text: no two neighboring plain letters are separate texts. The
texts of the plate, of a key's moving cap ("cap") and of a key's two states ("when") are each compared among
themselves."""
import math
import re
import shlex
from pathlib import Path

from fontTools.ttLib import TTFont

FONTS = Path(__file__).resolve().parents[2] / "hp30b/faces"
_metrics = {}
# a line that draws a text; what stands before "text" says whose it is
TEXT = re.compile(r"((?:when key \d+ \d+ )?(?:cap [\d,]+ )?)text ")


def width(value, weight, size):
    """a text's width by its letters' advances"""
    if weight not in _metrics:
        font = TTFont(FONTS / ("PrimeJost-%s.ttf" % weight.title()))
        _metrics[weight] = font.getBestCmap(), font["hmtx"], font["head"].unitsPerEm
    cmap, advances, units = _metrics[weight]
    return sum(advances[cmap[ord(c)]][0] for c in value) * size / units


def texts(face):
    for line in face.splitlines():
        found = TEXT.match(line)
        if not found:
            continue
        x, y, size, color, align, *rest = shlex.split(line[found.end():])
        value = rest.pop()
        weight = rest.pop(0) if rest and rest[0] in ("bold", "medium", "book") else "regular"
        clauses = dict(zip(rest[::2], rest[1::2]))
        x, y, size, angle = float(x), float(y), float(size), float(clauses.get("angle", 0))
        wide = width(value, "regular" if weight == "book" else weight, size)
        # (its left end, along and across its own base line)
        turn = math.radians(angle)
        along = x * math.cos(turn) + y * math.sin(turn) - {"left": 0, "center": wide / 2, "right": wide}[align]
        across = -x * math.sin(turn) + y * math.cos(turn)
        yield (color, size, weight, angle, clauses.get("yscale"), found.group(1)), along, along + wide, across, value


def split_words(path):
    """the pairs of texts of one kind that follow each other on one line with no space between them"""
    found = []
    items = list(texts(Path(path).read_text(encoding="utf-8")))
    for kind, start, end, across, value in items:
        for kind2, start2, _, across2, value2 in items:
            if (kind == kind2 and abs(across - across2) < .06 * kind[1] and -.2 * kind[1] < start2 - end < .12 * kind[1]
                    and start2 > start and re.match(r"\S", value[-1]) and re.match(r"\S", value2[0])):
                found.append('"%s" and "%s" are one word in two texts' % (value, value2))
    return found
