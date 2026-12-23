# SPDX-License-Identifier: GPL-2.0-or-later
"""Write the HP Prime faces and their fonts.

    python3 -B gen.py MEASURE.json JOST.ttf OUTDIR [--plain]

MEASURE.json is measure.py's reading of the original photograph; JOST.ttf the variable font in
the Jost family. --plain leaves the lettering off (geometry only).
"""
import json
import math
import os
import random
import sys

from fontTools import subset
from fontTools.pens.recordingPen import RecordingPen

import jost
import legends
import symbols as S

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'lite', 'tools'))
from joined import joined  # noqa: E402

K = 960 / 929          # design units per picture pixel: the screen window is 960 wide
W, H = 1156, 2461
FONTS = {'regular': (410, 'Regular'), 'medium': (500, 'Medium'), 'bold': (660, 'Bold')}
PANEL = '#222222'      # the keyboard's part of the black panel, one color (the picture has a reflection)
OUTLINED = {'LN': 600, '×': 730}         # weights the three fonts do not reach
TITLE = 'HP Prime Graphing Calculator'
HOLDER = '#232323'       # the holders above the metal keys (the black keys' are #1c1c1c on black)
TEXT_OF = {'compare': '≤,≥,≠'}       # set in Jost after all


def n(v):
    s = '%.1f' % v                      # a tenth of a design unit is well under a screen pixel
    return s.rstrip('0').rstrip('.') if '.' in s else s


def gray(v):
    return '#%02x%02x%02x' % (v, v, v)


def rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def hexc(c):
    return '#%02x%02x%02x' % tuple(min(255, max(0, round(v))) for v in c)


def scaled(h, k):
    return hexc(tuple(v * k for v in rgb(h)))


def mix(a, b, t):
    return hexc(tuple(x + (y - x) * t for x, y in zip(rgb(a), rgb(b))))


class Face:
    def __init__(self):
        self.lines = []
        self.ox = self.oy = 0      # added to every picture coordinate
        self.reach = {}            # key code: [x0, y0, x1, y1] its own art covers, design units
        self.near = {}             # key code: the other keys' wells, design units, with a margin
        self.head = []             # directives after the fonts (the Compact view)
        self.groups = False        # write the compact groups (only the landscape has them)

    def grow(self, when, x0, y0, x1, y1):
        if not when:
            return
        r = self.reach.setdefault(when[0], [x0, y0, x1, y1])
        r[:] = [min(r[0], x0), min(r[1], y0), max(r[2], x1), max(r[3], y1)]

    def set_group(self, name):
        """Compact view: the lines that follow belong to this group ('none' for no group)"""
        if self.groups:
            self.lines.append('compact-group ' + name)

    def add(self, line, when=None):
        self.lines.append(('when key %d %d ' % when if when else '') + line)

    def rect(self, x0, y0, x1, y1, fill, r=0, when=None, extra=''):
        """picture pixels"""
        x0, y0, x1, y1 = x0 + self.ox, y0 + self.oy, x1 + self.ox, y1 + self.oy
        radius = ' radius %s' % n(r * K) if r > 0 else ''
        self.grow(when, x0 * K, y0 * K, x1 * K, y1 * K)
        self.add('rect %s %s %s %s%s %s%s' % (n(x0 * K), n(y0 * K), n((x1 - x0) * K), n((y1 - y0) * K),
                                              radius, fill, extra), when)

    def ellipse(self, x, y, w, h, fill, when=None, extra=''):
        x, y = x + self.ox, y + self.oy
        self.grow(when, x * K, y * K, (x + w) * K, (y + h) * K)
        self.add('ellipse %s %s %s %s %s%s' % (n(x * K), n(y * K), n(w * K), n(h * K), fill, extra), when)

    def line(self, x1, y1, x2, y2, width, color, when=None, extra=''):
        x1, y1, x2, y2 = x1 + self.ox, y1 + self.oy, x2 + self.ox, y2 + self.oy
        self.grow(when, (min(x1, x2) - width) * K, (min(y1, y2) - width) * K,
                  (max(x1, x2) + width) * K, (max(y1, y2) + width) * K)
        self.add('line %s %s %s %s %s %s%s' % (n(x1 * K), n(y1 * K), n(x2 * K), n(y2 * K), n(width * K),
                                               color, extra), when)

    def path(self, color, contours, when=None, extra=''):
        """contours: lists of points; (cx, cy, (x, y)) is a quadratic curve"""
        if self.ox or self.oy:
            def move(q):
                if len(q) == 3:
                    return (q[0] + self.ox, q[1] + self.oy, (q[2][0] + self.ox, q[2][1] + self.oy))
                return (q[0] + self.ox, q[1] + self.oy)
            contours = [[move(q) for q in c] for c in contours]
        for c in contours:
            for q in c:
                for x, y in ([q] if len(q) == 2 else [(q[0], q[1]), q[2]]):
                    self.grow(when, x * K, y * K, x * K, y * K)
        words = []
        for c in contours:
            words.append(['M', n(c[0][0] * K), n(c[0][1] * K)])
            for p in c[1:]:
                if len(p) == 3:
                    words.append(['Q', n(p[0] * K), n(p[1] * K), n(p[2][0] * K), n(p[2][1] * K)])
                else:
                    words.append(['L', n(p[0] * K), n(p[1] * K)])
        head = 'path %s%s' % (color, extra)
        row = []
        first = True
        for w in words:
            if len(row) + len(w) > 48:
                self.add(head + ' ' + ' '.join(row), when) if first else self.add('path+ ' + ' '.join(row))
                first, row = False, []
            row += w
        self.add(head + ' ' + ' '.join(row), when) if first else self.add('path+ ' + ' '.join(row))

    def symbol(self, shapes, color, bg, when=None, anchor=True):
        a, b, c, d = S.box_of(shapes)
        uni = ' uniform %s %s' % (n(((a + c) / 2 + self.ox) * K), n(((b + d) / 2 + self.oy) * K)) if anchor else ''
        for shape in shapes:
            ink = color if shape[1] == 'ink' else bg
            kind = shape[0]
            if kind == 'path':
                self.path(ink, shape[2], when, uni)
            elif kind == 'rect':
                x, y, w, h, r = shape[2:]
                self.rect(x, y, x + w, y + h, 'fill ' + ink, r, when, uni)
            elif kind == 'ellipse':
                self.ellipse(*shape[2:], 'fill ' + ink, when, uni)
            else:
                self.line(*shape[2:], ink, when, uni)

    def text(self, text, box, color, weight, when=None, stretch=1.0, drop=0.0):
        """text fitted to its ink box [x0, y0, x1, y1] in picture pixels; 'stretch' and 'drop'
        then make it taller and move it down (the pressed front)"""
        x0, y0, x1, y1 = box[:4]
        y0_text, height = y0, y1 - y0
        if stretch != 1.0:               # the outlines take the stretch in their box
            height = (y1 - y0) * stretch
            y0_text = (y0 + y1) / 2 - height / 2
        if text == '−':                  # a bar: as type it would be set very large
            self.rect(x0, y0 + drop, x1, y1 + drop, 'fill ' + color, 0.4, when)
            return
        a, b, c, d, _ = jost.extent(FONTS[weight][0], text)
        sx = (x1 - x0) / (c - a) * 1000          # em size, picture pixels
        sy = (y1 - y0) / (d - b) * 1000
        if text == 'I':
            sx = sy
        base = y1 + b * sy / 1000
        cap = base - 0.35 * sy
        adv = sum(jost.instance(FONTS[weight][0])['hmtx'][jost.instance(FONTS[weight][0]).getBestCmap()[ord(ch)]][0]
                  for ch in text)
        center = (x0 + x1) / 2 - ((a + c) / 2 - adv / 2) * sx / 1000
        yscale = sy / sx * stretch
        clause = '' if weight == 'regular' else ' ' + weight
        if abs(yscale - 1) > 0.004:
            clause += ' yscale %.3f' % yscale
        # the reach the engine checks: the advance wide, an em (times yscale) each way
        half = adv * sx / 1000 * K / 2
        tall = sx * yscale * K
        center, cap = center + self.ox, cap + self.oy
        reach = (center * K - half, (cap + drop) * K - tall, center * K + half, (cap + drop) * K + tall)
        # Type that would make this key's cover reach another key is drawn as its outlines,
        # which the engine measures exactly: two neighbors held must not redraw each other.
        # (type keeps its shape when the face is squeezed, down to 0.8 of its height here)
        if when and any(reach[0] < x1 and reach[2] > x0 and reach[1] - tall / 4 < y1 and reach[3] + tall / 4 > y0
                        for x0, y0, x1, y1 in self.near.get(when[0], ())):
            top = y0_text + drop
            self.symbol(outlined(text, (box[0], top, box[2], top + height), FONTS[weight][0]), color,
                        color, when)
            return
        self.grow(when, *reach)
        self.add('text %s %s %s %s center%s "%s"' % (n(center * K), n((cap + drop) * K), n(sx * K), color,
                                                    clause, text), when)


# ---- the case -----------------------------------------------------------

def under_keys(offset=lambda key: (0, 0)):
    """the part of each metal key's well that hides the plate whatever the key does"""
    boxes = []
    for key in legends.KEYS:
        if key['kind'] == legends.METAL:
            x, y, w, h = key['well']
            dx, dy = offset(key)
            boxes.append((x + dx + 10, y + dy + 4, x + dx + w - 10, y + dy + h - 4))
    return boxes


def case(f, m):
    rows = m['outline']
    left = [(x0, y) for y, x0, x1 in rows]
    right = [(x1, y) for y, x0, x1 in rows]
    outline = [(x, y) for x, y in left] + [(x, y) for x, y in reversed(right)]
    outline = [(x, min(y + (1 if y == 2380 else 0), 2381)) for x, y in outline]

    def inset(d):
        out = []
        for x, y in outline:
            out.append((min(max(x, d), 1118 - d), min(max(y, d), 2381 - d)))
        return out

    upper = [p for p in outline if p[1] <= 1252]
    f.path('#585858', [outline])
    f.path('#424242', [[(min(max(x, 1.5), 1116.5), max(y, 1.5)) for x, y in outline]])
    # the top face of the rim is darker than its sides
    top_l = [(x + 1.5, y + 1.5) for x, y in left if y <= 18]
    top_r = [(x - 1.5, y + 1.5) for x, y in right if y <= 18]
    f.path('#2d2d2d', [top_l[::-1] + top_r + [(1098, 24), (20, 24)]])
    f.rect(19.5, 19.5, 1098.5, 1252, 'fill #343434', 48)
    f.rect(26, 26, 1092, 1252, 'fill #0f0f0f', 42)
    f.rect(28, 28, 1090, 1252, 'fill #1e1e1e', 40)
    # the keyboard's panel below the glass
    f.rect(28, 941, 1090, 1252, 'fill ' + PANEL)
    f.rect(28, 939.5, 1090, 941.5, 'fill #0b0b0b')

    # the chrome rim of the lower part, and the brushed plate inside it
    lower_l = [(x0, y) for y, x0, x1 in rows if y > 1253]
    lower_r = [(x1, y) for y, x0, x1 in rows if y > 1253]
    silhouette = _smooth([(0, 1253), (1118, 1253)] + lower_r + lower_l[::-1])
    f.path('#a8a8a8', [_below(silhouette, 1252)])
    rim(f, m['rim'])
    plate = _smooth([(26, 1253), (1091.5, 1253)] + [tuple(p) for p in m['plate_line']])
    f.path('#8c8c8c', [_below(plate, 1252)])
    brushed(f, plate, m['plate_profile'], under_keys())
    # the dark line round the plate, over the ends of its streaks
    f.path('#171717', [_below(S._offset(plate, 1.6), 1252), _below(S._offset(plate, -1.4), 1252)[::-1]])
    f.rect(0, 1250.6, 1118, 1253.6, 'fill #101010')


def rim(f, points):
    """the chrome rim: a quad for each step along the measured points, the dull inner part and the
    bright outer one"""
    fine = []
    for a, b in zip(points, points[1:]):
        for k in range(3):
            t = k / 3
            fine.append([a[i] + (b[i] - a[i]) * t for i in range(5)] + [mix(a[5], b[5], t), mix(a[6], b[6], t)])
    fine.append(points[-1])
    for a, b in zip(fine, fine[1:]):
        length = math.hypot(b[0] - a[0], b[1] - a[1]) or 1
        tx, ty = (b[0] - a[0]) / length * 0.7, (b[1] - a[1]) / length * 0.7     # overlap the next one

        def at(p, d, t=0):
            return (p[0] + p[2] * d + tx * t, max(1252, p[1] + p[3] * d + ty * t))
        split_a, split_b = min(7, a[4] * 0.55), min(7, b[4] * 0.55)
        f.path(mix(a[6], b[6], 0.5), [[at(a, split_a - 0.5), at(a, a[4] - 0.3), at(b, b[4] - 0.3, 1),
                                       at(b, split_b - 0.5, 1)]])
        f.path(mix(a[5], b[5], 0.5), [[at(a, 0.5), at(a, split_a), at(b, split_b, 1), at(b, 0.5, 1)]])


def _span(poly, y):
    """the left and right edges of the polygon at height y"""
    xs = [p[0] + (q[0] - p[0]) * (y - p[1]) / (q[1] - p[1])
          for p, q in zip(poly, poly[1:] + poly[:1]) if (p[1] > y) != (q[1] > y)]
    return (min(xs), max(xs)) if xs else None


def across(f, plate, profile):
    """brushed metal, left to right: thin bands that follow the light from top to bottom, with long
    streaks, and half over them the same colors again with other streaks, so that no two ends line
    up"""
    top, bottom = min(p[1] for p in plate), max(p[1] for p in plate)
    flipped = [(py, px) for px, py in plate]
    left, right = min(p[0] for p in plate), max(p[0] for p in plate)

    def shade(y):
        for (ya, ca), (yb, cb) in zip(profile, profile[1:]):
            if y <= yb:
                return mix(ca, cb, max(0, (y - ya) / (yb - ya)))
        return profile[-1][1]

    def band(y0, y1):
        """the plate between two heights, on whole design units"""
        ys = [y0 + (y1 - y0) * k / 6 for k in range(7)]
        spans = [_span(plate, min(max(y, top + 0.5), bottom - 0.5)) for y in ys]
        points = [(a, y) for (a, _), y in zip(spans, ys)][::-1] + [(b, y) for (_, b), y in zip(spans, ys)]
        return [(round(x * K) / K, round(y * K) / K) for x, y in points]
    thin = 7.0
    for over, texture in (('', ' texture brushed 0 24 1 7 phase shared'),
                          ('80', ' texture brushed 0 32 1 29 phase shared')):
        y = top
        while y < bottom:
            below = y + thin if over else y + thin + 7     # opaque ones overlap deeply: no seams
            f.path(shade(y + thin / 2) + over, [band(y, min(bottom, below))], None, texture)
            y += thin


def brushed(f, plate, profile, hidden):
    """brushed metal, up and down: slices with ragged ends, each with its own streaks, so that the
    streaks are short and their ends fall on no one line; 'hidden' are boxes the keys cover"""
    top, bottom = min(p[1] for p in plate), max(p[1] for p in plate) - 0.3

    def shade(y):
        for (ya, ca), (yb, cb) in zip(profile, profile[1:]):
            if y <= yb:
                return mix(ca, cb, max(0, (y - ya) / (yb - ya)))
        return profile[-1][1]

    def edges(y):
        return _span(plate, min(max(y, top + 0.5), bottom))
    # under: the light, smoothly from top to bottom, with long faint streaks; over it, half
    # transparent, the short streaks. The under color makes up for the gray laid over it.
    alpha, gray_over = 0.55, 176

    def band(y0, y1):
        """the plate between two heights"""
        ys = [y0 + (y1 - y0) * k / 3 for k in range(4)]
        return [(edges(y)[0], y) for y in ys[::-1]] + [(edges(y)[1], y) for y in ys]
    y, thin = top, 7.0
    while y < bottom:
        target = rgb(shade(y + thin / 2))
        under = hexc(tuple((v - alpha * gray_over) / (1 - alpha) for v in target))
        f.path(under, [band(y, min(bottom, y + thin + 7))], None,       # deep overlap: no seams when small
               ' texture brushed 90 16 1 7 phase shared')
        y += thin
    step, ragged = 44, 20            # ragged under half a step: two edges never cross
    over = '%s%02x' % (gray(gray_over), round(alpha * 255))
    left, right = min(p[0] for p in plate), max(p[0] for p in plate)
    flipped = [(py, px) for px, py in plate]

    def limits(x):
        """the plate's top and bottom at x"""
        return _span(flipped, min(max(x, left + 0.3), right - 0.3))

    # where the plate's own edge turns, a point, so that every edge can follow it
    turns, last = [left, right], limits(left)
    for k in range(1, int(right - left)):
        here = limits(left + k)
        if max(abs(here[0] - last[0]), abs(here[1] - last[1])) >= 4:
            turns.append(left + k)
            last = here

    turns.sort()

    def edge(i, y0):
        """the ragged line between two slices, in steps: both are cut along it, leaving no gap"""
        rng = random.Random(i)
        line, x = [], left
        while x < right:
            x2 = min(right, x + rng.uniform(5, 13))
            y = y0 + rng.uniform(-ragged, ragged)
            line += [(x, y)] + [(t, y) for t in turns if x < t < x2] + [(x2, y)]
            x = x2
        return _on_show(line, limits, hidden)

    edges_between = [_on_show([(x, -1e9) for x in turns], limits, [])]
    i, y0 = 1, top + step
    while y0 < bottom:
        edges_between.append(edge(i, y0))
        i, y0 = i + 1, y0 + step
    edges_between.append(_on_show([(x, 1e9) for x in turns], limits, []))
    for i, (upper, lower) in enumerate(zip(edges_between, edges_between[1:])):
        f.path(over, [upper + lower[::-1]], None, ' texture brushed 90 32 1 %d' % (11 + i))


def _on_show(points, limits, hidden):
    """a slice's edge cut to the plate, in whole design units, without the points that a key's
    well hides along with both their neighbors"""
    def whole(v):
        return round(v * K) / K
    cut = [(whole(x), whole(min(max(y, limits(x)[0]), limits(x)[1]))) for x, y in points]

    def inside(p, box):
        return box[0] <= p[0] <= box[2] and box[1] <= p[1] <= box[3]
    keep = [p for i, p in enumerate(cut)
            if not (0 < i < len(cut) - 1 and any(all(inside(q, box) for q in cut[i - 1:i + 2]) for box in hidden))]
    return [p for i, p in enumerate(keep) if i == 0 or p != keep[i - 1]]


def _smooth(poly, rounds=2):
    """corner cutting, leaving the sharp corners (more than 35 degrees) as they are"""
    for _ in range(rounds):
        out = []
        for i, q in enumerate(poly):
            p, r = poly[i - 1], poly[(i + 1) % len(poly)]
            turn = math.atan2(r[1] - q[1], r[0] - q[0]) - math.atan2(q[1] - p[1], q[0] - p[0])
            if abs((turn + math.pi) % (2 * math.pi) - math.pi) > math.radians(35):
                out.append(q)
            else:
                out += [(q[0] + (p[0] - q[0]) * 0.25, q[1] + (p[1] - q[1]) * 0.25),
                        (q[0] + (r[0] - q[0]) * 0.25, q[1] + (r[1] - q[1]) * 0.25)]
        poly = out
    return poly


def _below(poly, y0):
    """the polygon cut off above y0"""
    out = []
    for i, q in enumerate(poly):
        p = poly[i - 1]
        if (p[1] >= y0) != (q[1] >= y0):
            t = (y0 - p[1]) / (q[1] - p[1])
            out.append((p[0] + (q[0] - p[0]) * t, y0))
        if q[1] >= y0:
            out.append(q)
    return out


def screen(f):
    f.rect(91, 122, 1030, 830, 'fill #4b4b4b')
    f.rect(96, 127, 1025, 825, 'fill #232323')


# ---- roundel and title --------------------------------------------------

def svg_contours(path_data):
    """the contours of an SVG path (m c h v l z, either case), cubic curves as
    ('C', c1, c2, end)"""
    import re
    words = re.findall(r'[A-Za-z]|-?\d*\.?\d+(?:e-?\d+)?', path_data)
    contours, cur, pos, start, cmd, i = [], None, (0.0, 0.0), (0.0, 0.0), None, 0

    def num():
        nonlocal i
        i += 1
        return float(words[i - 1])

    def point(rel):
        x, y = num(), num()
        return (pos[0] + x, pos[1] + y) if rel else (x, y)

    while i < len(words):
        if words[i].isalpha():
            cmd = words[i]
            i += 1
            if cmd in 'zZ':
                pos = start
                continue
        rel = cmd.islower()
        c = cmd.upper()
        if c == 'M':
            pos = start = point(rel)
            cur = [pos]
            contours.append(cur)
            cmd = 'l' if rel else 'L'
        elif c == 'L':
            pos = point(rel)
            cur.append(pos)
        elif c == 'H':
            x = num()
            pos = (pos[0] + x if rel else x, pos[1])
            cur.append(pos)
        elif c == 'V':
            y = num()
            pos = (pos[0], pos[1] + y if rel else y)
            cur.append(pos)
        elif c == 'C':
            c1, c2 = point(rel), point(rel)
            pos = point(rel)
            cur.append(('C', c1, c2, pos))
        else:
            raise ValueError(cmd)
    return contours


# The roundel.svg: its one path, under transform matrix(1.3333333 0 0 1.3333333 0 0) on a
# 75.590553 square. Kept here so that the face can be rebuilt without the file.
ROUNDEL = (
    'm 27.543,56.488 5.723,-15.675 h 7.777 c 0.746,0 1.453,-0.25 2.113,-0.747 0.664,-0.539 1.102,-1.14 '
    '1.309,-1.804 l 6.219,-17.043 c 0.5,-1.41 0.394,-2.614 -0.309,-3.61 -0.664,-0.992 -1.723,-1.492 '
    '-3.176,-1.492 H 36.254 L 21.82,55.742 C 18.711,55.035 15.828,53.832 13.176,52.133 10.563,50.434 '
    '8.281,48.379 6.332,45.977 4.426,43.57 2.934,40.875 1.855,37.891 0.777,34.902 0.238,31.75 '
    '0.238,28.434 c 0,-3.235 0.52,-6.301 1.555,-9.207 1.035,-2.903 2.469,-5.536 4.293,-7.899 '
    '1.824,-2.363 4,-4.394 6.531,-6.094 2.528,-1.742 5.266,-3.05 8.211,-3.921 L 6.52,40.813 h 5.785 '
    'L 20.02,19.727 h 4.414 l -7.586,21.086 h 5.906 l 7.215,-19.594 c 0.457,-1.41 0.312,-2.614 '
    '-0.434,-3.61 -0.703,-0.992 -1.762,-1.492 -3.172,-1.492 H 21.324 L 27.047,0.32 h 1.246 c 3.895,0 '
    '7.547,0.746 10.945,2.239 3.403,1.449 6.367,3.461 8.895,6.031 2.57,2.531 4.582,5.515 6.035,8.957 '
    '1.492,3.402 2.238,7.031 2.238,10.887 0,3.855 -0.746,7.507 -2.238,10.949 -1.453,3.398 -3.465,6.363 '
    '-6.035,8.894 -2.528,2.528 -5.492,4.52 -8.895,5.973 -3.398,1.492 -7.05,2.238 -10.945,2.238 z '
    'M 39.176,37.082 h -4.664 l 6.343,-17.355 h 4.481 z')


def roundel(f, box):
    x0, y0, x1, y1 = box
    d = max(x1 - x0, y1 - y0)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    k = d / 56.693                                # the disc fills 0..56.693 of the path
    ox, oy = cx - d / 2, cy - d / 2

    def p(q):
        return '%s %s' % (n((ox + q[0] * k) * K), n((oy + q[1] * k) * K))
    cmds = []
    for c in svg_contours(ROUNDEL):
        cmds.append('M ' + p(c[0]))
        for seg in c[1:]:
            if seg[0] == 'C':
                cmds.append('C %s %s %s' % (p(seg[1]), p(seg[2]), p(seg[3])))
            else:
                cmds.append('L ' + p(seg))
    uni = ' uniform %s %s' % (n(cx * K), n(cy * K))
    row, first = [], True
    for c in cmds + [None]:
        if c is None or len(' '.join(row + [c]).split()) > 50:
            f.add(('path #e6e4e5 texture brushed 90 8 3 3%s ' % uni if first else 'path+ ') + ' '.join(row))
            first, row = False, []
        if c:
            row.append(c)


TITLE_SILVER = 216     # one plain light silver, the average of the picture's lettering


def title(f, box):
    """all the letters in one path and one flat color"""
    x0, y0, x1, y1 = box
    a, b, c, d, _ = jost.extent(FONTS['regular'][0], TITLE)
    size = (x1 - x0) / (c - a)
    font = jost.instance(FONTS['regular'][0])
    cmap, hmtx = font.getBestCmap(), font['hmtx']
    base = y0 + d * size                        # the tallest letter's top is the box's top
    x, contours = x0 - a * size, []
    for ch in TITLE:
        for shape in outlined_at(cmap[ord(ch)], FONTS['regular'][0]):
            def put(q, x=x):
                return (x + q[0] * size, base - q[1] * size)
            contours.append([put(q) if len(q) == 2 else (*put(q[:2]), put(q[2])) for q in shape])
        x += hmtx[cmap[ord(ch)]][0] * size
    f.path(gray(TITLE_SILVER), contours)


# ---- the round button ---------------------------------------------------

CENTER = (558.75, 1097.0)
ANCHOR = CENTER      # the middle of the button at rest, which its pictures scale about
# The four arrows' touch boxes are squares that overlap in the middle and reach over the whole
# button; a press counts for the arrow whose square's middle is nearest, which splits the button
# along its diagonals (the page chooses so among the boxes that hold the point).
REACH_OUT, REACH_IN = 134, -76


def arrow_box(deg):
    cx, cy = CENTER
    return {0: (cx - 105, cy - REACH_OUT, 210, REACH_OUT - REACH_IN),
            90: (cx + REACH_IN, cy - 105, REACH_OUT - REACH_IN, 210),
            180: (cx - 105, cy + REACH_IN, 210, REACH_OUT - REACH_IN),
            270: (cx - REACH_OUT, cy - 105, REACH_OUT - REACH_IN, 210)}[deg]


DPAD = {2: (0, arrow_box(0)), 8: (90, arrow_box(90)), 12: (180, arrow_box(180)), 7: (270, arrow_box(270))}


def polar(radius, deg):
    a = math.radians(deg)
    return (CENTER[0] + radius * math.sin(a), CENTER[1] - radius * math.cos(a))


def wedge(radius, a0, a1, inner=0):
    steps = max(1, int((a1 - a0) / 9) + 1)
    outer = [polar(radius, a0 + (a1 - a0) * i / steps) for i in range(steps + 1)]
    if not inner:
        return [CENTER] + outer
    return outer + [polar(inner, a1 - (a1 - a0) * i / steps) for i in range(steps + 1)]


def disc(f, radius, color, when=None):
    f.ellipse(CENTER[0] - radius, CENTER[1] - radius, 2 * radius, 2 * radius, 'fill ' + color, when,
              ' uniform %s %s' % (n(ANCHOR[0] * K), n((ANCHOR[1] + f.oy) * K)))


def ticks(f, color, deg, when=None, scale=1.0, push=0):
    uni = ' uniform %s %s' % (n(ANCHOR[0] * K), n((ANCHOR[1] + f.oy) * K))
    a, b = polar(77 * scale, deg), polar(96 * scale, deg)
    dx, dy = push * math.sin(math.radians(deg)), -push * math.cos(math.radians(deg))
    f.line(a[0] + dx, a[1] + dy, b[0] + dx, b[1] + dy, 2.6, color, when, uni)


def dpad(f, m):
    global CENTER
    uni = ' uniform %s %s' % (n(CENTER[0] * K), n((CENTER[1] + f.oy) * K))
    disc(f, 134, '#242424')
    disc(f, 132, '#050505')
    disc(f, 123, '#2f2f2f')
    for i, color in enumerate(m['dpad_lip']):
        f.path(color, [wedge(122.5, i * 5 - 3, i * 5 + 3, 116)], None, uni)
    disc(f, 116.5, '#141414')
    for i, color in enumerate(m['dpad']):
        f.path(color, [wedge(115, i * 5 - 2.8, i * 5 + 3.2)], None, uni)
    for code, (deg, _) in DPAD.items():
        ticks(f, m['ticks'][0], deg, (code, 0))
    # Pressed: the whole button, stiff, moves PUSH towards the arm that is pressed and tilts a little
    # (darker on that side, lighter on the other). The dark gap is drawn again at rest and the button
    # on top of it, so the gap narrows on the pressed side and widens on the other. Every arm's art
    # covers the whole button; the page draws the arm pressed last over the others.
    for code, (deg, _) in DPAD.items():
        when = (code, 1)
        disc(f, 132, '#050505', when)
        rest = CENTER
        a = math.radians(deg)
        CENTER = (rest[0] + PUSH * math.sin(a), rest[1] - PUSH * math.cos(a))
        try:
            disc(f, 123, '#2f2f2f', when)
            for i, color in enumerate(m['dpad_lip']):
                f.path(color, [wedge(122.5, i * 5 - 3, i * 5 + 3, 116)], when, uni)
            disc(f, 116.5, '#141414', when)
            for i, color in enumerate(m['dpad']):
                f.path(color, [wedge(115, i * 5 - 2.8, i * 5 + 3.2)], when, uni)
            for _, (other, _) in DPAD.items():
                ticks(f, m['ticks'][0], other, when)
            for t, shade in TILT:
                half = math.degrees(math.acos(abs(t) / 115))
                aim = deg if t > 0 else deg + 180
                steps = 12
                arc = [polar(115, aim - half + 2 * half * j / steps) for j in range(steps + 1)]
                f.path(shade, [arc], when, uni)
        finally:
            CENTER = rest


PUSH = 5      # how far the button moves when pressed, design units
# the tilt: slices of the button beyond a chord at this distance from its middle (towards the
# pressed side when positive, the far side when negative), each with a veil of light or shade
TILT = [(t, '#00000008') for t in range(100, 0, -12)]


# ---- keys ---------------------------------------------------------------

def well(f, key, colors):
    x, y, w, h = key['well']
    f.rect(x, y, x + w, y + h, 'gradient %s %s' % tuple(colors), 10)
    mid = x + w / 2
    if key['kind'] != legends.METAL:
        f.rect(x + 3.5, y + 5, x + w - 3.5, y + h - 3, 'fill #050505', 9)
        f.rect(mid - 11, y + 1, mid + 11, y + 10, 'fill #1c1c1c', 4)
    if key['kind'] == legends.METAL:
        # the holders in the gap above the key: two on a wide number key, one on the others, and
        # three on Enter (in the middle and halfway to each edge)
        tabs = [(mid - 43, mid - 23), (mid + 23, mid + 43)] if w == 183 else \
            [(mid - 10, mid + 10)] if w == 129 else \
            [(mid + d - 10, mid + d + 10) for d in (-w / 4, 0, w / 4)]
        for a, b in tabs:
            f.rect(a, y + 1, b, y + 10, 'fill ' + HOLDER, 2)


def cap(f, key, m, state):
    """the plastic of one key, up (state 0) or pressed (1)"""
    code = key['code']
    x0, y0, x1, y1 = legends.cap_box(key)
    split = legends.split_of(key)
    top1, top2 = m['top']
    front1, front2 = m['front']
    side = mix(m['side_l'], m['side_r'], 0.5)
    edge = m['edge_top']
    inset = 1.8
    if key.get('face') in ('orange', 'blue', 'dark'):
        side, inset = scaled(front1, 1.04), 0
    when = (code, state)
    r = 8 if key['kind'] == legends.BIG else 7
    if state:
        t = legends.TRAVEL[key['kind']]
        y1 += t                        # the renderer lifts the art by t: the base stays put
        top1, top2 = scaled(top1, 0.94), scaled(top2, 0.94)
        front1, front2 = scaled(front1, 1.11), scaled(front2, 1.11)
        side = scaled(side, 1.03)
    f.rect(x0, y0, x1, y1, 'gradient %s %s' % (side, scaled(side, 0.86)), r, when)
    f.rect(x0 + 1.8, split - 8, x1 - 1.8, y1 - 1.2, 'gradient %s %s' % (front1, front2), r - 2, when)
    f.rect(x0 + 0.6, y0, x1 - 0.6, y0 + 9, 'fill ' + edge, r - 1, when)
    f.rect(x0 + inset, y0 + 2, x1 - inset, split, 'gradient %s %s' % (top1, top2), r - 2, when)


def outlined_at(glyph, weight):
    """one glyph's contours in font units, y up, curves as (cx, cy, end)"""
    pen = RecordingPen()
    jost.instance(weight).getGlyphSet()[glyph].draw(pen)
    contours = []
    for op, args in pen.value:
        if op == 'moveTo':
            contours.append([args[0]])
        elif op == 'lineTo':
            contours[-1].append(args[0])
        elif op == 'qCurveTo':
            for i, c in enumerate(args[:-1]):
                end = args[-1] if i == len(args) - 2 else ((c[0] + args[i + 1][0]) / 2,
                                                        (c[1] + args[i + 1][1]) / 2)
                contours[-1].append((c[0], c[1], end))
    return contours


def outlined(text, box, weight):
    """the text's Jost outlines at any weight, fitted to the ink box, as shapes"""
    font = jost.instance(weight)
    cmap, hmtx = font.getBestCmap(), font['hmtx']
    x, contours = 0, []
    for ch in text:
        for shape in outlined_at(cmap[ord(ch)], weight):
            def put(q, x=x):
                return (x + q[0], -q[1])
            contours.append([put(q) if len(q) == 2 else (*put(q[:2]), put(q[2])) for q in shape])
        x += hmtx[cmap[ord(ch)]][0]
    return S.fit([('path', 'ink', contours)], *box[:4])


def lettering(f, key, m, state):
    code = key['code']
    travel = legends.TRAVEL[key['kind']] if state else 0
    groups = []
    for zone in ('top', 'blue', 'orange'):
        for leg, found in zip(key[zone], m['legends'][zone]):
            groups.append((zone, leg, found))
    for zone, leg, found in groups:
        kind, value = leg[0], leg[1]
        color = found['ink']
        front = zone != 'top'
        bg = m['front'][0] if front else m['top'][0]
        box = found['box']
        if state and not front:
            bg = scaled(bg, 0.94)
        if kind == 's' and value in TEXT_OF:
            kind, value = 't', TEXT_OF[value]
        if kind == 't' and value in OUTLINED:
            f.symbol(outlined(value, box, OUTLINED[value]), color, bg, (code, state))
        elif kind == 't':
            weight = weight_of(key, zone, value)
            if state and front:
                height = box[3] - box[1]
                f.text(value, box, color, weight, (code, state), (height + travel / 2) / height, travel / 4)
            else:
                f.text(value, box, color, weight, (code, state))
        else:
            dx, dy = S.OFFSET.get((value, code), (0, 0))
            shapes = S.moved(S.SYMBOLS[value], dx, dy)
            if state and front:
                a, b, c, d = S.box_of(shapes)
                k = (d - b + travel / 2) / (d - b)
                shapes = S.mapped(shapes, lambda x: x, lambda y: b + (y - b) * k)
            f.symbol(shapes, color, bg, (code, state))


def weight_of(key, zone, text):
    if key['kind'] != legends.METAL:
        return 'regular' if zone == 'top' else 'medium'
    if zone == 'blue':
        return 'medium' if text in ('{', '}', '[', ']') else 'bold'
    if zone == 'orange':
        return 'medium'
    return 'medium'


# ---- the keys -----------------------------------------------------------

def keyboard(f, m, plain, offset=lambda key: (0, 0), lift=0):
    """the round button and every key; 'offset' moves a key from where the portrait has it, 'lift'
    moves the round button up"""
    head = len(f.lines)
    f.set_group('buttons')
    f.oy = -lift
    dpad(f, m)
    f.oy = 0
    hits = {}

    def wide(key, margin=8):
        x, y, w, h = key['well']
        dx, dy = offset(key)
        return ((x + dx) * K - margin, (y + dy) * K - margin, (x + dx + w) * K + margin,
                (y + dy + h) * K + margin)
    f.near = {key['code']: [wide(other) for other in legends.KEYS if other is not key]
              for key in legends.KEYS}
    for key in legends.KEYS:
        mk = m[str(key['code'])]
        f.set_group('none' if key['kind'] == legends.METAL else 'buttons')
        f.ox, f.oy = offset(key)
        well(f, key, mk['well'])
        for state in (0, 1):
            cap(f, key, mk, state)
            if not plain:
                lettering(f, key, mk, state)
        x, y, w, h = key['well']
        hits[key['code']] = ((x + f.ox, y + f.oy, w, h), -legends.TRAVEL[key['kind']])
        f.ox = f.oy = 0
    for code, (deg, box) in DPAD.items():
        hits[code] = ((box[0], box[1] - lift, box[2], box[3]), 0)
    # the keys go before their art; each cover holds all of its key's art, moved by the travel
    lines = []
    for code in sorted(hits):
        (x, y, w, h), travel = hits[code]
        if f.groups:
            lines.append('compact-group ' + ('none' if code in METAL_CODES else 'buttons'))
        t = travel * K
        rx0, ry0, rx1, ry1 = f.reach[code]
        if code in DPAD:                # only its art: the touch boxes reach beyond the button
            x0, y0, x1, y1 = math.floor(rx0), math.floor(ry0), math.ceil(rx1), math.ceil(ry1)
        else:
            x0 = math.floor(min(x * K, rx0)) - 1
            y0 = math.floor(min(y * K, ry0 + min(t, 0))) - 1
            x1 = math.ceil(max((x + w) * K, rx1)) + 1
            y1 = math.ceil(max((y + h) * K, ry1 + max(t, 0))) + 1
        lines.append('key %d %s cover %d %d %d %d travel %s' % (
            code, ' '.join(str(round(v * K)) for v in (x, y, w, h)), x0, y0, x1 - x0, y1 - y0, n(round(t))))
    f.lines[head:head] = lines
    f.set_group('none')


# ---- the landscape ------------------------------------------------------

# the black part as in the portrait on the left, the metal part to its right
SPLIT_X, LAND_W, LAND_H = 1118, 2236, 1290
ROW_TOP, ROW_PITCH = 89, 168       # the metal keys' rows, spread over the plate's height


METAL_CODES = {key['code'] for key in legends.KEYS if key['kind'] == legends.METAL}
BLACK_LIFT = 22       # the black keys move up, for a margin under them


def land_offset(key):
    if key['kind'] != legends.METAL:
        return (0, -BLACK_LIFT)
    y = key['well'][1]
    return (SPLIT_X, ROW_TOP + legends.ROW.index(y) * ROW_PITCH - y)


def corner(cx, cy, rx, ry, a0, a1, steps=12):
    """points on a quarter ellipse, angles clockwise from the top"""
    return [(cx + rx * math.sin(math.radians(a0 + (a1 - a0) * i / steps)),
             cy - ry * math.cos(math.radians(a0 + (a1 - a0) * i / steps))) for i in range(steps + 1)]


def black_case(f, m):
    # the corners are the picture's, as the quarter circles they are: read off it row by row they are uneven
    top = corner(64, 64, 64, 64, 0, -90, 24)

    def inside(d):
        turn = corner(64, 64, 64 - d, 64 - d, 0, -90, 24)
        return turn + [(x, LAND_H - y) for x, y in reversed(turn)] + [(SPLIT_X, LAND_H - d), (SPLIT_X, d)]
    f.path('#585858', [inside(0)])
    f.path('#424242', [inside(1.5)])
    f.path('#2d2d2d', [[(x + 1.5, y + 1.5) for x, y in reversed(top) if y <= 18]
                       + [(SPLIT_X, 1.5), (SPLIT_X, 24), (20, 24)]])
    # no rim on the right: the panels run on under the metal, which cuts them off straight
    past = SPLIT_X + 60
    f.rect(19.5, 19.5, past, LAND_H - 19.5, 'fill #343434', 48)
    f.rect(26, 26, past, LAND_H - 26, 'fill #0f0f0f', 42)
    f.rect(28, 28, past, LAND_H - 28, 'fill #1e1e1e', 40)
    bottom = LAND_H - 28
    f.oy = -BLACK_LIFT
    f.rect(28, 941, past, bottom + BLACK_LIFT, 'fill ' + PANEL, 14)
    f.rect(28, 939.5, SPLIT_X, 941.5, 'fill #0b0b0b')
    f.oy = 0


def black_compact(f):
    """The black part as the Compact view shows it: it ends under its keys, as far below them as they
    are below the screen, while the metal part goes on to its last row. Drawn off the face, in its
    own group, and moved into place by the Compact view."""
    past, bottom = SPLIT_X + 60, BLACK_BOTTOM / K
    f.oy = COPY_OFFSET
    f.rect(19.5, 19.5, past, bottom, 'fill #343434', 0)
    f.rect(26, 26, past, bottom - 6.5, 'fill #0f0f0f', 0)
    f.rect(28, 28, past, bottom - 8.5, 'fill #1e1e1e', 0)
    top = 941 - BLACK_LIFT - BUTTON_MOVE / K
    f.rect(28, top, past, bottom - 8.5, 'fill ' + PANEL)
    f.rect(28, top - 1.5, SPLIT_X, top + .5, 'fill #0b0b0b')
    f.oy = 0


FAR_STEPS = 36                       # straight pieces of a far corner: so many that none is seen


def metal_case(f, m):
    rx, ry = 180, 210                    # the corners at the far end
    w, h = LAND_W, LAND_H

    def outline(d, x_left=SPLIT_X):
        return ([(x_left, d)] + corner(w - rx, ry, rx - d, ry - d, 0, 90, FAR_STEPS)
                + corner(w - rx, h - ry, rx - d, ry - d, 90, 180, FAR_STEPS) + [(x_left, h - d)])
    f.path('#a8a8a8', [outline(0)])
    # the chrome rim, lit from above: a dull inner part and a bright outer one
    outer, mid, inner = outline(0.3), outline(19), outline(26)
    top, end, under = ('#e6e6e6', '#909090'), ('#dedede', '#828282'), ('#bcbcbc', '#6c6c6c')
    for i in range(len(outer) - 1):
        # the light turns gradually round the two corners
        t = min(1, max(0, (i - 1) / FAR_STEPS))
        u = min(1, max(0, (i - 2 - FAR_STEPS) / FAR_STEPS))
        bright, dull = [mix(mix(top[k], end[k], t), under[k], u) for k in (0, 1)]
        for a, b, color in ((outer, mid, bright), (mid, inner, dull)):
            (px, py), (qx, qy) = a[i], a[i + 1]
            length = math.hypot(qx - px, qy - py) or 1
            tx, ty = (qx - px) / length * 0.7, (qy - py) / length * 0.7
            f.path(color, [[a[i], (qx + tx, qy + ty), (b[i + 1][0] + tx, b[i + 1][1] + ty), b[i]]])
    plate = outline(27.5)
    f.path('#8c8c8c', [plate])
    # the portrait plate's light, from its top to below its last keys, over the whole height
    prof = [(y, c) for y, c in m['plate_profile'] if y <= 2070]
    low, high = prof[0][0], prof[-1][0]
    light = [(27 + (y - low) * (h - 54) / (high - low), c) for y, c in prof]
    across(f, plate, light)
    f.path('#171717', [outline(26), outline(29)[::-1]])
    f.rect(SPLIT_X - 2, 0, SPLIT_X + 1.5, h, 'fill #101010')


# The Compact view, in design units. The crop leaves the space the keys have between their rows
# (32 in the portrait, 67 in the landscape) below the last row and 24 at the sides (the landscape's
# case is round at the far corners: a little more would show the page behind it); the portrait loses its top line (the title and the logo) and 84 units of the
# black band under the screen; in the landscape the title and logo go, the screen moves up to the
# first row of metal keys, and the black keys move up under it.
BUTTON_MOVE = 95          # the black keys move up this far in the Compact view
BLACK_BOTTOM = 1201       # where the black part ends there: its keys end at 1250 - 95, plus 46
COPY_OFFSET = 1858        # the Compact copies of the cases wait this far below the face (1920 units)
LAND_COMPACT = ['compact 64 68 2181 1240']
LAND_ACTIONS = ['compact-hide title',            # after the groups have been named
                'compact-hide blackcase',
                'compact-hide metalround',
                'compact-move screen 0 -34',
                'compact-move buttons 0 -%d' % BUTTON_MOVE,
                'compact-move blackbox 0 -1920',
                'compact-move metalsq 0 -1920']
PORT_COMPACT = ['compact 64 114 1027 2186',
                'compact-collapse y 872 84']


def metal_square(f, m):
    """The metal part as the Compact view shows it: the brushed plate square to the edges of the
    face (the case's round far corners and chrome rim are outside the view, and the view's corners
    must not show the page behind them). Drawn off the face, like black_compact."""
    w, h = LAND_W, LAND_H
    plate = [(SPLIT_X, 0), (w, 0), (w, h), (SPLIT_X, h)]
    f.oy = COPY_OFFSET
    f.path('#8c8c8c', [plate])
    prof = [(y, c) for y, c in m['plate_profile'] if y <= 2070]
    low, high = prof[0][0], prof[-1][0]
    across(f, plate, [(27 + (y - low) * (h - 54) / (high - low), c) for y, c in prof])
    f.rect(SPLIT_X - 2, 0, SPLIT_X + 1.5, h, 'fill #101010')
    f.oy = 0


def landscape(m, plain):
    f = Face()
    f.groups = True
    f.head = LAND_COMPACT
    f.set_group('blackcase')
    black_case(f, m)
    f.set_group('metalround')
    metal_case(f, m)
    f.set_group('blackbox')
    black_compact(f)
    f.set_group('metalsq')
    metal_square(f, m)
    f.set_group('screen')
    screen(f)
    f.add('display 99 131 960 720 #232323 #c8d0d8')
    f.add('matrix 320 240')
    f.set_group('title')
    title(f, m['title'])
    roundel(f, m['roundel'])
    keyboard(f, m, plain, land_offset, BLACK_LIFT)
    f.lines += LAND_ACTIONS
    return f


# ---- the portrait -------------------------------------------------------

def middle(colors):
    """the median of colors, channel by channel"""
    return hexc(tuple(sorted(v)[len(v) // 2] for v in zip(*(rgb(c) for c in colors))))


def shifted_enter(m):
    """Enter's shifted legend, which the picture lacks: the sign is set as large as the cap height of
    the neighbor's legend (Eval) allows, with the same ink, centered on Enter's front and on the
    height of that legend's capitals, so that its bottom is close to their baseline"""
    from_key = m['29']['legends']['blue'][0]
    _, y0, _, y1 = from_key['box'][:4]
    a, b, c, d, _ = jost.extent(FONTS['bold'][0], '\u2248')
    height = (y1 - y0) * 0.88
    em = height / (d - b) * 1000
    x, _, w, _ = legends.KEYS[[k['code'] for k in legends.KEYS].index(30)]['well']
    l, _, r, _ = legends.CAP[legends.METAL]
    middle_x = (2 * x + l + w - r) / 2
    half = (c - a) * em / 2000
    mid = (y0 + y1) / 2
    m['30']['legends']['blue'] = [dict(box=[middle_x - half, mid - height / 2, middle_x + half, mid + height / 2,
                                            (c - a) * (d - b)], ink=from_key['ink'])]


def evened(m):
    """the measurements with the picture's uneven light taken out: keys of one family get one set of
    colors and so does each color of lettering. The twelve large keys take the colors of 7, 8 and
    9."""
    shifted_enter(m)
    keys = {}
    for key in legends.KEYS:
        family = 'black' if key['kind'] != legends.METAL else key['face']
        keys.setdefault(family, []).append(str(key['code']))

    def same(codes, name, sources=None):
        sources = sources or codes
        first = m[sources[0]][name]
        if isinstance(first, list):
            value = [middle([m[c][name][i] for c in sources]) for i in range(len(first))]
        else:
            value = middle([m[c][name] for c in sources])
        for c in codes:
            m[c][name] = value
    for family, source in (('black', None), ('white', None), ('num', ['32', '33', '34'])):
        for name in ('top', 'front', 'side_l', 'side_r', 'edge_top', 'well'):
            same(keys[family], name, source)
    metal = keys['white'] + keys['num'] + keys['orange'] + keys['blue'] + keys['dark']
    same(metal, 'well', keys['white'])
    same(keys['orange'] + keys['blue'] + keys['dark'], 'front', keys['white'])

    inks = {}
    for key in legends.KEYS:
        family = 'black' if key['kind'] != legends.METAL else key['face']
        for zone, found in m[str(key['code'])]['legends'].items():
            if zone == 'top':
                group = 'white on dark' if family in ('black', 'dark', 'orange', 'blue') else 'black on light'
            elif zone == 'blue':
                group = 'blue on black keys' if family == 'black' else 'blue on metal keys'
            else:
                group = 'orange'
            inks.setdefault(group, []).extend(found)
    for group, found in inks.items():
        # the large keys' orange is the small keys': the picture darkened it along with their plastic
        light = [x for x in found if rgb(x['ink'])[0] > 200] if group == 'orange' else found
        ink = middle([x['ink'] for x in light])
        for x in found:
            x['ink'] = ink
    return m


def portrait(m, plain):
    f = Face()
    f.head = PORT_COMPACT
    case(f, m)
    screen(f)
    f.add('display 99 131 960 720 #232323 #c8d0d8')
    f.add('matrix 320 240')
    title(f, m['title'])
    roundel(f, m['roundel'])

    keyboard(f, m, plain)
    return f


# ---- files --------------------------------------------------------------

def write_face(path, f, note, width, height):
    head = ['face 1', '# ' + note, '# Generated by faces/tools/gen.py: edit that, not this file.',
            'size %d %d' % (width, height), 'aspect free', 'background #00000000']
    for name, (weight, style) in FONTS.items():
        head.append('font %s "PrimeJost-%s.ttf"' % (name, style))
    head += f.head
    with open(path, 'w', encoding='utf-8', newline='\n') as out:
        out.write(joined('\n'.join(head + f.lines) + '\n'))


def write_fonts(out, chars):
    for name, (weight, style) in FONTS.items():
        font = jost.instance(weight)
        options = subset.Options()
        options.layout_features = []
        options.name_IDs = ['*']
        options.name_languages = ['*']
        options.glyph_names = False
        options.recalc_timestamp = False
        sub = subset.Subsetter(options)
        sub.populate(text=chars)
        import copy
        font = copy.deepcopy(font)
        sub.subset(font)
        names = font['name']
        for rec in list(names.names):
            if rec.nameID in (16, 17, 18, 21, 22, 25) or rec.nameID > 255:
                names.removeNames(nameID=rec.nameID)
        for nid, value in ((1, 'Prime Jost'), (2, style), (3, 'PrimeJost-' + style),
                           (4, 'Prime Jost ' + style), (6, 'PrimeJost-' + style)):
            names.setName(value, nid, 3, 1, 0x409)
            if names.getName(nid, 1, 0, 0):
                names.setName(value, nid, 1, 0, 0)
        font.recalcTimestamp = False
        font.save(os.path.join(out, 'PrimeJost-%s.ttf' % style))


def main():
    measured, jost.SOURCE, out = sys.argv[1:4]
    plain = '--plain' in sys.argv[4:]
    m = evened(json.load(open(measured)))
    os.makedirs(out, exist_ok=True)
    chars = {'H'} | set(TITLE) | set(''.join(TEXT_OF.values()))
    for key in legends.KEYS:
        for zone in ('top', 'blue', 'orange'):
            chars |= set(''.join(leg[1] for leg in key[zone] if leg[0] == 't'))
    write_fonts(out, ''.join(sorted(chars)))
    write_face(os.path.join(out, 'prime.face'), portrait(m, plain),
               'HP Prime, portrait: drawn from measurements of a picture of the calculator.', W, H)
    write_face(os.path.join(out, 'prime-wide.face'), landscape(m, plain),
               'HP Prime, landscape: the black part left, the metal part right.',
               math.ceil(LAND_W * K), math.ceil(LAND_H * K))


if __name__ == '__main__':
    main()
