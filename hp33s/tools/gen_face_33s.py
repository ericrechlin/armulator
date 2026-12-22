#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Write faces/33s.face: the HP 33s's faceplate, our own drawing.

    python3 -B tools/gen_face_33s.py faces

Places and sizes are a photograph's pixels (the calculator's centre line is at x = 345); the face file has two units
to the pixel, from the case's top left corner. The keys lean towards the centre line, and their legends lean with
them: every legend is our fonts' text (Jost, single-story a), turned to the angle of its place, in one size for each
kind of legend. Drawn are the curly x and the signs our fonts lack. The signs are the 35s generator's; the HP emblem
is the Emu48+ 50g face's, moved, scaled and coloured.

A key is drawn once, as part of the key's cap: the face moves it by the key's travel while it is pressed, so nothing
is stretched. The directional key moves towards the side that is pressed."""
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

SILVER, RUBBER, GROOVE = '#d1d0ce', '#5b5a5c', '#2b2a2e'
TOP, KEYPAD, FOOT, RIM = '#e6e6e3', '#d0cfcc', '#cbcac8', '#8e8d8c'
TITLE, INK, TEAL, PURPLE, WHITE = '#37312c', '#3b3632', '#2c6472', '#573b84', S35.WHITE
# the type sizes, one for each kind of legend, in the photograph's pixels
PLATE = 17          # teal and purple
WORD = 20         # white legends on the keys
DIGIT = 32          # the digits, and C
BAR = 20.5          # ENG, SOLVE, MODES, DISPLAY
MIDDLE = 290, 400   # the middle column, whose keys' legends are level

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
        self.frame = None                        # (origin, along, down): a sheared key's own directions
        self.coarse = False
        self.seen = None                         # collects the drawn points of a legend

    def at(self, x, y):
        if self.frame:
            (ox, oy), a, b = self.frame
            x, y = ox + x * a[0] + y * b[0], oy + x * a[1] + y * b[1]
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
        """the face's own text, at its turned place and turned with it"""
        glyphs, names, upm, cap = font(weight)
        if self.seen is not None:
            w = sum(glyphs[names[ord(c)]].width for c in value) * size / upm
            left = x - {'center': w / 2, 'left': 0, 'right': w}[align]
            for px in (left, left + w):
                for py in (y - cap * size / upm / 2, y + cap * size / upm / 2):
                    self.at(px, py)
        seen, self.seen = self.seen, None
        ax, ay = self.at(x, y)
        self.seen = seen
        G.Face.text(self, ax, ay, size, color, value, weight, align)
        if self.turn:
            head, quoted = self.lines[-1].split(' "', 1)
            self.lines[-1] = '%s angle %g "%s' % (head.rstrip(), round(math.degrees(self.turn[0]), 1), quoted)


class Lean(S35.Run):
    """The 35s's legend line with the variables' letters as the 33s prints them: a curly italic x, the others our
    font's own. (The other signs are those of the 35s.)"""
    # token: its letters as (letter, size, x, raise), all in units of the type size; then the token's advance
    LETTERS = {'ix': (('x', 1, 0, 0),), 'iy': (('y', 1, 0, 0),), 'ir': (('r', 1, 0, 0),), 'ie': (('e', 1.05, 0, 0),),
               'sx': (('x', .82, .02, .27),), 'iS': (('S', 1, 0, 0),), 'xb': (('x', 1, 0, 0),), 'yb': (('y', 1, 0, 0),)}

    CURLY = 1.14                                    # the x's size, in units of the type size

    def advance(self, letter, size):
        if letter == 'x':
            return T.serif_advance('x', False) * size * self.CURLY
        return G.advance(letter, self.weight) * size

    def letter(self, letter, x, cy, size):
        """one variable's letter from x, on the line whose capitals are centred at cy"""
        base = cy + size * .35
        if letter == 'x':                           # (medium: between the italic and the bold italic)
            T.draw_glyph(self.f, 'x', x, base, size * self.CURLY, self.color, False, True)
            return
        self.f.text(x, cy, size, self.color, letter, self.weight.lower(), 'left')

    def radical(self, x, cy, left, lw):
        """the root sign whose short tick starts `left` after x; its bar goes on over what follows"""
        s, cap = self.size, self.size * .7
        top, bottom = cy - cap * .66, cy + cap * .52
        x += left * s
        f = self.f
        f.line(x, cy + cap * .12, x + .1 * s, cy + cap * .05, lw * .8, self.color)
        f.line(x + .1 * s, cy + cap * .05, x + .22 * s, bottom, lw * 1.3, self.color)
        f.line(x + .22 * s, bottom, x + .46 * s, top, lw * .8, self.color)
        self.bar = (x + .46 * s, top, lw * .8)

    ARROW = .92                                    # a conversion arrow's advance: the shaft, the head and a gap

    def piece_width(self, piece):
        braced, p = piece
        if braced and p in ('ar', 'al'):
            return self.ARROW * self.size
        if not braced and p == ',':
            return super().piece_width(piece) - .1 * self.size
        if braced and p in self.LETTERS:
            letter, size, x, up = self.LETTERS[p][0]
            return (x + self.advance(letter, size) + (.07 if up else .03)) * self.size
        if braced and p in ('s', 'pi', 'th'):
            return {'s': .66, 'pi': .66, 'th': .52}[p] * self.size
        if braced and p in ('sq', 'cube', 'xroot'):
            return {'sq': .5, 'cube': .72, 'xroot': .76}[p] * self.size
        return super().piece_width(piece)

    def one(self, piece, x, w, cy):
        braced, p = piece
        f, s = self.f, self.size
        cap, lw = s * .7, s * (.095 if self.weight != 'Regular' else .082)
        if not braced and p == ',':
            f.text(x - .08 * s, cy, s, self.color, p, self.weight.lower(), 'left')
        elif braced and p in ('ar', 'al'):
            way = 1 if p == 'ar' else -1
            length, shaft, head, spread = .68 * s, .17 * s, .3 * s, .36 * s
            tail = x + (.04 if way > 0 else self.ARROW - .2) * s
            tip = tail + way * length
            base = tip - way * head
            f.polygon(self.color, (tail, cy - shaft / 2), (base, cy - shaft / 2), (base, cy - spread / 2), (tip, cy),
                      (base, cy + spread / 2), (base, cy + shaft / 2), (tail, cy + shaft / 2))
        elif braced and p == 'int':
            # one stroke with a hook at each end
            def bezier(a, b, c, d, t):
                return tuple((1 - t) ** 3 * a[i] + 3 * (1 - t) ** 2 * t * b[i] + 3 * (1 - t) * t * t * c[i] + t ** 3 * d[i]
                             for i in (0, 1))
            points = []
            for curve in (((.02, .5), (.04, .76), (.19, .78), (.22, .4)), ((.22, .4), (.23, .2), (.27, -.2), (.28, -.4)),
                          ((.28, -.4), (.31, -.78), (.46, -.76), (.48, -.5))):
                points += [bezier(*curve, i / 5) for i in range(6)][1 if points else 0:]
            for (ax, ay), (bx, by) in zip(points, points[1:]):
                f.line(x + ax * s, cy + ay * cap, x + bx * s, cy + by * cap, lw, self.color)
        elif braced and p in self.LETTERS:
            for letter, size, dx, up in self.LETTERS[p]:
                self.letter(letter, x + dx * s - .02 * s, cy - up * s, size * s)
            if p[1:] == 'b':
                f.line(x + .14 * s, cy - .3 * s, x + .5 * s, cy - .3 * s, lw * .8, self.color)
        elif braced and p in ('s', 'pi', 'th'):
            top, bottom = cy - cap * .24, cy + cap / 2
            if p == 's':
                f.ellipse(x + .27 * s, cy + cap * .15, s * .23, cap * .35, self.color)
                f.ellipse(x + .27 * s, cy + cap * .15, s * .23 - lw, cap * .35 - lw, self.bg)
                f.line(x + .27 * s, top + lw * .2, x + .62 * s, top + lw * .2, lw, self.color)
            elif p == 'pi':
                f.line(x + .03 * s, top, x + .6 * s, top, lw, self.color)
                f.line(x + .2 * s, top, x + .17 * s, bottom, lw, self.color)
                f.line(x + .43 * s, top, x + .45 * s, bottom, lw, self.color)
            else:
                f.ellipse(x + s * .25, cy, s * .21, cap * .5, self.color)
                f.ellipse(x + s * .25, cy, s * .21 - lw, cap * .5 - lw, self.bg)
                f.line(x + s * .07, cy, x + s * .43, cy, lw * .9, self.color)
        elif braced and p == 'sq':
            self.radical(x, cy, .02, lw)
        elif braced and p in ('cube', 'xroot'):     # a small index sits in the crook, above the short tick
            self.radical(x, cy, .24, lw)
            if p == 'cube':
                f.text(x + .04 * s, cy - .25 * s, s * .66, self.color, '3', self.weight.lower(), 'left')
            else:
                self.letter('x', x + .02 * s, cy - .22 * s, s * .62)
        elif braced and p in ('yx', 'x2', 'ex'):
            low, high = {'yx': ('y', 'x'), 'x2': ('x', '2'), 'ex': ('e', 'x')}[p]
            end = x + self.advance(low, s) + (.1 if high == 'x' else .04) * s
            self.letter(low, x, cy, s)
            if high == 'x':
                self.letter('x', end, cy - .22 * s, s * .8)
            else:
                f.text(end, cy - .36 * s, s * .7, self.color, high, self.weight.lower(), 'left')
        elif braced and p == '1x':
            f.text(x, cy, s, self.color, '1', self.weight.lower(), 'left')
            f.text(x + .5 * s, cy, s, self.color, '/', self.weight.lower(), 'left')
            self.letter('x', x + .9 * s, cy, s)
        else:
            super().one(piece, x, w, cy)


# every legend drawn: (markup, its four corners in the photograph's pixels, the key it is on or None), for the test
LEGENDS = []


def say(f, cx, cy, size, color, markup, bg, weight='Medium', angle=0.0, fit=None, key=None, align='center'):
    f.turn = (angle, cx, cy) if angle else None
    run = Lean(f, size, color, bg, weight)
    f.seen = []
    run.draw(cx + (run.width(markup) / 2 if align == 'left' else 0), cy, markup, fit)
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

def edge(points):
    """the middle run of smooth(): an open curve from the first point to the last"""
    out = [('L', *points[0])]
    for i in range(1, len(points) - 1):
        a, b = points[i], points[i + 1]
        out.append(('Q', *a, (a[0] + b[0]) / 2, (a[1] + b[1]) / 2))
    out.append(('L', *points[-1]))
    return out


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
    rim = smooth([(x + (x - C) * .006, y) for x, y in outline])
    f.path(RIM + ' texture sheen 4 1 11 signed 90', rim)
    f.path(FOOT + ' texture sheen 7 1 7 signed 120', smooth(outline))
    f.path(TOP + ' texture sheen 7 1 7 signed 120', [('M', 92, 46), ('Q', 200, 30, C, 24), ('Q', 490, 30, 598, 46),
                                                     ('L', 617, 52), ('L', 618, 61), ('L', 72, 61), ('L', 73, 52)])
    # light silver, bright at the top, a little deeper under the screen and light again round the keys; around the
    # screen the metal is brushed, up and down, faintly
    f.shade(71, 60, 548, 140, TOP, '#d4d3d1', 0, ' texture brushed 90 5 2 33')
    f.shade(71, 200, 548, 200, '#d4d3d1', '#c8c7c5', 0, ' texture brushed 90 5 2 33')
    f.shade(71, 400, 548, 150, '#c8c7c5', KEYPAD, 0, ' texture sheen 7 1 7 signed 120')
    f.shade(71, 550, 548, 540, KEYPAD, FOOT, 0, ' texture sheen 7 1 7 signed 120')
    # the rubber again, over what reaches past the face's sides
    for side in (1, -1):
        for colour, out in ((RIM, 0), (RUBBER, 2.4)):
            # (the rim thins away towards the foot)
            points = [(C + (x - (out if y < 1000 else 0) - C) * side, y) for x, y in face[:11]]
            inner = 64 if out else 65.5        # (two edges in one place would show a faint seam)
            f.path(colour, [('M', C + (inner - C) * side, 52)] + edge(points) +
                   # (round the foot inside the rubber's own outline, or it would stick out of it)
                   [('L', C + (x - C) * side, y) for x, y in ((80, 1186), (70, 1150), (inner, 1080))])
    # the light along the rounded top
    for y, a in ((0, 'd0'), (3, '90'), (6, '48')):
        f.path('#ffffff' + a, smooth([(C, 27 + y), (200, 33 + y), (90, 50 + y), (90, 54 + y), (200, 38 + y),
                                      (C, 32 + y), (490, 38 + y), (600, 54 + y), (600, 50 + y), (490, 33 + y)]))


def title(f):
    size = 29                                     # "hp" is only bolder than "33s": one size, one base line
    y = 102.5 - size * .35                        # (the base line, less half a capital)
    say(f, 117.5, y, size, TITLE, 'hp', SILVER, 'Bold', align='left')
    say(f, 156.5, y, size, TITLE, '33s', SILVER, 'Regular', align='left')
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


def offset(corners, by):
    """the outline moved outward by `by` everywhere (the corners go clockwise on the screen)"""
    out = []
    for i, (x, y, r) in enumerate(corners):
        normals = []
        for (ax, ay), (bx, by_) in ((corners[i - 1][:2], (x, y)), ((x, y), corners[(i + 1) % len(corners)][:2])):
            length = math.hypot(bx - ax, by_ - ay)
            normals.append(((by_ - ay) / length, -(bx - ax) / length))
        (ax, ay), (bx, b_) = normals
        k = by / max(.35, 1 + ax * bx + ay * b_)
        out.append((x + (ax + bx) * k, y + (ay + b_) * k, r + by))
    return out


def lean(x):
    return TILT if x < 290 else -TILT if x > 400 else 0.0


# the angles of the legends, measured on the photograph: by the plate's columns, and the four upper keys' own
BAR_LEAN = math.radians(13)


def turned(x, y):
    """the angle of a legend printed on the plate"""
    return math.radians(12.5 if y < 400 else 10) * (1 if x < C else -1)


def hot(f, code, corners, travel=TRAVEL):
    xs, ys = [p[0] for p in corners], [p[1] for p in corners]
    x, y, w, h = min(xs) - X0, min(ys) - Y0, max(xs) - min(xs), max(ys) - min(ys)
    return 'key %d %s cover %s travel %s' % (code, G.Face.box(f, x, y, w, h),
                                             G.Face.box(f, x - 8, y - 10 - travel, w + 16, h + 20 + travel),
                                             f.n(-travel))


def cap(f, codes, draw):
    """what `draw` draws is part of these keys' cap: it moves while one of them is pressed"""
    f.when = 'cap %s ' % ','.join(map(str, codes))
    draw()
    f.when = ''


def grid_key(f, code, key):
    row, col = divmod(code - DOWN, 5)
    corners = key_corners(row, col)
    cx, cy = centre(corners)
    digit = key['primary'] in tuple('0123456789') + ('.', 'C', '+', '-', '*', '/', 'ENTER', '{<-}', 'R/S', 'yellow', 'blue')
    body, top, light = ('#232a36', '#333c4a', '#6d7787') if digit else ('#2c3038', '#444a53', '#7c838e')
    # the recess it sits in, and the plate's soft light below it
    rim = offset(corners, 3)
    for p, q in ((rim[3], rim[4]), (rim[4], rim[5])) if col == 2 else ((rim[3], rim[2]),):
        for width, down, alpha in ((5.5, 2, '26'), (2.6, 1, '40')):
            f.line(p[0] + (q[0] - p[0]) * .09, p[1] + (q[1] - p[1]) * .09 + down, q[0] - (q[0] - p[0]) * .09,
                   q[1] - (q[1] - p[1]) * .09 + down, width, '#ffffff' + alpha)
    f.shape(GROOVE, rim)

    def draw():
        f.shape(body, corners)
        face = [(x + (cx - x) * .085, y + (cy - y) * .06 - 2.2, max(3, r - 2)) for x, y, r in corners]
        f.shape(top + ' texture sheen 6 1 19 signed 110', face)
        a, b = face[0], face[1]
        for p, q in ((a, face[1]),) if col != 2 else ((a, b), (b, face[2])):
            f.line(p[0] + (q[0] - p[0]) * .12, p[1] + (q[1] - p[1]) * .12 + .9, p[0] + (q[0] - p[0]) * .88,
                   p[1] + (q[1] - p[1]) * .88 + .9, 1.6, light)
        legend(f, key, corners, cx, cy - 1.5, top)

    cap(f, [code], draw)
    return hot(f, code, corners)


def legend(f, key, corners, cx, cy, bg):
    value = key['primary']
    angle = lean(cx)
    code = key['code']
    # down to where the photograph prints it (measured on it, key by key; alike for each kind)
    if value not in ('yellow', 'blue'):
        cy += dict.fromkeys(tuple('0123456789C'), 5).get(value, {'{yx}': .5, '+/\u2212': 1, '.': 3, '{ix}{^2}': 5.5, 'ENTER': 5.5}.get(value, 4))
    if value in ('yellow', 'blue'):
        shift_key(f, value, corners, cx, cy + 4, bg)
    elif value in OPERATORS:
        f.seen = []
        operator(f, cx, cy - 1, angle, OPERATORS[value])
        drawn(f, value, code)
    elif value == '{<-}':
        f.turn = (angle, cx, cy)
        f.seen = []
        G.legend(f, cx, cy, 34, WHITE, '<-', bg, head=.6)
        drawn(f, value, code)
        f.turn = None
    elif value == '+/\u2212':                              # the photograph's minus sits low
        say(f, cx - 7, cy - 7 * math.sin(angle), WORD, WHITE, '+/', bg, 'Medium', angle, key=code)
        operator(f, cx + 12.5, cy + 7.5, angle, '\u2212', WORD, (cx, cy))
    elif value == '.':
        f.seen = []
        f.ellipse(cx, cy + 5, 3.6, 3.6, WHITE)
        drawn(f, value, code)
    else:
        size = DIGIT if value in tuple('0123456789C') else WORD
        say(f, cx, cy, size, WHITE, value, bg, 'Medium', angle, key=code)


OPERATORS = {'/': '\u00f7', '*': '\u00d7', '-': '\u2212', '+': '+'}
OPERATOR = 34                                    # their one size: the plus as wide as the photograph's


def operator(f, cx, cy, angle, sign, size=None, about=None):
    """one of the font's own operator signs, its ink centred on (cx, cy)"""
    from fontTools.pens.boundsPen import BoundsPen
    glyphs, names, upm, capital = font('medium')
    pen = BoundsPen(glyphs)
    glyphs[names[ord(sign)]].draw(pen)
    x0, y0, x1, y1 = pen.bounds
    size = size or OPERATOR
    f.turn = (angle, *(about or (cx, cy))) if angle else None
    f.text(cx, cy + ((y0 + y1) / 2 - capital / 2) * size / upm, size, WHITE, sign, 'medium')
    f.turn = None


def shift_key(f, kind, corners, cx, cy, face):
    """the coloured panel, its sides parallel to the key's, and the bent arrow in the colour of the key's face"""
    tl, tr, br, bl = [(x, y) for x, y, _ in corners]
    width = math.dist(tl, tr)
    along = ((tr[0] - tl[0]) / width, (tr[1] - tl[1]) / width)
    sx, sy = (bl[0] - tl[0] + br[0] - tr[0]) / 2, (bl[1] - tl[1] + br[1] - tr[1]) / 2
    down = (sx / math.hypot(sx, sy), sy / math.hypot(sx, sy))
    f.frame = ((cx, cy), along, down)
    w, h, r = 23.5, 16.5, 4.5
    f.path('#2f6474' if kind == 'yellow' else '#4c3a72',
           [('M', -w + r, -h), ('L', w - r, -h), ('Q', w, -h, w, -h + r), ('L', w, h - r), ('Q', w, h, w - r, h),
            ('L', -w + r, h), ('Q', -w, h, -w, h - r), ('L', -w, -h + r), ('Q', -w, -h, -w + r, -h)])
    # the arrow runs along the top, turns through a rounded corner and falls to the foot of the panel; blue's is
    # yellow's mirror image
    m, k = 1 if kind == 'yellow' else -1, 25.5 / 27.5
    tip, stem, radius, rise = -14.75, 15.6, 5.6, -1.25
    path = [(tip, rise), (stem - radius, rise)]
    for i in range(1, 5):
        a = math.pi / 2 * i / 4
        path.append((stem - radius + radius * math.sin(a), rise + radius * (1 - math.cos(a))))
    path.append((stem, 13.75))
    strokes = list(zip(path, path[1:])) + [((tip, rise), (tip + 14.75, end)) for end in (-8.75, 7.5)]
    for (xa, ya), (xb, yb) in strokes:
        f.line(m * xa * k, ya * k + 3, m * xb * k, yb * k + 3, 4.4 * k, face)
    f.frame = None


# the four keys above the grid, left ones; the right ones are their mirror images
BARS = {0: ([(84, 372, 5), (207, 397, 3), (212, 444, 3), (87.5, 415.5, 3)], 'dark'),          # ENG
        2: ([(87.5, 419, 3), (212.5, 447.5, 3), (222.5, 503.5, 4), (92.5, 465.5, 5)], 'light')}     # SOLVE
BAR_AT = {0: (149, 409), 1: (540, 409), 2: (152, 455), 3: (536, 456)}


def bar_corners(code):
    left, tone = BARS[code & 2]
    if code & 1:
        left = [(2 * C - x, y, r) for x, y, r in (left[1], left[0], left[3], left[2])]
    return left, tone


FADE = 12                                       # layers of a fade: too many and too faint for steps to show


def bar_fade(f, corners):
    """the lower part of SOLVE or DISPLAY, lighter and lighter towards its bottom edge"""
    tl, tr, br, bl = [(x, y) for x, y, _ in corners]
    for k in range(FADE):
        t = .22 + k * .062
        a, b = [(p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t) for p, q in ((tl, bl), (tr, br))]
        f.shape('#ffffff10', [(*a, 0), (*b, 0), (br[0], br[1], corners[2][2]), (bl[0], bl[1], corners[3][2])])


def bar_key(f, code, key):
    corners, tone = bar_corners(code)
    cx, cy = centre(corners)
    colour = '#98999b' if tone == 'dark' else '#c5c4c2'

    def draw():
        f.shape(colour + ' texture sheen 9 1 23 signed 130', corners)
        a, b = corners[0], corners[1]
        f.line(a[0] + 3, a[1] + 2.2, b[0] - 3, b[1] + 2.2, 2.4, '#ffffffc8' if tone == 'dark' else '#ffffffe0')
        if tone == 'light':
            bar_fade(f, corners)
        x, y = BAR_AT[code]
        y += 1.8
        say(f, x, y, BAR, '#47423f', key['primary'], colour, 'Medium', BAR_LEAN * (1 if x < C else -1), key=code)

    cap(f, [code], draw)
    return hot(f, code, corners, 2)


PAD = [(208.5, 397.5, 4), (C, 411.5, 6), (481.5, 397.5, 4), (466, 505, 6), (C, 522, 14), (224, 505, 6)]


# the block of the four keys and the directional key: its outline follows theirs, so the gap round it is even
BLOCK = [(83.5, 371, 5), (208, 397, 2), (C, 411.5, 6), (482, 397, 2), (606.5, 371, 5), (598, 466, 5), (466.5, 505, 3),
         (C, 522, 14), (223.5, 505, 3), (92, 466, 5)]
SEAM = '#47444a'


def pad(f):
    """the block's gap in the plate, then the directional key: one dome that four keys share"""
    f.shape(SEAM, offset(BLOCK, 2.2))
    cap(f, sorted(ARROWS), lambda: dome(f))


def dome(f):
    f.shape('#bfbfbf texture sheen 9 1 29 signed 130', PAD)
    f.shape('#a2a2a3 texture sheen 9 1 31 signed 130',
            [(210, 399, 3), (C, 413, 3), (480, 399, 3), (472.5, 451, 2), (C, 471, 8), (217.5, 451, 2)])
    f.path('#ffffffd8', [('M', 210, 398.5), ('L', C, 412.5), ('L', 480, 398.5), ('L', 479.5, 401.5), ('L', C, 417),
                         ('L', 210.5, 401.5)])
    # the lower half fades to nearly white
    for k in range(FADE):
        y = 452 + k * 4.2
        side = lambda v: 208.5 + (v - 397.5) * .145
        f.shape('#ffffff10', [(side(y), y, 0), (C, y + 20, 8), (2 * C - side(y), y, 0), (466, 505, 6), (C, 521, 14),
                              (224, 505, 6)])
    # the marks that tell the four directions apart: a tick above and below, a ridge to each side
    for y0, y1 in ((423, 446), (498, 517)):
        f.path('#ffffffe0', [('M', C, y0), ('Q', C + 3.6, (y0 + y1) / 2, C, y1), ('Q', C - 3.6, (y0 + y1) / 2, C, y0)])
    for side in (1, -1):
        x = lambda v: C + (v - C) * side
        f.path('#ffffffd0', [('M', x(219), 449), ('Q', x(246), 451, x(272), 460.5), ('Q', x(245), 456, x(219), 449)])


# the directional key's four parts: code, the rectangle that is pressed, which way it then moves
ARROWS = {44: ((278, 399, 134, 52), (0, -1)), 45: ((211, 420, 66, 76), (-1, 0)), 46: ((413, 420, 66, 76), (1, 0)),
          47: ((278, 465, 134, 54), (0, 1))}


PUSH = 2.5                                      # less than the gap round it is wide, or nearly so


def arrows(f):
    """a press moves the whole directional key towards the arrow pressed"""
    out = []
    left, top = 204, 390
    cover = G.Face.box(f, left - X0, top - Y0, 2 * (C - left), 140)
    for code, ((x, y, w, h), (dx, dy)) in ARROWS.items():
        out.append('key %d %s cover %s travel %s %s' % (code, G.Face.box(f, x - X0, y - Y0, w, h), cover,
                                                        f.n(PUSH * dx), f.n(PUSH * dy)))
    return out


# ---- the labels on the plate -----------------------------------------------------------------------------------

def labels(f, table):
    colours = dict(teal=TEAL, purple=PURPLE, ink=INK)
    for name, x, y, size, markup in table:
        if name != 'ink':
            size = PLATE
        if markup in ('{todn}', '{toup}'):             # a triangle on (under) a line: the 33s's two statistics marks
            angle, up = turned(x, y), 1 if markup == '{toup}' else -1
            f.turn = (angle, x, y) if angle else None
            f.seen = []
            f.polygon(colours[name], (x, y - 4.5 * up), (x - 4.8, y + 5 * up), (x + 4.8, y + 5 * up))
            f.line(x - 5, y - 6.5 * up, x + 5, y - 6.5 * up, 2, colours[name])
            drawn(f, markup)
            f.turn = None
            continue
        if markup == 'R{up}':                           # the thick arrow beside the R
            angle, ink = turned(x, y), colours[name]
            say(f, x - 5, y - 5 * math.sin(angle), size, ink, 'R', SILVER, 'Regular', angle)
            f.turn = (angle, x, y)
            f.seen = []
            f.polygon(ink, (x + 5, y - 6), (x + 8.4, y - 1), (x + 6.2, y - 1), (x + 6.2, y + 5.8), (x + 3.8, y + 5.8),
                      (x + 3.8, y - 1), (x + 1.6, y - 1))
            drawn(f, 'R arrow')
            f.turn = None
            continue
        if name == 'ink':                              # the black letters beside the keys stand upright
            say(f, x, y, size * .9, colours[name], markup, SILVER, 'Regular',
                turned(x, y) if markup in ('SPACE', 'ON') else 0.0)
        else:
            say(f, x, y, size, colours[name], markup, SILVER, 'Regular', turned(x, y))


def drawn(f, name, key=None):
    """a sign drawn outside a line of legend: its box, for the test"""
    xs, ys = [p[0] for p in f.seen], [p[1] for p in f.seen]
    f.seen = None
    LEGENDS.append((name, [(min(xs), min(ys)), (max(xs), min(ys)), (max(xs), max(ys)), (min(xs), max(ys))], key))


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
