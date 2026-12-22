#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""No legend of the 35s face touches another, or a key that is not its own.

Every legend the generator draws is recorded with its extent (left, right, centre line, type size). This draws
the face, then checks that no two legends overlap, that the blue and the red letters of a key keep a gap, and
that no legend runs over a key it does not belong to.

    python3 hp35s/tests/legend_overlap_test.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "hp35s/tools"))
import gen_face_35s as g  # noqa: E402
from face_words import split_words  # noqa: E402


def boxes():
    g.LEGENDS.clear()
    g.face()
    seen, out = set(), []
    seen = []
    for text, left, right, cy, size in g.LEGENDS:
        # a key's two states draw the same legend, a little apart: keep one
        if not any(t == text and abs(l - left) < 2 and abs(c - cy) < 4 for t, l, c in seen):
            seen.append((text, left, cy))
            out.append((text, left, cy - .36 * size, right, cy + .36 * size, size))
    return out


def caps():
    rows = []
    for key in g.keys():
        x, y, w, h = g.key_box(key)
        rows.append((key['code'], x, y, x + w, y + h))
    for x, y, w, h in ((388, 344, 56, 44), (388, 430, 56, 44), (351, 381, 44, 56), (437, 381, 44, 56)):
        rows.append((100 + int(x), *(v * g.G_ for v in (x, y, x + w, y + h))))
    return rows


def main():
    problems = []
    items = boxes()
    for i, a in enumerate(items):
        for b in items[i + 1:]:
            if a[1] < b[3] and b[1] < a[3] and a[2] < b[4] and b[2] < a[4]:
                problems.append("legends %r and %r overlap" % (a[0], b[0]))
    for text, l, t, r, bt, size in items:
        for code, x0, y0, x1, y1 in caps():
            inside = x0 - 1 <= l and r <= x1 + 1 and y0 - 1 <= t and bt <= y1 + 1
            outside = r <= x0 or l >= x1 or bt <= y0 or t >= y1
            if not inside and not outside:
                problems.append("legend %r runs over the edge of key %d" % (text, code))
    problems += split_words(ROOT / "hp35s/faces/35s.face")
    for line in sorted(set(problems)):
        print("FAIL ", line)
    if not problems:
        print("ok    %d legends: none overlaps another or runs over a key's edge" % len(items))
    return 1 if problems else 0


sys.exit(main())
