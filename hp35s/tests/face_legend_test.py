#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The 35s face's legends, by their drawn ink: the yellow ones of a row stand on one line and are nearer their own key
than the key above; every key's own legend is in the middle of its part of the key.

    python3 hp35s/tests/face_legend_test.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "hp35s/tools"))
import gen_face_35s as g  # noqa: E402


def wells():
    """every key's well, as it is drawn: code -> (left, top, right, bottom)"""
    out = {}
    for key in g.keys():
        x, y, w, h = g.key_box(key)
        u = h / 72
        out[key["code"]] = (x - 4 * u, y - 4 * u, x + w + 4 * u, y + h + 4 * u)
    return out


def distance(points, box):
    l, t, r, b = box
    return min((max(l - x, 0, x - r) ** 2 + max(t - y, 0, y - b) ** 2) ** .5 for x, y in points)


def main():
    wide = g.face('wide')
    other = []                                      # letters drawn from another font's outlines
    draw = g.T.draw_glyph
    g.T.draw_glyph = lambda f, char, *rest: (other.append(char), draw(f, char, *rest))[1]
    text = g.face()
    g.T.draw_glyph = draw
    bad = ["the outline of '%s' is another font's" % char for char in sorted(set(other))]
    if (ROOT / "hp35s/faces/35s.face").read_text(encoding="utf-8") != text:
        bad.append("faces/35s.face is not the generator's output")
    if (ROOT / "hp35s/faces/35s-wide.face").read_text(encoding="utf-8") != wide:
        bad.append("faces/35s-wide.face is not the generator's output")
    keys = {k["code"]: k for k in g.keys()}
    outlines = wells()
    rows = {}
    for markup, code, points in g.SHIFT:
        # a letter's foot: the lowest ink of its plain capitals; else where the legend's size puts its base line
        rows.setdefault(keys[code]["row"], []).append((markup, code, points))
        x = sum(p[0] for p in points) / len(points)
        own = distance(points, outlines[code])
        above = [(distance(points, box), other) for other, box in outlines.items()
                 if box[3] <= outlines[code][1] and box[0] - 20 < x < box[2] + 20]
        if own < .8:
            bad.append("%s touches its key %d (%.1f)" % (markup, code, own))
        if above and own >= min(above)[0]:
            bad.append("%s is %.1f above its key %d but %.1f under key %d" % (markup, own, code, *min(above)))
    flat = set("ABCDEFGHIKLMNOPRSTUVWXYZ")        # (a round letter overshoots a little, within the margin)
    for row, legends in sorted(rows.items()):
        feet = [(max(y for _, y in points), markup) for markup, _, points in legends if set(markup) <= flat]
        if feet and max(feet)[0] - min(feet)[0] > .8:
            bad.append("row %d's legends do not stand on one line: %s and %s differ by %.1f"
                       % (row, min(feet)[1], max(feet)[1], max(feet)[0] - min(feet)[0]))
        for markup, code, points in legends:
            foot = max(y for _, y in points)
            # descenders and signs reach a little under the line, nothing stands clear above it
            if feet and markup != "=" and foot < min(feet)[0] - 2.5:        # (an equals sign sits at mid-height)
                bad.append("%s stands %.1f above its row's line" % (markup, min(feet)[0] - foot))
    for name, code, middle, points in g.PRIMARY:
        ys = [y for _, y in points]
        off = (min(ys) + max(ys)) / 2 - middle
        if abs(off) > .6:
            bad.append("%s on key %d is %.1f off the middle of its key" % (name, code, off))
    print("\n".join(bad) if bad else "PASS: %d yellow legends, %d key legends" % (len(g.SHIFT), len(g.PRIMARY)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
