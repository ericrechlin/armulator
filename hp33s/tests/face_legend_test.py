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
    for i, (name, box, key) in enumerate(legends):
        for other, box2, key2 in legends[i + 1:]:
            if (key is None or key != key2) and depth(box, box2) > .5:
                bad.append('%s overlaps %s by %.1f' % (name, other, depth(box, box2)))
        for code, shape in keys.items():
            if key is None and depth(box, shape) > 1:
                bad.append('%s runs under key %d by %.1f' % (name, code, depth(box, shape)))
        if key is not None and any(depth([p, (p[0] + .1, p[1]), (p[0], p[1] + .1)], keys[key]) == 0 for p in box):
            bad.append('%s leaves its key %d' % (name, key))
    print('\n'.join(bad) if bad else 'PASS: %d legends' % len(legends))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
