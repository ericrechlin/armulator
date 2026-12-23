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
import ink  # noqa: E402
from eric_glyphs import GLYPHS  # noqa: E402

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
PLATE = 15.85       # teal and purple: with the weight and the height scale, as wide and as heavy as in the photograph
PLATE_WEIGHT = 'Medium'
PLATE_TALL = 1.14   # their height scale
BASE = 7.0          # a teal or purple legend's base line, above its key's top edge
NUDGE, CENTRE_NUDGE = {}, [0.0]    # only for the tests: a legend moved off its place, to see that they notice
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
        self.fine = False
        self.seen = None                         # collects the drawn ink's points of a legend
        self.record = None                       # the same, of a whole key legend, to centre it
        self.tall = None                         # (y, factor): a legend stretched up and down about its middle

    def mark(self, x, y):
        """a point of the drawn ink, given as it is asked for"""
        if self.seen is None and self.record is None:
            return
        keep, self.seen, record, self.record = self.seen, None, self.record, None
        px, py = self.at(x, y)
        self.seen, self.record = keep, record
        for into in (keep, record):
            if into is not None:
                into.append((px + X0, py + Y0))

    def at(self, x, y):
        if self.frame:
            (ox, oy), a, b = self.frame
            x, y = ox + x * a[0] + y * b[0], oy + x * a[1] + y * b[1]
        if self.tall:
            y = self.tall[0] + (y - self.tall[0]) * self.tall[1]
        if self.turn:
            a, cx, cy = self.turn
            x, y = cx + (x - cx) * math.cos(a) - (y - cy) * math.sin(a), cy + (x - cx) * math.sin(a) + (y - cy) * math.cos(a)
        return x - X0, y - Y0

    def n(self, value):
        if self.fine:                                              # the landscape's long curves: a tenth of one
            return '%g' % round(value * self.scale, 1)
        if self.coarse:                                            # letters: whole pixels
            return '%d' % (self.scale * round(value))
        return '%d' % round(value * self.scale)                    # whole file units: half a pixel

    def path(self, color, commands):
        out, last = [], None
        for c, *v in commands:
            pts = [(v[i], v[i + 1]) for i in range(0, len(v), 2)]
            if c in ('Q', 'C'):
                ps = [last] + pts
                for step in range(1, 9):
                    t, row = step / 8, ps
                    while len(row) > 1:
                        row = [((1 - t) * a[0] + t * b[0], (1 - t) * a[1] + t * b[1]) for a, b in zip(row, row[1:])]
                    self.mark(*row[0])
            else:
                self.mark(*pts[0])
            last = pts[-1]
            points = [self.at(*p) for p in pts]
            out.append((c, *[n for p in points for n in p]))
        super().path(color, out)

    def line(self, x1, y1, x2, y2, width, color):
        length = math.hypot(x2 - x1, y2 - y1) or 1
        ox, oy = -(y2 - y1) / length * width / 2, (x2 - x1) / length * width / 2
        for x, y in ((x1, y1), (x2, y2)):
            self.mark(x + ox, y + oy)
            self.mark(x - ox, y - oy)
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
        width = sum(glyphs[names[ord(c)]].width for c in value) * size / upm
        left, base = x - {'center': width / 2, 'left': 0, 'right': width}[align], y + cap * size / upm / 2
        if self.seen is not None or self.record is not None:
            at = left
            for c in value:
                for px, py in ink.outline_points(weight, c):
                    self.mark(at + px * size / upm, base - py * size / upm)
                at += glyphs[names[ord(c)]].width * size / upm
        ax, ay = self.at(x, y)
        G.Face.text(self, ax, ay, size, color, value, weight, align)
        if self.turn:
            head, quoted = self.lines[-1].split(' "', 1)
            self.lines[-1] = '%s angle %g "%s' % (head.rstrip(), round(math.degrees(self.turn[0]), 2), quoted)

    def letter_of_erics(self, name, x, base, size, color):
        """one of Eric Rechlin's keycap letters, its ink starting at x, for text of the type size `size`"""
        S35.eric(self, name, x, base, size, color)


# The slanted serif i and parentheses of the letters "i" and "(i)" beside the keys, drawn by us as the calculator prints
# them (Eric's keycap fonts have an upright i only). Units of the capitals' height, base line at 0, y up.
_PAREN = [('M', .5, 1.18), ('C', .22, .97, .01, .64, .01, .28), ('C', .01, .04, .05, -.13, .13, -.25), ('L', .18, -.22),
          ('C', .14, -.08, .14, .07, .16, .24), ('C', .2, .66, .32, .93, .53, 1.15), ('L', .5, 1.18)]
GLYPHS.update({
    'ii': (.47, [[('M', 0, .55), ('Q', .1, .76, .28, .76), ('L', .36, .76), ('L', .25, .18), ('Q', .22, .08, .28, .08),
                  ('Q', .34, .08, .43, .22), ('L', .47, .2), ('Q', .33, -.02, .18, -.02), ('Q', .02, -.02, .06, .18),
                  ('L', .15, .59), ('Q', .17, .67, .12, .66), ('Q', .07, .64, .03, .53), ('L', 0, .55)],
                 [('M', .32, 1.13), ('Q', .43, 1.13, .41, 1.02), ('Q', .39, .92, .29, .92), ('Q', .19, .92, .21, 1.03),
                  ('Q', .23, 1.13, .32, 1.13)]]),
    'ilp': (.53, [_PAREN]),
    'irp': (.53, [[(c, *[.54 - v if i % 2 == 0 else .93 - v for i, v in enumerate(values)]) for c, *values in _PAREN]]),
})


class Lean(S35.Run):
    """The 35s's legend line with the variables' letters and the i as Eric Rechlin's keycaps have them. (The other
    letters are our font's; the other signs are those of the 35s.)"""
    # token: its letters as (letter, size, x, raise), all in units of the type size; then the token's advance
    LETTERS = {'ix': (('x', 1, 0, 0),), 'iy': (('y', 1, 0, 0),), 'ir': (('r', 1, 0, 0),), 'ie': (('e', 1, 0, 0),),
               'sx': (('x', .82, .02, .3),), 'iS': (('S', 1, 0, 0),), 'xb': (('x', 1, 0, 0),), 'yb': (('y', 1, 0, 0),)}
    BEARING = .05                                   # beside one of Eric's letters, in units of the type size
    eric_i = True                                   # (not in the title, which is one text)

    FONT_LETTERS = ('ir', 'iS')                     # named like variables, but in the font's own letters

    def plain(self, piece):
        if piece[0] and piece[1] in self.FONT_LETTERS:
            return piece[1][1]
        return None if piece[1] == 'i' and self.eric_i else super().plain(piece)

    ITALICS = ('ii', 'ilp', 'irp')                  # these stand close: a slanted letter brings its own room

    def advance(self, letter, size):
        if letter in self.ITALICS:
            return (GLYPHS[letter][0] * .7 + .01) * size
        if letter in GLYPHS:
            return (GLYPHS[letter][0] * .7 + 2 * self.BEARING) * size
        return G.advance(letter, self.weight) * size

    def letter(self, letter, x, cy, size):
        """one variable's letter from x, on the line whose capitals are centred at cy"""
        if letter in GLYPHS:
            self.f.letter_of_erics(letter, x + (0 if letter in self.ITALICS else self.BEARING * size), cy + size * .35, size, self.color)
        else:
            self.f.text(x, cy, size, self.color, letter, self.weight.lower(), 'left')

    def radical(self, x, cy, left, lw):
        """the root sign whose short tick starts `left` after x; its bar goes on over what follows"""
        s, cap = self.size, self.size * .7
        top, bottom = cy - cap * .53, cy + cap * .52
        x += left * s
        f = self.f
        f.line(x, cy + cap * .12, x + .1 * s, cy + cap * .05, lw * .8, self.color)
        f.line(x + .1 * s, cy + cap * .05, x + .22 * s, bottom, lw * 1.3, self.color)
        f.line(x + .22 * s, bottom, x + .46 * s, top, lw * .8, self.color)
        self.bar = (x + .46 * s, top, lw * .8)

    ARROW = .92                                    # a conversion arrow's advance: the shaft, the head and a gap

    def piece_width(self, piece):
        braced, p = piece
        if braced and p in self.FONT_LETTERS:
            return G.advance(p[1], self.weight) * self.size
        if braced and p in ('ar', 'al'):
            return self.ARROW * self.size
        if braced and p in ('lp', 'rp', 'ii', 'ilp', 'irp') or not braced and p == 'i' and self.eric_i:
            return self.advance(p, 1) * self.size
        if not braced and p == ',':
            return super().piece_width(piece)
        if braced and p in self.LETTERS:
            letter, size, x, up = self.LETTERS[p][0]
            return (x + self.advance(letter, size) + (.07 if up else .03)) * self.size
        if braced and p in ('s', 'pi', 'th'):
            if p == 'th':
                return .52 * self.size
            return self.advance({'s': 'sigma', 'pi': 'pi'}[p], self.size)
        if braced and p in ('sq', 'cube', 'xroot'):
            return {'sq': .5, 'cube': .88, 'xroot': .76}[p] * self.size
        return super().piece_width(piece)

    def one(self, piece, x, w, cy):
        braced, p = piece
        f, s = self.f, self.size
        cap, lw = s * .7, s * (.095 if self.weight != 'Regular' else .082)
        if braced and p in ('lp', 'rp', 'ii', 'ilp', 'irp') or not braced and p == 'i' and self.eric_i:
            self.letter(p, x, cy, s)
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
            points = [(a, b * .906 - .17) for a, b in points]      # its foot on the letters' base line
            for (ax, ay), (bx, by) in zip(points, points[1:]):
                f.line(x + ax * s, cy + ay * cap, x + bx * s, cy + by * cap, lw, self.color)
        elif braced and p in self.LETTERS:
            for letter, size, dx, up in self.LETTERS[p]:
                self.letter(letter, x + dx * s - .02 * s, cy - up * s, size * s)
            if p[1:] == 'b':
                f.line(x + .14 * s, cy - .3 * s, x + .5 * s, cy - .3 * s, lw * .8, self.color)
        elif braced and p in ('s', 'pi', 'th'):
            top, bottom = cy - cap * .24, cy + cap / 2
            if p in ('s', 'pi'):                             # the italic ones, as the calculator prints them
                self.letter({'s': 'sigma', 'pi': 'pi'}[p], x, cy, s)
            else:
                f.ellipse(x + s * .25, cy, s * .21, cap * .5, self.color)
                f.ellipse(x + s * .25, cy, s * .21 - lw, cap * .5 - lw, self.bg)
                f.line(x + s * .07, cy, x + s * .43, cy, lw * .9, self.color)
        elif braced and p == 'sq':
            self.radical(x, cy, .02, lw)
        elif braced and p in ('cube', 'xroot'):     # a small index sits in the crook, above the short tick
            self.radical(x, cy, .4 if p == 'cube' else .24, lw)
            if p == 'cube':
                f.text(x + .04 * s, cy - .16 * s, s * .62, self.color, '3', self.weight.lower(), 'left')
            else:
                self.letter('x', x + .02 * s, cy - .22 * s, s * .62)
        elif braced and p in ('yx', 'x2', 'ex'):
            low, high = {'yx': ('y', 'x'), 'x2': ('x', '2'), 'ex': ('e', 'x')}[p]
            end = x + self.advance(low, s) + (.02 if high == 'x' else .04) * s
            self.letter(low, x, cy, s)
            if high == 'x':
                self.letter('x', end, cy - .36 * s, s * .8)
            else:
                f.text(end, cy - .36 * s, s * .7, self.color, high, self.weight.lower(), 'left')
        elif braced and p == '1x':
            f.text(x, cy, s, self.color, '1/', self.weight.lower(), 'left')
            self.letter('x', x + .86 * s, cy, s)
        else:
            super().one(piece, x, w, cy)


# every legend drawn: (markup, its four corners in the photograph's pixels, the key it is on or None), for the test
LEGENDS = []
# the shift legends: (markup, the key below, its side's angle, its ink's points, its lines of the face)
SHIFT = []
# the legends on the keys: (markup, key, angle, its ink's points, the point of the key they are centred on)
PRIMARY = []


def centred(f, key, name, cx, cy, angle, draw):
    """draw(x, y) with its ink's middle, across the angle, on (cx, cy)"""
    lines, legends = len(f.lines), len(LEGENDS)
    sa, ca = math.sin(angle), math.cos(angle)
    f.record = []
    draw(cx, cy)
    v = [-(x - cx) * sa + (y - cy) * ca for x, y in f.record]
    shift = -(min(v) + max(v)) / 2 + CENTRE_NUDGE[0]
    del f.lines[lines:], LEGENDS[legends:]
    f.record = []
    draw(cx - shift * sa, cy + shift * ca)
    PRIMARY.append((name, key, angle, f.record, (cx, cy)))
    f.record = None


def say(f, cx, cy, size, color, markup, bg, weight='Medium', angle=0.0, fit=None, key=None, align='center', tall=1.0, eric=True):
    f.turn = (angle, cx, cy) if angle else None
    run = Lean(f, size, color, bg, weight)
    run.eric_i = eric
    f.tall, f.yscale = ((cy, tall), tall) if tall != 1 else (None, None)
    f.seen = []
    run.draw(cx + (run.width(markup) / 2 if align == 'left' else 0), cy, markup, fit)
    ca, sa = math.cos(-angle), math.sin(-angle)
    local = [((x - cx) * ca - (y - cy) * sa, (x - cx) * sa + (y - cy) * ca) for x, y in f.seen]
    f.seen = None
    xs, ys = [p[0] for p in local], [p[1] for p in local]
    ca, sa = math.cos(angle), math.sin(angle)
    LEGENDS.append((markup, [(cx + x * ca - y * sa, cy + x * sa + y * ca) for x, y in
                             ((min(xs), min(ys)), (max(xs), min(ys)), (max(xs), max(ys)), (min(xs), max(ys)))], key))
    f.turn = f.tall = f.yscale = None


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


# The landscape's own case, in its places (x and its mirror add up to 1148). Its sides are drawn for it: the rubber's is
# one even curve, and the silver's keeps the 33s's waist, as one line that bends evenly in and out again.
WIDE_ACROSS = 1148
WAIST = ((34.5, 27), (34.2, 85), (46.4, 262), (41.5, 385), (57, 600))


def even_line(points):
    """The line x(y) through the points whose direction and bend both change without a step (a natural cubic spline), as
    an open path from the first point to the last, and its slopes there."""
    x, y = [p[0] for p in points], [p[1] for p in points]
    n = len(points)
    h = [b - a for a, b in zip(y, y[1:])]
    # the second derivatives, by elimination
    diagonal, right = [1] + [2 * (h[i - 1] + h[i]) for i in range(1, n - 1)] + [1], [0] * n
    for i in range(1, n - 1):
        right[i] = 6 * ((x[i + 1] - x[i]) / h[i] - (x[i] - x[i - 1]) / h[i - 1])
        if i > 1:
            k = h[i - 1] / diagonal[i - 1]
            diagonal[i] -= k * h[i - 1]
            right[i] -= k * right[i - 1]
    second = [0] * n
    for i in range(n - 2, 0, -1):
        second[i] = (right[i] - h[i] * second[i + 1]) / diagonal[i]
    slopes = [(x[i + 1] - x[i]) / h[i] - h[i] * (2 * second[i] + second[i + 1]) / 6 for i in range(n - 1)]
    slopes.append((x[-1] - x[-2]) / h[-1] + h[-1] * second[-2] / 6)
    return [('M', x[0], y[0])] + [G.sweep(x[i], y[i], slopes[i], x[i + 1], y[i + 1], slopes[i + 1]) for i in range(n - 1)], slopes


def wide_case(f):
    """case() for the landscape: what shows at its sides and its foot, in one curve each"""
    sliced, f.place, f.fine = f.place, None, True
    path = lambda color, commands: f.path(color, [(c, *[n + (Y0 if i % 2 else X0) for i, n in enumerate(v)]) for c, *v in commands])
    other = lambda commands: [(c, *[WIDE_ACROSS - n if i % 2 == 0 else n for i, n in enumerate(v)]) for c, *v in commands]
    foot = lambda low: lambda x, y: ('Q', WIDE_ACROSS / 2, low, x, y)
    # the gray rubber
    side = lambda y: 3.09e-4 * (y - 272) ** 2 - 2.03e-7 * (y - 272) ** 3
    lean = lambda y: 6.18e-4 * (y - 272) - 6.09e-7 * (y - 272) ** 2
    path(RUBBER, G.mirrored_outline(
        [('M', 311, 15), ('Q', 66, 15, 45, 21), ('C', 28, 25.9, side(72) - lean(72) * 28, 44, side(72), 72), G.sweep(side(72), 72, lean(72), side(580), 580, lean(580)),
         ('C', side(580) + lean(580) * 38, 618, 45, 630.6, 95, 632)], WIDE_ACROSS, foot(645)))
    # the silver face: its bright curved top is as in the upright one
    line, slopes = even_line(WAIST)
    x0, y0, x1, y1 = *WAIST[0], *WAIST[-1]
    for color, out in ((RIM + ' texture sheen 4 1 11 signed 90', .9), (FOOT + ' texture sheen 7 1 7 signed 120', 0)):
        left = ([('M', WIDE_ACROSS / 2, -1), ('Q', 215, 5, 49.5, 21), ('Q', x0 + 1, 22, x0, y0)] + line[1:] +
                [('C', x1 + slopes[-1] * 17, y1 + 17, 78, 630.6, 106, 632)])
        path(color, G.mirrored_outline([(c, *[n - out if i % 2 == 0 else n for i, n in enumerate(v)]) for c, *v in left],
                                       WIDE_ACROSS, foot(654)))
    f.place, f.fine = sliced, False
    silver(f)
    f.place, f.fine = None, True
    # the rubber again, over what reaches past the silver's sides, and the rim between them, which thins away to the foot
    rubber = even_line([(x - thin, y) for (x, y), thin in zip(WAIST, (1.7, 1.7, 1.6, 1.3, .9))])[0]
    for color, edge, back in ((RIM, line, ((48, 596), (36, 550), (31, 60), (32.4, y0 + 2))),
                              (RUBBER, rubber, ((47, 604), (32, 552), (28, 60), (31.6, y0 + 3)))):      # (it covers the rim's other edges)
        patch = [('M', *back[-1]), ('L', *edge[0][1:])] + edge[1:] + [('L', *p) for p in back]
        path(color, patch)
        path(color, other(patch))
    f.place, f.fine = sliced, False
    top_light(f)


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
    silver(f)
    # the rubber again, over what reaches past the face's sides
    for side in (1, -1):
        for colour, out in ((RIM, 0), (RUBBER, 2.4)):
            # (the rim thins away towards the foot)
            points = [(C + (x - (out if y < 1000 else 0) - C) * side, y) for x, y in face[:11]]
            inner = 64 if out else 65.5        # (two edges in one place would show a faint seam)
            f.path(colour, [('M', C + (inner - C) * side, 52)] + edge(points) +
                   # (round the foot inside the rubber's own outline, or it would stick out of it)
                   [('L', C + (x - C) * side, y) for x, y in ((80, 1186), (70, 1150), (inner, 1080))])
    top_light(f)


def silver(f):
    f.path(TOP + ' texture sheen 7 1 7 signed 120', [('M', 92, 46), ('Q', 200, 30, C, 24), ('Q', 490, 30, 598, 46),
                                                     ('L', 617, 52), ('L', 618, 61), ('L', 72, 61), ('L', 73, 52)])
    # light silver, bright at the top, a little deeper under the screen and light again round the keys; around the
    # screen the metal is brushed, up and down, faintly
    f.shade(71, 60, 548, 140, TOP, '#d4d3d1', 0, ' texture brushed 90 5 2 33')
    f.shade(71, 200, 548, 200, '#d4d3d1', '#c8c7c5', 0, ' texture brushed 90 5 2 33')
    f.shade(71, 400, 548, 150, '#c8c7c5', KEYPAD, 0, ' texture sheen 7 1 7 signed 120')
    f.shade(71, 550, 548, 540, KEYPAD, FOOT, 0, ' texture sheen 7 1 7 signed 120')


def top_light(f):
    # the light along the rounded top
    for y, a in ((0, 'd0'), (3, '90'), (6, '48')):
        f.path('#ffffff' + a, smooth([(C, 27 + y), (200, 33 + y), (90, 50 + y), (90, 54 + y), (200, 38 + y),
                                      (C, 32 + y), (490, 38 + y), (600, 54 + y), (600, 50 + y), (490, 33 + y)]))


def title(f):
    size = 29                                     # "hp" is only bolder than "33s": one size, one base line
    y = 102.5 - size * .35                        # (the base line, less half a capital)
    say(f, 117.5, y, size, TITLE, 'hp', SILVER, 'Bold', align='left')
    say(f, 156.5, y, size, TITLE, '33s', SILVER, 'Regular', align='left')
    say(f, 231, 121, 27, TITLE, 'scientific calculator', SILVER, 'Regular', fit=227, eric=False)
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


def face_of(corners):
    """the top of a key's cap, inside its outline"""
    cx, cy = centre(corners)
    return [(x + (cx - x) * .085, y + (cy - y) * .06 - 2.2, max(3, r - 2)) for x, y, r in corners]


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
        face = face_of(corners)
        f.shape(top + ' texture sheen 6 1 19 signed 110', face)
        a, b = face[0], face[1]
        for p, q in ((a, face[1]),) if col != 2 else ((a, b), (b, face[2])):
            f.line(p[0] + (q[0] - p[0]) * .12, p[1] + (q[1] - p[1]) * .12 + .9, p[0] + (q[0] - p[0]) * .88,
                   p[1] + (q[1] - p[1]) * .88 + .9, 1.6, light)
        legend(f, key, corners, cx, middle(face, cx, col == 2), top)

    cap(f, [code], draw)
    return hot(f, code, corners)


def along(a, b, x):
    return a[1] + (b[1] - a[1]) * (x - a[0]) / (b[0] - a[0])


def middle(face, x, vee):
    """halfway between the top and the bottom edge of a key's face, at x"""
    if not vee:
        return (along(face[0], face[1], x) + along(face[3], face[2], x)) / 2
    top = along(face[0], face[1], x) if x <= face[1][0] else along(face[1], face[2], x)
    bottom = along(face[5], face[4], x) if x <= face[4][0] else along(face[4], face[3], x)
    return (top + bottom) / 2


def backspace(f, cx, cy):
    """one arrow: head and shaft in one outline"""
    c = 23.8
    f.polygon(WHITE, (cx - .55 * c, cy), (cx - .04 * c, cy - .31 * c), (cx - .04 * c, cy - .12 * c),
              (cx + .58 * c, cy - .12 * c), (cx + .58 * c, cy + .12 * c), (cx - .04 * c, cy + .12 * c),
              (cx - .04 * c, cy + .31 * c))


def legend(f, key, corners, cx, cy, bg):
    """the key's own legend, centred on (cx, cy), the middle of its face"""
    value = key['primary']
    angle = lean(cx)
    code = key['code']

    def turned_by(draw):
        def run(x, y):
            f.turn = (angle, x, y) if angle else None
            draw(x, y)
            f.turn = None
        return run

    def boxed(draw):
        def run(x, y):
            f.seen = []
            turned_by(draw)(x, y)
            drawn(f, value, code)
        return run

    if value in ('yellow', 'blue'):
        shift_key(f, value, corners, cx, cy, bg)
    elif value in OPERATORS:
        centred(f, code, value, cx, cy, angle, boxed(lambda x, y: operator(f, x, y, angle, OPERATORS[value])))
    elif value == '{<-}':
        centred(f, code, value, cx, cy, angle, boxed(lambda x, y: backspace(f, x, y)))
    elif value == '+/\u2212':                              # the photograph's minus sits low
        def both(x, y):
            say(f, x - 7, y - 7 * math.sin(angle), WORD, WHITE, '+/', bg, 'Medium', angle, key=code)
            operator(f, x + 12.5, y + 7.5, angle, '\u2212', WORD, (x, y))
        centred(f, code, value, cx, cy, angle, both)
    elif value == '.':
        centred(f, code, value, cx, cy, angle, boxed(lambda x, y: f.ellipse(x, y, 3.6, 3.6, WHITE)))
    else:
        size = DIGIT if value in tuple('0123456789C') else WORD
        centred(f, code, value, cx, cy, angle,
                lambda x, y: say(f, x, y, size, WHITE, value, bg, 'Medium', angle, key=code))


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
    keep, f.turn = f.turn, (angle, *(about or (cx, cy))) if angle else None
    f.text(cx, cy + ((y0 + y1) / 2 - capital / 2) * size / upm, size, WHITE, sign, 'medium')
    f.turn = keep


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
        x = BAR_AT[code][0]
        y = (along(corners[0], corners[1], x) + along(corners[3], corners[2], x)) / 2
        angle = BAR_LEAN * (1 if x < C else -1)
        centred(f, code, key['primary'], x, y, angle,
                lambda x, y: say(f, x, y, BAR, '#47423f', key['primary'], colour, 'Medium', angle, key=code))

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

def row_over(x, y):
    """the row of the key that a black letter on the plate stands beside or under: the last one that begins above it"""
    lx = 2 * C - x if x > C else x
    lower = 34 if 300 < x < 390 else (lx - 109.5) / 6
    return max([row for row, (top, _) in enumerate(ROWS) if top + lower < y - 6], default=0)


def labels(f, table, move):
    colours = dict(teal=TEAL, purple=PURPLE, ink=INK)
    # on the outer keys the pair's line runs right along the key's edge: a pair with a g stands a little higher
    lifted = {pair_of(x, y) for name, x, y, _, markup in table
              if name != 'ink' and 'g' in markup and (x < 195 or x > 2 * C - 195)}
    for name, x, y, size, markup in table:
        colour = colours[name]
        row = row_over(x, y) if name == 'ink' else (owner(x, y)[0] - DOWN) // 5       # below 0: the keys above the grid
        f.place = move(row)
        if name == 'ink':                              # the black letters beside the keys stand upright
            shown = {'i': '{ii}', '(i)': '{ilp}{ii}{irp}'}.get(markup, markup)
            turn = math.radians(10) * (1 if x < C else -1) if markup in ('SPACE', 'ON') else 0.0
            say(f, x, y, size * (.83 if markup in ('i', '(i)') else .9), colour, shown, SILVER, 'Regular', turn)
            continue
        size = PLATE
        code, cx, cy, angle = place(x, y, size, markup, 1.2 if pair_of(x, y) in lifted else 0.0)
        first = len(f.lines)
        f.record = []
        if markup in ('{todn}', '{toup}'):             # a triangle on (under) a line: the 33s's two statistics marks
            up = 1 if markup == '{toup}' else -1
            low = 5 if up > 0 else 7.5                 # how far under the middle the mark reaches
            foot = size * .35 * PLATE_TALL - low
            mx, my = cx - math.sin(angle) * foot, cy + math.cos(angle) * foot
            f.turn, f.seen = (angle, mx, my), []
            f.polygon(colour, (mx, my - 4.5 * up), (mx - 4.8, my + 5 * up), (mx + 4.8, my + 5 * up))
            f.line(mx - 5, my - 6.5 * up, mx + 5, my - 6.5 * up, 2, colour)
            drawn(f, markup)
            f.turn = None
        elif markup == 'R{up}':                          # the thick arrow beside the R
            say(f, cx - 5, cy - 5 * math.sin(angle), size, colour, 'R', SILVER, PLATE_WEIGHT, angle, tall=PLATE_TALL)
            f.turn, f.seen = (angle, cx, cy), []
            foot = size * .35 * PLATE_TALL
            f.polygon(colour, (cx + 5, cy - 6), (cx + 8.4, cy - 1), (cx + 6.2, cy - 1), (cx + 6.2, cy + foot),
                      (cx + 3.8, cy + foot), (cx + 3.8, cy - 1), (cx + 1.6, cy - 1))
            drawn(f, 'R arrow')
            f.turn = None
        else:
            if markup in ('(', ')'):                   # a little smaller: they reach far under the base line
                down = size * .15 * .35 * PLATE_TALL
                size, cx, cy = size * .85, cx - math.sin(angle) * down, cy + math.cos(angle) * down
            say(f, cx, cy, size, colour, markup, SILVER, PLATE_WEIGHT, angle, tall=PLATE_TALL)
        SHIFT.append((markup, code, angle, f.record, f.lines[first:]))
        f.record = None


def drawn(f, name, key=None):
    """a sign drawn outside a line of legend: its box, for the test"""
    xs, ys = [p[0] for p in f.seen], [p[1] for p in f.seen]
    f.seen = None
    LEGENDS.append((name, [(min(xs), min(ys)), (max(xs), min(ys)), (max(xs), max(ys)), (min(xs), max(ys))], key))


def owner(x, y):
    """the key a shift legend belongs to, the one below it: (its code, x of the column, the top edge's height at x, angle)"""
    mirror = x > C
    lx = 2 * C - x if mirror else x
    col = 0 if x < 195 else 1 if x < 290 else 2 if x < 400 else 3 if x < 495 else 4
    if y < 400:                                    # above the upper keys
        left = BARS[0][0]
        return (1 if mirror else 0), along(left[0], left[1], lx), math.atan(along(left[0], left[1], 1)
                - along(left[0], left[1], 0)) * (-1 if mirror else 1)
    for row, (top, _) in enumerate(ROWS):
        if col == 2:
            slope, height = 6.5 / 47.5, top + 34 + (lx - 297.5) * 6.5 / 47.5
        else:
            slope, height = 1 / 6, top + (lx - 109.5) / 6
        if height > y:
            return DOWN + 5 * row + col, height, math.atan(slope) * (-1 if mirror else 1)
    raise ValueError((x, y))


def pair_of(x, y):
    """which pair of keys the legend at (x, y) belongs to"""
    code = owner(x, y)[0]
    if code < DOWN:
        return code
    row, col = divmod(code - DOWN, 5)
    return row, (0, 0, 1, 2, 2)[col], x > C


def place(x, y, size, name, lift=0.0):
    """where a shift legend's capitals are centred so that it stands on its pair's base line: (key, x, y, angle)"""
    code, height, angle = owner(x, y)
    base = height - (BASE + lift) / math.cos(angle) + NUDGE.get(name, 0)
    half = size * .35 * PLATE_TALL
    return code, x + math.sin(angle) * half, base - math.cos(angle) * half, angle


def data(name):
    with open(os.path.join(HERE, '..', 'data', name), encoding='utf-8') as file:
        return [line.rstrip('\n').split('\t') for line in file if line.strip() and not line.startswith('#')]


def keys():
    rows = data('keys-face.tsv')
    return [dict(code=int(row[0]), primary=row[1]) for row in rows[1:]]


def plate_labels():
    return [(colour, float(x), float(y), float(size), markup) for colour, x, y, size, markup in data('labels-face.tsv')[1:]]


# The two layouts: the size, the place of the case (its middle stretched; None: as it is drawn), how far the title, the
# screen, the keys above the grid and each row of the grid move. The landscape has the screen, the directional key and
# the first two rows on the left, a little further apart than on the calculator, so that they end level with the other
# six rows beside them. `compact`: the silver plate alone, without the case and the title: its size, its case, and how
# far the screen and the keys then move.
# Compact's own plate waits off the face, `park` from its place.
LAYOUTS = {
    'tall': dict(size=SIZE, case=None, title=(0, 0), screen=(0, 0), bars=(0, 0), rows=((0, 0),) * 8,
                 compact=dict(size=(538, 1052), park=(740, 0), case=(((82, -5), (540, 543)), ((40, -5), (1140, 1057))),
                              screen=(-42, -113), keys=(-42, -125))),
    'wide': dict(size=(1148, 645),
                 case=(((30, 30), (51, 42), (130, 126), (492, 1022), (571, 1106), (592, 1118)), ((60, 60), (1100, 555))),
                 title=(526, -31), screen=(0, -70), bars=(0, -68), rows=((0, -62), (0, -56)) + ((526, -541),) * 6,
                 compact=dict(size=(1056, 591), park=(0, 740), case=(((82, -5), (540, 1061)), ((40, -5), (1140, 596))),
                              screen=(-42, -43), keys=(-42, -43))),
}


def face(layout='tall'):
    L = LAYOUTS[layout]
    small = L['compact']
    move = lambda off: G.moved(*off) if layout != 'tall' else None
    crop, actions = G.compact_view(small['size'], SCALE, {
        'plate': (-small['park'][0], -small['park'][1]), 'screen': small['screen'], 'keys': small['keys']}, ('case', 'title'))
    del LEGENDS[:], SHIFT[:], PRIMARY[:]
    f = Turned()
    x, y, w, h = (GLASS[0] - X0 + L['screen'][0]) * SCALE, (GLASS[1] - Y0 + L['screen'][1]) * SCALE, GLASS[2] * SCALE, GLASS[3] * SCALE
    head = ['face 1', '# HP 33s: our own drawing of the calculator.',
            '# Generated by tools/gen_face_33s.py: edit that, not this file.',
            'size %d %d' % (L['size'][0] * SCALE, L['size'][1] * SCALE), 'aspect free', crop, 'background #00000000']
    head += ['font %s "PrimeJost-%s.ttf"' % (name, style) for name, style in (('regular', 'Regular'), ('medium', 'Medium'),
                                                                             ('bold', 'Bold'))]
    f.group('screen', head)
    head += ['display %d %d %d %d %s %s' % (x, y, w, h, S35.PAPER, S35.LCD_INK), 'matrix %d %d' % (w // 2, h // 2)]
    f.group('case')
    f.place = G.sliced(*L['case']) if L['case'] else None
    (wide_case if L['case'] else case)(f)
    f.group('plate')
    f.place = G.parked(G.sliced(*small['case']), small['park'])
    case(f)
    f.group('title')
    f.place = move(L['title'])
    title(f)
    f.group('screen')
    f.place = move(L['screen'])
    screen(f)
    f.group('keys')
    f.place = move(L['bars'])
    pad(f)
    hot_keys = ['compact-group keys']
    for key in keys():
        f.place = move(L['bars'] if key['code'] < DOWN else L['rows'][(key['code'] - DOWN) // 5])
        hot_keys.append(bar_key(f, key['code'], key) if key['code'] < DOWN else grid_key(f, key['code'], key))
    f.place = move(L['bars'])
    hot_keys += arrows(f)
    labels(f, plate_labels(), lambda row: move(L['rows'][row] if row >= 0 else L['bars']))
    return G.joined('\n'.join(head + hot_keys + f.lines + actions) + '\n')


if __name__ == '__main__':
    for name, layout in (('33s', 'tall'), ('33s-wide', 'wide')):
        with open(os.path.join(sys.argv[1], name + '.face'), 'w', encoding='utf-8', newline='\n') as file:
            file.write(face(layout))
