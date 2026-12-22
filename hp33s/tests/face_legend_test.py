#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The 33s face's legends: no two overlap, none printed on the plate runs under a key, and each key's legend lies
on its key. The committed face must be the generator's output."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'tools'))
import gen_face_33s as g  # noqa: E402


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


def main():
    text = g.face()
    bad = []
    with open(os.path.join(HERE, '..', 'faces', '33s.face'), encoding='utf-8') as file:
        if file.read() != text:
            bad.append('faces/33s.face is not the generator\'s output')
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
            if key is None and any(inside(p, shape) for p in samples(corners, 1)):
                bad.append('%s at %.0f,%.0f touches key %s' % (name, corners[0][0], corners[0][1], code))
    for i, (name, box, key) in enumerate(legends):
        for other, box2, key2 in legends[i + 1:]:
            if (key is None or key != key2) and depth(box, box2) > .5:
                bad.append('%s overlaps %s by %.1f' % (name, other, depth(box, box2)))
        if key is not None and any(depth([p, (p[0] + .1, p[1]), (p[0], p[1] + .1)], keys[key]) == 0 for p in box):
            bad.append('%s leaves its key %d' % (name, key))
    print('\n'.join(bad) if bad else 'PASS: %d legends' % len(legends))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
