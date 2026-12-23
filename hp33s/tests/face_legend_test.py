#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The 33s face's legends: no two overlap, none printed on the plate runs under a key, and each key's legend lies
on its key. The committed face must be the generator's output."""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'tools'))
import gen_face_33s as g  # noqa: E402
sys.path.insert(0, os.path.join(HERE, '..', '..', 'hp35s', 'tests'))
from face_words import split_words  # noqa: E402


def hull(points):
    points = sorted(points)

    def half(seq):
        out = []
        for p in seq:
            while len(out) > 1 and ((out[-1][0] - out[-2][0]) * (p[1] - out[-2][1])
                                    - (out[-1][1] - out[-2][1]) * (p[0] - out[-2][0])) <= 0:
                out.pop()
            out.append(p)
        return out[:-1]
    return half(points) + half(points[::-1])


def depth(a, b):
    """how far two convex outlines reach into each other, in the photograph's pixels; 0 if apart"""
    least = 1e9
    for shape in (a, b):
        for i, p in enumerate(shape):
            q = shape[(i + 1) % len(shape)]
            nx, ny = q[1] - p[1], p[0] - q[0]
            length = (nx * nx + ny * ny) ** .5
            if not length:
                continue
            pa = [(x * nx + y * ny) / length for x, y in a]
            pb = [(x * nx + y * ny) / length for x, y in b]
            least = min(least, min(max(pa), max(pb)) - max(min(pa), min(pb)))
            if least <= 0:
                return 0
    return least


def outline(corners, by):
    """a key as drawn: its corners (rounded, as the generator rounds them), grown by its groove"""
    corners = g.offset(corners, by)
    out = []
    for i, (x, y, r) in enumerate(corners):
        ends = []
        for ox, oy, _ in (corners[i - 1], corners[(i + 1) % len(corners)]):
            length = ((ox - x) ** 2 + (oy - y) ** 2) ** .5
            k = min(r, length / 2) / length
            ends.append((x + (ox - x) * k, y + (oy - y) * k))
        for n in range(9):
            t = n / 8
            out.append(tuple((1 - t) ** 2 * ends[0][a] + 2 * t * (1 - t) * (x, y)[a] + t * t * ends[1][a] for a in (0, 1)))
    return out


def inside(point, shape):
    x, y, within = point[0], point[1], False
    for i, (ax, ay) in enumerate(shape):
        bx, by = shape[i - 1]
        if (ay > y) != (by > y) and x < ax + (y - ay) / (by - ay) * (bx - ax):
            within = not within
    return within


def samples(box, margin):
    """points of a legend's box, `margin` inside its edges"""
    cx, cy = sum(p[0] for p in box) / 4, sum(p[1] for p in box) / 4
    a, b, _, d = box
    w = ((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** .5
    h = ((d[0] - a[0]) ** 2 + (d[1] - a[1]) ** 2) ** .5
    su, sv = max(0, 1 - 2 * margin / max(w, .01)), max(0, 1 - 2 * margin / max(h, .01))
    for i in range(41):
        for j in range(17):
            u, v = .5 + (i / 40 - .5) * su, .5 + (j / 16 - .5) * sv
            p = (a[0] + (b[0] - a[0]) * u + (d[0] - a[0]) * v, a[1] + (b[1] - a[1]) * u + (d[1] - a[1]) * v)
            yield p


def distance(points, shape):
    """the gap between some ink and a key's outline"""
    least = 1e9
    for i, (bx, by) in enumerate(shape):
        ax, ay = shape[i - 1]
        dx, dy = bx - ax, by - ay
        squared = dx * dx + dy * dy
        for x, y in points:
            t = max(0, min(1, ((x - ax) * dx + (y - ay) * dy) / squared)) if squared else 0
            least = min(least, ((x - ax - t * dx) ** 2 + (y - ay - t * dy) ** 2) ** .5)
    return least


def base_lines():
    """every pair of keys' shift legends stand on one line: where each legend's text stands (or a mark's foot), as the
    drawn face has it, across its pair's line"""
    bad, groups = [], {}
    for markup, code, angle, ink, lines in g.SHIFT:
        sa, ca = math.sin(angle), math.cos(angle)
        across = lambda x, y: -x * sa + y * ca
        feet = []
        for line in lines:
            word = line.split()
            if word[0] == 'text' and float(word[3]) > .82 * g.PLATE * g.SCALE:      # (not a raised figure)
                x, y = float(word[1]) / g.SCALE + g.X0, float(word[2]) / g.SCALE + g.Y0
                feet.append(across(x, y) + float(word[3]) / g.SCALE * .35 * g.PLATE_TALL)   # (its point: the capitals' middle)
        if not feet:                                           # a drawn mark: its lowest ink
            feet = [max(across(x, y) for x, y in ink)]
        if code < g.DOWN:
            pair = ('bar', code)
        else:
            row, col = divmod(code - g.DOWN, 5)
            pair = (row, ('left pair', 'left pair', 'middle', 'right pair', 'right pair')[col], angle > 0)
        groups.setdefault(pair, []).extend((f, markup) for f in feet)
    for pair, feet in sorted(groups.items(), key=str):
        low, high = min(feet), max(feet)
        if high[0] - low[0] > .8:
            bad.append('the legends of %s do not stand on one line: %s and %s differ by %.1f'
                       % (pair, low[1], high[1], high[0] - low[0]))
    return bad


def nearer_their_keys(outlines):
    """each shift legend is nearer the key below it than any key above it, and touches neither"""
    bad = []
    middles = {code: sum(p[1] for p in shape) / len(shape) for code, shape in outlines.items()}
    for markup, code, angle, ink, lines in g.SHIFT:
        y = sum(p[1] for p in ink) / len(ink)
        x = sum(p[0] for p in ink) / len(ink)
        own = distance(ink, outlines[code])
        above = [(distance(ink, shape), other) for other, shape in outlines.items()
                 if other != code and middles[other] < y and min(p[0] for p in shape) - 60 < x < max(p[0] for p in shape) + 60]
        if own < .8:
            bad.append('%s touches its key %d (%.1f)' % (markup, code, own))
        if above and own >= min(above)[0]:
            bad.append('%s is %.1f above its key %d but %.1f under key %s' % (markup, own, code, *min(above)))
    return bad


def centred():
    """each key's own legend is in the middle of its part of the key, by its drawn ink"""
    bad = []
    for name, code, angle, ink, (cx, cy) in g.PRIMARY:
        if code >= g.DOWN:
            row, col = divmod(code - g.DOWN, 5)
            face = g.face_of(g.key_corners(row, col))
            mid = g.middle(face, cx, col == 2)
        else:
            corners = g.bar_corners(code)[0]
            mid = (g.along(corners[0], corners[1], cx) + g.along(corners[3], corners[2], cx)) / 2
        v = [-(x - cx) * math.sin(angle) + (y - mid) * math.cos(angle) for x, y in ink]
        off = (min(v) + max(v)) / 2
        if abs(off) > .6:
            bad.append('%s on key %d is %.1f off the middle of its key' % (name, code, off))
    return bad


def main():
    wide = g.face('wide')
    other = []                                      # letters drawn from another font's outlines
    draw = g.T.draw_glyph
    g.T.draw_glyph = lambda f, char, *rest: (other.append(char), draw(f, char, *rest))[1]
    text = g.face()
    g.T.draw_glyph = draw
    bad = ['the outline of "%s" is another font\'s' % char for char in sorted(set(other))]
    with open(os.path.join(HERE, '..', 'faces', '33s.face'), encoding='utf-8') as file:
        if file.read() != text:
            bad.append('faces/33s.face is not the generator\'s output')
    with open(os.path.join(HERE, '..', 'faces', '33s-wide.face'), encoding='utf-8') as file:
        if file.read() != wide:
            bad.append('faces/33s-wide.face is not the generator\'s output')
    keys = {}
    for code in range(44):
        corners = g.key_corners(*divmod(code - g.DOWN, 5)) if code >= g.DOWN else g.bar_corners(code)[0]
        keys[code] = hull([(x, y) for x, y, _ in corners])
    legends = [(m, hull(c), key) for m, c, key in g.LEGENDS]
    drawn_keys = {code: outline(g.key_corners(*divmod(code - g.DOWN, 5)) if code >= g.DOWN else g.bar_corners(code)[0],
                                3 if code >= g.DOWN else 1) for code in range(44)}
    drawn_keys['pad'] = outline(g.PAD, 2)
    for name, corners, key in g.LEGENDS:
        for code, shape in drawn_keys.items():
            if key is None and any(inside(p, shape) for p in samples(corners, .3)):
                bad.append('%s at %.0f,%.0f touches key %s' % (name, corners[0][0], corners[0][1], code))
    for i, (name, box, key) in enumerate(legends):
        for other, box2, key2 in legends[i + 1:]:
            if (key is None or key != key2) and depth(box, box2) > .5:
                bad.append('%s overlaps %s by %.1f' % (name, other, depth(box, box2)))
        if key is not None and any(depth([p, (p[0] + .1, p[1]), (p[0], p[1] + .1)], keys[key]) == 0 for p in box):
            bad.append('%s leaves its key %d' % (name, key))
    drawn_keys['pad'] = outline(g.BLOCK, 0)
    bad += base_lines() + nearer_their_keys(drawn_keys) + centred()
    for name in ('33s.face', '33s-wide.face'):
        bad += split_words(os.path.join(HERE, '..', 'faces', name))
    print('\n'.join(bad) if bad else 'PASS: %d legends, %d of them shift legends, %d on keys' % (
        len(legends), len(g.SHIFT), len(g.PRIMARY)))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
