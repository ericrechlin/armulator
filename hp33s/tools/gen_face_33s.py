#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Write faces/33s.face: the HP 33s's faceplate, our own drawing.

    python3 -B tools/gen_face_33s.py faces

Places and sizes are a photograph's pixels (the calculator's centre line is at x = 345); the face file has two units
to the pixel, from the case's top left corner. The keys lean towards the centre line, and their legends lean with
them: a face cannot turn a text, so every legend is written as the outlines of our fonts (Jost, single-story a),
turned. The legend signs are the 35s generator's; the HP emblem is the Emu48+ 50g face's, moved, scaled and
coloured.

A key is written twice with the same numbers, once for each state: the face moves the pressed one up by the key's
travel, so nothing is stretched, and the two copies cost the page little once compressed."""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..', '..')
for part in ('hp35s', 'hp30b', 'hp10bii'):
    sys.path.insert(0, os.path.join(ROOT, part, 'tools'))
import gen_face as G  # noqa: E402
import gen_face_10b as T  # noqa: E402
import gen_face_35s as S35  # noqa: E402

SCALE = 2
X0, Y0 = 34, 25                                  # the case's top left corner in the photograph
SIZE = (622, 1190)
C = 345                                          # the centre line
GLASS = (119, 160, 451, 154)                     # the 35s's glass shape (388 by 132)
GLASS_RADIUS = 7
TRAVEL = 3                                       # how far a pressed key slides up, in pixels
TILT = math.atan(.176)                           # the lean of the outer columns

SILVER, RUBBER, GROOVE = '#c3c2c0', '#5b5a5c', '#232326'
TITLE, INK, TEAL, PURPLE, WHITE = '#37312c', '#3b3632', '#2c6472', '#573b84', S35.WHITE

_fonts = {}


def font(weight):
    from fontTools.ttLib import TTFont
    weight = weight.capitalize()
    if weight not in _fonts:
        f = TTFont(os.path.join(ROOT, 'hp30b', 'faces', 'PrimeJost-%s.ttf' % weight))
        _fonts[weight] = (f.getGlyphSet(), f.getBestCmap(), f['head'].unitsPerEm, f['OS/2'].sCapHeight)
    return _fonts[weight]


class Turned(G.Face):
    """A face whose drawing calls can be turned about a point: everything becomes paths and lines."""

    def __init__(self):
        super().__init__(SCALE)
        self.turn = None                         # (angle, x, y)
        self.coarse = False
        self.seen = None                         # collects the drawn points of a legend

    def at(self, x, y):
        if self.turn:
            a, cx, cy = self.turn
            x, y = cx + (x - cx) * math.cos(a) - (y - cy) * math.sin(a), cy + (x - cx) * math.sin(a) + (y - cy) * math.cos(a)
        if self.seen is not None:
            self.seen.append((x, y))
        return x - X0, y - Y0

    def n(self, value):
        if self.coarse:                                            # letters: whole pixels
            return '%d' % (self.scale * round(value))
        return '%d' % round(value * self.scale)                    # whole file units: half a pixel

    def path(self, color, commands):
        out = []
        for c, *v in commands:
            points = [self.at(v[i], v[i + 1]) for i in range(0, len(v), 2)]
            out.append((c, *[n for p in points for n in p]))
        super().path(color, out)

    def line(self, x1, y1, x2, y2, width, color):
        (x1, y1), (x2, y2) = self.at(x1, y1), self.at(x2, y2)
        super().line(x1, y1, x2, y2, width, color)

    def rect(self, x, y, w, h, radius=0, paint='', clauses=''):
        if paint.startswith('fill '):
            r = min(radius, w / 2, h / 2)
            if r > .6:
                self.shape(paint[5:], [(x, y, r), (x + w, y, r), (x + w, y + h, r), (x, y + h, r)])
            else:
                self.polygon(paint[5:], (x, y), (x + w, y), (x + w, y + h), (x, y + h))
        else:                                     # a gradient stays a rect: only unturned
            assert not self.turn
            super().rect(x - X0, y - Y0, w, h, radius, paint, clauses)

    def ellipse(self, cx, cy, rx, ry, color):
        k = .5523
        self.path(color, [('M', cx + rx, cy), ('C', cx + rx, cy + ry * k, cx + rx * k, cy + ry, cx, cy + ry),
                          ('C', cx - rx * k, cy + ry, cx - rx, cy + ry * k, cx - rx, cy),
                          ('C', cx - rx, cy - ry * k, cx - rx * k, cy - ry, cx, cy - ry),
                          ('C', cx + rx * k, cy - ry, cx + rx, cy - ry * k, cx + rx, cy)])

    def shape(self, color, corners, clauses=''):
        """a filled outline from (x, y, radius) corners, each turned by one curve; edges straight"""
        out = []
        for i, (x, y, r) in enumerate(corners):
            ends = []
            for ox, oy, _ in (corners[i - 1], corners[(i + 1) % len(corners)]):
                length = math.hypot(ox - x, oy - y)
                k = min(r, length / 2) / length
                ends.append((x + (ox - x) * k, y + (oy - y) * k))
            out.append(('M' if not i else 'L', *ends[0]))
            out.append(('Q', x, y, *ends[1]))
        out.append(('L', *out[0][1:]))
        self.coarse = True
        self.path(color + clauses, out)
        self.coarse = False

    def text(self, x, y, size, color, value, weight='medium', align='center'):
        if not self.turn:                        # upright: the face's own text, in the same font
            x, y = self.at(x, y)
            G.Face.text(self, x, y, size, color, value, weight, align)
            if self.seen is not None:
                glyphs, names, upm, cap = font(weight)
                w = sum(glyphs[names[ord(c)]].width for c in value) * size / upm
                left = x + X0 - {'center': w / 2, 'left': 0, 'right': w}[align]
                self.seen += [(left, y + Y0 - cap * size / upm / 2), (left + w, y + Y0 + cap * size / upm / 2)]
            return
        from fontTools.pens.basePen import decomposeQuadraticSegment
        from fontTools.pens.recordingPen import RecordingPen
        glyphs, names, upm, cap = font(weight)
        k = size / upm
        width = sum(glyphs[names[ord(c)]].width for c in value) * k
        x -= {'center': width / 2, 'left': 0, 'right': width}[align]
        base = y + cap * k / 2
        for c in value:
            pen = RecordingPen()
            glyphs[names[ord(c)]].draw(pen)
            out = []

            def p(point):
                return x + point[0] * k, base - point[1] * k
            for op, points in pen.value:
                if op in ('moveTo', 'lineTo'):
                    out.append(('M' if op == 'moveTo' else 'L', *p(points[0])))
                elif op == 'qCurveTo':
                    for control, end in decomposeQuadraticSegment(points):
                        out.append(('Q', *p(control), *p(end)))
                elif op == 'curveTo':
                    out.append(('C', *p(points[0]), *p(points[1]), *p(points[2])))
            if out:
                # to the pixel: coordinates that repeat compress much better, and the letters look the same
                self.coarse = True
                self.path(color, fewer(out, .7))
                self.coarse = False
            x += glyphs[names[ord(c)]].width * k


def fewer(commands, tolerance):
    """the same outline with fewer curves: neighbouring quadratics that one can stand for, within `tolerance`
    pixels, are written as that one"""
    def point(a, c, b, t):
        return tuple((1 - t) ** 2 * a[i] + 2 * t * (1 - t) * c[i] + t * t * b[i] for i in (0, 1))

    def join(start, run):
        """one quadratic for the run of (control, end), if it stays close: its ends' tangents meet at its control"""
        end = run[-1][1]
        d1 = (run[0][0][0] - start[0], run[0][0][1] - start[1])
        d2 = (run[-1][0][0] - end[0], run[-1][0][1] - end[1])
        det = d1[0] * -d2[1] + d2[0] * d1[1]
        if abs(det) < 1e-6:
            return None
        t = ((end[0] - start[0]) * -d2[1] + d2[0] * (end[1] - start[1])) / det
        if t <= 0:
            return None
        control = (start[0] + t * d1[0], start[1] + t * d1[1])
        curve = [point(start, control, end, i / 40) for i in range(41)]
        a = start
        for c, b in run:
            for i in (1, 2, 3, 4):
                p = point(a, c, b, i / 4)
                if min(math.dist(p, q) for q in curve) > tolerance:
                    return None
            a = b
        return control, end

    out, i, last = [], 0, None
    while i < len(commands):
        c, *v = commands[i]
        if c != 'Q':
            out.append(commands[i])
            last = tuple(v[-2:])
            i += 1
            continue
        run, best, j = [], None, i
        while j < len(commands) and commands[j][0] == 'Q' and len(run) < 8:
            run.append((tuple(commands[j][1:3]), tuple(commands[j][3:5])))
            found = join(last, run) if len(run) > 1 else (run[0][0], run[0][1])
            if found is None:
                break
            best, j = found, j + 1
        out.append(('Q', *best[0], *best[1]))
        last = best[1]
        i = j
    return out


# every legend drawn: (markup, its four corners in the photograph's pixels, the key it is on or None), for the test
LEGENDS = []


def say(f, cx, cy, size, color, markup, bg, weight='Medium', angle=0.0, fit=None, key=None):
    f.turn = (angle, cx, cy) if angle else None
    run = S35.Run(f, size, color, bg, weight)
    f.seen = []
    run.draw(cx, cy, markup, fit)
    ca, sa = math.cos(-angle), math.sin(-angle)
    local = [((x - cx) * ca - (y - cy) * sa, (x - cx) * sa + (y - cy) * ca) for x, y in f.seen]
    f.seen = None
    xs, ys = [p[0] for p in local], [p[1] for p in local]
    ca, sa = math.cos(angle), math.sin(angle)
    LEGENDS.append((markup, [(cx + x * ca - y * sa, cy + x * sa + y * ca) for x, y in
                             ((min(xs), min(ys)), (max(xs), min(ys)), (max(xs), max(ys)), (min(xs), max(ys)))], key))
    f.turn = None


def smooth(points):
    """a closed curve guided by the points: a quadratic through the middle of each side"""
    def mid(a, b):
        return (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    out = [('M', *mid(points[-1], points[0]))]
    for i, p in enumerate(points):
        out.append(('Q', *p, *mid(p, points[(i + 1) % len(points)])))
    return out


def mirrored(left):
    return left + [(2 * C - x, y) for x, y in reversed(left)]


# ---- the case ------------------------------------------------------------------------------------------------

def case(f):
    # the gray rubber, plain: its outline down the left side, mirrored
    rubber = [(100, 40), (58, 52), (50, 70), (46, 130), (40, 260), (35, 420), (34, 600), (38, 720), (46, 900),
              (56, 1090), (62, 1178), (72, 1196), (120, 1200), (230, 1207), (C, 1210)]
    f.path(RUBBER, smooth(mirrored(rubber[:-1])))
    # the silver face: a bright curved top, its sides drawn in, a curved foot
    face = [(73, 52), (71, 120), (73, 230), (77, 310), (85, 420), (91, 500), (86, 640), (84, 780), (88, 920),
            (93, 1050), (101, 1186), (112, 1194), (220, 1208)]
    top = [(C, 24), (200, 30), (92, 46)]
    outline = top + face + [(C, 1213)] + [(2 * C - x, y) for x, y in reversed(face)] + [(2 * C - x, y) for x, y in reversed(top[1:])]
    f.path('#8e8d8c texture sheen 4 1 11 signed 90', smooth([(x + (x - C) * .006, y) for x, y in outline]))
    f.path(SILVER + ' texture sheen 7 1 7 signed 120', smooth(outline))
    # around the screen the metal is brushed, up and down, faintly
    f.path(SILVER + ' texture brushed 90 5 2 33', smooth(
        [(C, 40), (150, 46), (84, 62), (80, 150), (83, 300), (86, 368), (200, 392), (C, 406), (490, 392), (604, 368),
         (607, 300), (610, 150), (606, 62), (540, 46)]))
    # the light along the rounded top
    for y, a in ((0, 'd0'), (3, '90'), (6, '48')):
        f.path('#ffffff' + a, smooth([(C, 27 + y), (200, 33 + y), (90, 50 + y), (90, 54 + y), (200, 38 + y),
                                      (C, 32 + y), (490, 38 + y), (600, 54 + y), (600, 50 + y), (490, 33 + y)]))


def title(f):
    say(f, 141, 94, 34, TITLE, 'hp', SILVER, 'Bold', fit=42)
    say(f, 186, 94, 34, TITLE, '33s', SILVER, 'Regular', fit=40)
    say(f, 231, 121, 27, TITLE, 'scientific calculator', SILVER, 'Regular', fit=227)
    # the emblem: the blue disc on a silver plate
    ex, ey = 484.5 - X0, 79 - Y0
    colors = {'#121215': '#6e7076', '#535355': '#e8e9ec', '#252527': '#8b8d93', '#f3f0ed': '#bfc1c6', '#a6a5a7': '#8f9299',
              '#f5f3f1': '#f4f6fb', '#77777a': '#16245c', '#262628': '#2c4390'}
    G.emblem(f, ex, ey, 86, 86 * 98 / 155, colors)
    # the emblem's shadow and light copies of the disc cannot be told apart at this size: left out, the page is smaller
    kept, drop = [], False
    for line in f.lines:
        if not line.startswith('path+'):
            drop = line.startswith(tuple('path %s ' % colors[c] for c in ('#77777a', '#f5f3f1')))
        if not drop:
            kept.append(line)
    f.lines[:] = kept


def screen(f):
    for grow, a in ((7, '0c'), (5, '12'), (3, '1a'), (1.5, '24')):     # a soft shadow round the window's frame
        f.fill(105 - grow, 148 - grow * .6, 478 + 2 * grow, 180 + 1.6 * grow, '#000000' + a, 17 + grow)
    f.shade(105, 148, 478, 180, '#3f3b39', '#6a6664', 17)
    f.shade(108, 151, 472, 174, '#575250', '#4a4644', 14)
    gx, gy, gw, gh = GLASS
    f.fill(gx - 1.5, gy - 1.5, gw + 3, gh + 3, '#2a2b26', GLASS_RADIUS + 1.5)
    f.fill(gx, gy, gw, gh, S35.PAPER, GLASS_RADIUS)
    f.line(120, 328.8, 568, 328.8, 1.4, '#ffffffb0')                 # the light on the frame's lower lip


# ---- the keys ------------------------------------------------------------------------------------------------

# the rows' tops (at the outer corner of the first column) and whether they are the taller, lower ones
ROWS = ((532.5, False), (605, False), (677, False), (748, False), (821, True), (904, True), (987, True), (1070, True))
DOWN = 4                                        # keys 4 to 43 are the grid, five to a row


def key_corners(row, col):
    """the outline of a grid key: (x, y, radius) from its top left, clockwise"""
    y, tall = ROWS[row]
    if col == 2:
        side, low = (47, 41) if tall else (40, 37)
        top = y + 34
        return [(297.5, top, 8), (C, top + 6.5, 12), (392.5, top, 8), (388, top + side, 9), (C, top + side + 12, 7),
                (302, top + side, 9)]
    h = 51.5 if tall else 38.5
    if col in (0, 3 + 1):
        points = [(109.5, y, 10), (184.5, y + 12.5, 9), (190.5, y + h + 12.5, 10), (116.5, y + h, 9)]
    else:
        drop = 1 if tall else 0
        points = [(203.5, y + 16.5, 10), (278.5, y + 29 + drop, 9), (285, y + 16.5 + h + 13 + drop, 10),
                  (210.5, y + 16.5 + h, 9)]
    if col >= 3:
        points = [(2 * C - x, py, r) for x, py, r in (points[1], points[0], points[3], points[2])]
    return points


def centre(corners):
    xs, ys = [p[0] for p in corners], [p[1] for p in corners]
    return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2


def grown(corners, by, dy=0.0):
    cx, cy = centre(corners)
    w = max(p[0] for p in corners) - min(p[0] for p in corners)
    h = max(p[1] for p in corners) - min(p[1] for p in corners)
    return [(cx + (x - cx) * (1 + 2 * by / w), cy + (y - cy) * (1 + 2 * by / h) + dy, r + by) for x, y, r in corners]


def lean(x):
    return TILT if x < 290 else -TILT if x > 400 else 0.0


def hot(f, code, corners, travel=TRAVEL):
    xs, ys = [p[0] for p in corners], [p[1] for p in corners]
    x, y, w, h = min(xs) - X0, min(ys) - Y0, max(xs) - min(xs), max(ys) - min(ys)
    return 'key %d %s cover %s travel %s' % (code, G.Face.box(f, x, y, w, h),
                                             G.Face.box(f, x - 8, y - 10 - travel, w + 16, h + 20 + travel),
                                             f.n(-travel))


def twice(f, code, draw):
    for state in (0, 1):
        f.when = 'when key %d %d ' % (code, state)
        draw()
    f.when = ''


def grid_key(f, code, key):
    row, col = divmod(code - DOWN, 5)
    corners = key_corners(row, col)
    cx, cy = centre(corners)
    digit = key['primary'] in tuple('0123456789') + ('.', 'C', '+', '-', '*', '/', 'ENTER', '{<-}', 'R/S', 'yellow', 'blue')
    body, top, light = ('#232a36', '#333c4a', '#6d7787') if digit else ('#2c3038', '#444a53', '#7c838e')
    # the recess it sits in, and the plate's light below it
    rim = grown(corners, 3.4)
    f.shape(GROOVE, rim)
    for p, q in ((rim[3], rim[4]), (rim[4], rim[5])) if col == 2 else ((rim[3], rim[2]),):
        f.line(p[0] + (q[0] - p[0]) * .08, p[1] + (q[1] - p[1]) * .08 + 1, q[0] - (q[0] - p[0]) * .08,
               q[1] - (q[1] - p[1]) * .08 + 1, 1.8, '#ffffffa0')

    def draw():
        f.shape(body, corners)
        face = [(x + (cx - x) * .085, y + (cy - y) * .06 - 2.2, max(3, r - 2)) for x, y, r in corners]
        f.shape(top + ' texture sheen 6 1 19 signed 110', face)
        a, b = face[0], face[1]
        for p, q in ((a, face[1]),) if col != 2 else ((a, b), (b, face[2])):
            f.line(p[0] + (q[0] - p[0]) * .12, p[1] + (q[1] - p[1]) * .12 + .9, p[0] + (q[0] - p[0]) * .88,
                   p[1] + (q[1] - p[1]) * .88 + .9, 1.6, light)
        legend(f, key, corners, cx, cy - 1.5, top)

    twice(f, code, draw)
    return hot(f, code, corners)


def legend(f, key, corners, cx, cy, bg):
    value = key['primary']
    angle = lean(cx)
    code = key['code']
    if value in ('yellow', 'blue'):
        colour = '#2f6474' if value == 'yellow' else '#4c3a72'
        f.turn = (angle, cx, cy)
        f.fill(cx - 24, cy - 17, 48, 34, colour, 3)
        S35.shift_arrow(f, cx, cy + 3, value, 28)
        f.turn = None
    elif value in ('/', '*', '-', '+', '{<-}'):
        f.turn = (angle, cx, cy)
        if value == '{<-}':
            G.legend(f, cx, cy, 34, WHITE, '<-', bg, head=.6)
        else:
            G.legend(f, cx, cy, 33, WHITE, value, bg)
        f.turn = None
    elif value == '+/\u2212':                              # the photograph's minus sits low
        say(f, cx - 7, cy - 7 * math.sin(angle), 24, WHITE, '+/', bg, 'Bold', angle, key=code)
        f.turn = (angle, cx, cy)
        f.line(cx + 6, cy + 7.5, cx + 19, cy + 7.5, 3.6, WHITE)
        f.turn = None
    elif value == '.':
        f.ellipse(cx, cy - 2, 3.6, 3.6, WHITE)
    else:
        size = 31 if value in tuple('0123456789C') else 25 if value == 'R/S' else 21 if value == 'ENTER' else 22
        if value in ('{ie}{sx}', '{yx}', '{1x}', '{ix}{^2}', '{sq}{ix}', '{sx}{sq}{iy}', '{ix}{ta}{iy}'):
            size = 24
        say(f, cx, cy, size, WHITE, value, bg, 'Bold', angle, fit=64, key=code)


# the four keys above the grid, left ones; the right ones are their mirror images
BARS = {0: ([(84, 372, 5), (207, 397, 3), (212, 444, 3), (87.5, 415.5, 3)], 'dark'),          # ENG
        2: ([(87.5, 419, 3), (212.5, 447.5, 3), (222.5, 503.5, 4), (92.5, 465.5, 5)], 'light')}     # SOLVE
BAR_AT = {0: (149, 409), 1: (540, 409), 2: (152, 455), 3: (536, 456)}


def bar_corners(code):
    left, tone = BARS[code & 2]
    if code & 1:
        left = [(2 * C - x, y, r) for x, y, r in (left[1], left[0], left[3], left[2])]
    return left, tone


def bar_key(f, code, key):
    corners, tone = bar_corners(code)
    cx, cy = centre(corners)
    colour = '#98999b' if tone == 'dark' else '#c5c4c2'

    def draw():
        f.shape(colour + ' texture sheen 9 1 23 signed 130', corners)
        a, b = corners[0], corners[1]
        f.line(a[0] + 3, a[1] + 2.2, b[0] - 3, b[1] + 2.2, 2.4, '#ffffffc8' if tone == 'dark' else '#ffffffe0')
        a, b = corners[3], corners[2]                  # the dark seam under it
        f.line(a[0] + 3, a[1] - .6, b[0] - 3, b[1] - .6, 2.4, GROOVE if tone == 'light' else '#6f7073')
        x, y = BAR_AT[code]
        say(f, x, y, 22, '#2e2c2b', key['primary'], colour, 'Medium', TILT * 1.15 * (1 if x < C else -1), key=code)

    twice(f, code, draw)
    return hot(f, code, corners, 2)


PAD = [(208.5, 397.5, 4), (C, 411.5, 6), (481.5, 397.5, 4), (466, 505, 6), (C, 522, 14), (224, 505, 6)]


def pad(f):
    """the block's grooves, then the directional key: one dome that four keys share"""
    block = [(82, 370.5, 7), (C, 411.5, 14), (608, 370.5, 7), (599, 466.5, 7), (C, 523, 16), (91, 466.5, 7)]
    f.shape(GROOVE, grown(block, 2.6))
    f.shape(GROOVE, grown(PAD, 3))
    dome(f)


def dome(f):
    f.shape('#bfbfbf texture sheen 9 1 29 signed 130', PAD)
    f.shape('#a2a2a3 texture sheen 9 1 31 signed 130',
            [(210, 399, 3), (C, 413, 3), (480, 399, 3), (472.5, 451, 2), (C, 471, 8), (217.5, 451, 2)])
    f.path('#ffffffd8', [('M', 210, 398.5), ('L', C, 412.5), ('L', 480, 398.5), ('L', 479.5, 401.5), ('L', C, 417),
                         ('L', 210.5, 401.5)])
    # the marks that tell the four directions apart: a tick above and below, a ridge to each side
    for y0, y1 in ((423, 446), (498, 517)):
        f.path('#ffffffe0', [('M', C, y0), ('Q', C + 3.6, (y0 + y1) / 2, C, y1), ('Q', C - 3.6, (y0 + y1) / 2, C, y0)])
    for side in (1, -1):
        x = lambda v: C + (v - C) * side
        f.path('#ffffffd0', [('M', x(219), 449), ('Q', x(246), 451, x(272), 460.5), ('Q', x(245), 456, x(219), 449)])


# the directional key's four parts: code, the rectangle that is pressed, the middle of the part that darkens
ARROWS = {44: ((278, 399, 134, 52), (C, 434, 30, 17)),
          45: ((211, 420, 66, 76), (246, 455, 25, 20)),
          46: ((413, 420, 66, 76), (444, 455, 25, 20)),
          47: ((278, 465, 134, 54), (C, 498, 30, 17))}


def arrows(f):
    """a press slides the whole directional key up, as every key here moves, and shades the side pressed"""
    out = []
    left, top = 204, 390
    cover = G.Face.box(f, left - X0, top - Y0, 2 * (C - left), 140)
    for code, ((x, y, w, h), mark) in ARROWS.items():
        f.when = 'when key %d 1 ' % code
        # (what is drawn here is moved up by the travel: the groove goes back down to where it was)
        f.shape(GROOVE, [(px, py + TRAVEL, r) for px, py, r in grown(PAD, 3)])
        dome(f)
        cx, cy, rx, ry = mark
        f.ellipse(cx, cy, rx, ry, '#0000000c')
        f.ellipse(cx, cy, rx * .65, ry * .65, '#0000000c')
        f.when = ''
        out.append('key %d %s cover %s travel %s' % (code, G.Face.box(f, x - X0, y - Y0, w, h), cover, f.n(-TRAVEL)))
    return out


# ---- the labels on the plate -----------------------------------------------------------------------------------

def labels(f, table):
    colours = dict(teal=TEAL, purple=PURPLE, ink=INK)
    for name, x, y, size, markup in table:
        if markup in ('{todn}', '{toup}'):             # a triangle on (under) a line: the 33s's two statistics marks
            angle, up = lean(x), 1 if markup == '{toup}' else -1
            f.turn = (angle, x, y) if angle else None
            f.polygon(colours[name], (x, y - 6 * up), (x - 6.5, y + 4 * up), (x + 6.5, y + 4 * up))
            f.line(x - 7, y - 7.5 * up, x + 7, y - 7.5 * up, 2.4, colours[name])
            f.turn = None
            continue
        if markup in ('{it}', '({it})'):               # the italic i of the complex numbers' unit and of (i)
            ink, k = colours[name], size / 19
            f.line(x - 1.6 * k, y + 6.5 * k, x + 1 * k, y - 2.5 * k, 2 * k, ink)
            f.ellipse(x + 2.2 * k, y - 6.6 * k, 1.5 * k, 1.5 * k, ink)
            if markup[0] == '(':
                for side in (1, -1):
                    f.path(ink, [('M', x + 7 * side * k, y - 9 * k), ('Q', x + 13 * side * k, y, x + 7 * side * k, y + 9 * k),
                                 ('Q', x + 10 * side * k, y, x + 7 * side * k, y - 9 * k)])
            continue
        if markup == 'R{up}':                           # the thick arrow beside the R
            angle, ink = lean(x), colours[name]
            say(f, x - 5, y - 5 * math.sin(angle), size * .92, ink, 'R', SILVER, 'Medium', angle)
            f.turn = (angle, x, y)
            f.polygon(ink, (x + 7, y - 7), (x + 12, y - .5), (x + 8.6, y - .5), (x + 8.6, y + 6.5), (x + 5.4, y + 6.5),
                      (x + 5.4, y - .5), (x + 2, y - .5))
            f.turn = None
            continue
        # a single letter beside a key is so small that its lean cannot be seen: upright text, which costs little
        say(f, x, y, size * .9, colours[name], markup, SILVER, 'Medium', 0 if len(markup) == 1 else lean(x))


def data(name):
    with open(os.path.join(HERE, '..', 'data', name), encoding='utf-8') as file:
        return [line.rstrip('\n').split('\t') for line in file if line.strip() and not line.startswith('#')]


def keys():
    rows = data('keys-face.tsv')
    return [dict(code=int(row[0]), primary=row[1]) for row in rows[1:]]


def plate_labels():
    return [(colour, float(x), float(y), float(size), markup) for colour, x, y, size, markup in data('labels-face.tsv')[1:]]


def face():
    del LEGENDS[:]
    f = Turned()
    x, y, w, h = (GLASS[0] - X0) * SCALE, (GLASS[1] - Y0) * SCALE, GLASS[2] * SCALE, GLASS[3] * SCALE
    head = ['face 1', '# HP 33s: our own drawing of the calculator.',
            '# Generated by tools/gen_face_33s.py: edit that, not this file.',
            'size %d %d' % (SIZE[0] * SCALE, SIZE[1] * SCALE), 'aspect free', 'background #00000000']
    head += ['font %s "PrimeJost-%s.ttf"' % (name, style) for name, style in (('regular', 'Regular'), ('medium', 'Medium'),
                                                                             ('bold', 'Bold'))]
    head += ['display %d %d %d %d %s %s' % (x, y, w, h, S35.PAPER, S35.LCD_INK), 'matrix %d %d' % (w // 2, h // 2)]
    case(f)
    title(f)
    screen(f)
    pad(f)
    hot_keys = []
    for key in keys():
        hot_keys.append(bar_key(f, key['code'], key) if key['code'] < DOWN else grid_key(f, key['code'], key))
    hot_keys += arrows(f)
    labels(f, plate_labels())
    return '\n'.join(head + hot_keys + f.lines) + '\n'


if __name__ == '__main__':
    with open(os.path.join(sys.argv[1], '33s.face'), 'w', encoding='utf-8', newline='\n') as file:
        file.write(face())
