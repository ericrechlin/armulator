#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Write the faces of the HP 30b and HP 20b: our own drawings of the two calculators.

    python3 -B tools/gen_face.py faces

Positions are in the pixels of one product photograph of each calculator (30b: 637 by 1229, 20b:
1123 by 2177), times SCALE.  Legends and key codes come from data/keys-30b.tsv and keys-20b.tsv.
Faces: 30b.face, 30b-overlay.face (with the stick-on programming-key labels) and 20b.face.
"""
import csv
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'hp39gii', 'tools', 'face'))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'prime', 'faces', 'tools'))
import symbols as S  # noqa: E402  (the HP Prime face's drawn signs)

# The glass as the page paints it, in the LCD maker's units (page/model.js), and where a unit
# of it falls in the 20b photograph: the digits and annunciators there give both numbers.
GLASS = (280, 450, 1755, 465)
UNIT, ORIGIN = .501, (-26, 94)
WINDOW_20B = (113, 292, 894, 291)
PAPER, LCD_INK = '#bccbae', '#141a12'
# What the programming overlay writes over the top four rows of keys, by visual_slot.  A row of
# five wide keys counts its own slots; "Black S" is printed on the calculator itself.
OVERLAY = (
    {0: '?=', 1: '?≠', 2: '?<', 3: '?≤', 4: '?≥', 5: '?>'},
    {0: 'GOTO', 1: 'GOTOT', 2: 'GOTOF', 4: 'LBL', 5: 'STOP'},
    {0: 'DISP', 2: 'R/S', 3: 'DSE', 4: 'ISG'},
    {1: 'CALL', 2: 'RETURN', 3: 'MSG', 4: 'SOLVE'},
)

MODELS = {
    '30b': dict(
        scale=2, size=(637, 1229), title='HP 30b Business Professional',
        rows=(399, 502, 639, 743, 847, 951, 1055), height=67,
        six=(99, 187, 275.5, 363.5, 451.5, 539), six_width=68,
        five=(111.5, 216, 320, 423.5, 527.5), five_width=87,
        front=.42, window=(62, 152, 514, 170), white='#f2f2ee', blue='#7cb8f4', bar=('#7cc6f8', '#2a78bd'),
        keys=dict(well=('#1c1a1a', '#2c2a2a', '#161414'),
                  up=dict(cap='#3f3d3e', high='#5e5c5d', left='#1c1a1b', right='#555354', front='#232122'),
                  down=dict(cap='#3b393a', high='#585657', left='#1b191a', right='#4d4b4c', front='#272526'))),
    '20b': dict(
        scale=1, size=(1123, 2177), title='HP 20b Business Consultant',
        rows=(714, 896, 1138, 1319, 1502, 1686, 1869), height=111,
        six=(176, 330, 484.5, 638.5, 793, 947), six_width=112,
        five=(196, 378.5, 562, 745, 927.5), five_width=145,
        front=.42, window=WINDOW_20B, white='#eceae8', blue='#9fc0d8', bar=('#a9c8d6', '#93b3c4'),
        keys=dict(well=('#07070a', '#16171e', '#06060a'),
                  up=dict(cap='#2b2c37', high='#4c4d5b', left='#111218', right='#3c3d49', front='#15161d'),
                  down=dict(cap='#282933', high='#474856', left='#101117', right='#373844', front='#191a21'))),
}


class Face:
    """Lines of a face file, taking photo pixels."""

    def __init__(self, scale):
        self.scale, self.lines, self.when = scale, [], ''

    def n(self, value):
        return '%g' % round(value * self.scale, 2)

    def box(self, x, y, w, h):
        return ' '.join(map(self.n, (x, y, w, h)))

    def add(self, line):
        self.lines.append(self.when + line)

    def rect(self, x, y, w, h, radius=0, paint='', clauses=''):
        self.add('rect %s%s %s%s' % (self.box(x, y, w, h), ' radius ' + self.n(radius) if radius else '', paint, clauses))

    def fill(self, x, y, w, h, color, radius=0):
        self.rect(x, y, w, h, radius, 'fill ' + color)

    def shade(self, x, y, w, h, top, bottom, radius=0, clauses=''):
        self.rect(x, y, w, h, radius, 'gradient %s %s' % (top, bottom), clauses)

    def across(self, x, y, w, h, left, right, radius=0, clauses=''):
        self.shade(x, y, w, h, left, right, radius, ' horizontal' + clauses)

    def ellipse(self, cx, cy, rx, ry, color):
        self.add('ellipse %s fill %s' % (self.box(cx - rx, cy - ry, 2 * rx, 2 * ry), color))

    def path(self, color, commands):
        """commands: ('M', x, y), ('L', x, y), ('Q', cx, cy, x, y) and ('C', x1, y1, x2, y2, x, y);
        a long path goes on "path+" lines, which belong to the same key state"""
        rows, row = [], []
        for command, *numbers in commands:
            word = [command] + [self.n(v) for v in numbers]
            if len(row) + len(word) > 100:
                rows, row = rows + [row], []
            row += word
        rows.append(row)
        for i, row in enumerate(rows):
            self.lines.append('%s %s' % ('path+' if i else self.when + 'path ' + color, ' '.join(row)))

    def polygon(self, color, *points):
        self.path(color, [('M' if not i else 'L', *p) for i, p in enumerate(points)])

    def line(self, x1, y1, x2, y2, width, color):
        self.add('line %s %s %s' % (' '.join(map(self.n, (x1, y1, x2, y2))), self.n(width), color))

    def text(self, x, y, size, color, value, weight='medium', align='center'):
        """y is the middle of the capitals; `self.yscale` stretches the type (a pressed key's front)"""
        self.add('text %s %s %s %s %s %s%s "%s"' % (
            self.n(x), self.n(y), self.n(size), color, align, '' if weight == 'regular' else weight,
            ' yscale %g' % self.yscale if getattr(self, 'yscale', None) else '', value))


def advance(value, weight='Medium'):
    """The width of a line of our font, per unit of size."""
    from fontTools.ttLib import TTFont
    font = TTFont(os.path.join(HERE, '..', 'faces', 'PrimeJost-%s.ttf' % weight))
    cmap, metrics = font.getBestCmap(), font['hmtx']
    return sum(metrics[cmap[ord(c)]][0] for c in value) / font['head'].unitsPerEm


# ---- signs the font lacks, and ones the calculator draws its own way --------

def symbol(f, shapes, cx, cy, height, color, bg, width=None, at='center'):
    """one of the Prime face's drawn signs, kept in proportion, `height` tall, centred on (cx, cy)
    (`at` 'left' or 'right': that edge is at cx)"""
    a, b, c, d = S.box_of(shapes)
    k = height / (d - b) if width is None else None
    kx = width / (c - a) if width else k
    ky = k if k else kx
    w = (c - a) * kx
    left = cx - (w / 2 if at == 'center' else 0 if at == 'left' else w)
    fx = lambda v: left + (v - a) * kx
    fy = lambda v: cy - height / 2 + (v - b) * ky if k else cy - (d - b) * ky / 2 + (v - b) * ky
    for shape in S.mapped(shapes, fx, fy, min(kx, ky)):
        ink = color if shape[1] == 'ink' else bg
        if shape[0] == 'path':
            commands = []      # one path: a letter's counter is a contour inside it
            for contour in shape[2]:
                commands.append(('M', *contour[0][:2]))
                for q in contour[1:]:
                    commands.append(('Q', q[0], q[1], *q[2]) if len(q) == 3 else ('L', *q))
            f.path(ink, commands)
        elif shape[0] == 'rect':
            x, y, w2, h2, r = shape[2:]
            f.fill(x, y, w2, h2, ink, r)
        elif shape[0] == 'ellipse':
            x, y, w2, h2 = shape[2:6]
            f.ellipse(x + w2 / 2, y + h2 / 2, w2 / 2, h2 / 2, ink)
        else:
            f.line(*shape[2:], ink)


def _sign_variants():
    """The Prime's √ with a longer bar over it, and its +/- with the minus at the height of the plus's bar."""
    sqrt = [S.path(S._r, 'M 1470 310 Q 1490 280 1540 282 L 1600 290 L 1680 500 L 1840 130 Q 1880 90 1955 110 '
                         'L 2330 110 Q 2350 140 2320 165 L 1885 180 L 1700 610 Q 1665 650 1615 630 L 1525 370 '
                         'Q 1510 345 1475 340 L 1470 310')]
    chs = [shape if not (shape[0] == 'rect' and shape[3] > 1590) else
           ('rect', 'ink', shape[2], 1581.9, shape[4], shape[5], shape[6]) for shape in S.CHS]
    return sqrt, chs


SQRT_LONG, CHS_RAISED = _sign_variants()


def triangle(f, cx, cy, w, h, color, way):
    """the arrowhead of the Prime face's Sto arrow (a plain triangle), pointing up, down or left"""
    pts = {'up': ((-w / 2, h / 2), (0, -h / 2), (w / 2, h / 2)), 'down': ((-w / 2, -h / 2), (w / 2, -h / 2), (0, h / 2)),
           'left': ((w / 2, -h / 2), (-w / 2, 0), (w / 2, h / 2))}[way]
    f.polygon(color, *[(cx + px, cy + py) for px, py in pts])


def legend(f, x, y, size, color, value, bg='#202020'):
    """A key legend centred on (x, y); `size` is the type size, a capital is about .7 of it."""
    cap = size * .7
    sym = lambda shapes, cx, cy, height, **kw: symbol(f, shapes, cx, cy, height, color, bg, **kw)
    if value in ('up', 'down'):
        triangle(f, x, y, cap * 1.15, cap * .62, color, value)
    elif value == '<-':
        f.rect(x - cap * .2, y - cap * .12, cap * .85, cap * .24, 0, 'fill ' + color)    # the bar starts at the head's base
        triangle(f, x - cap * .45, y, cap * .5, cap * .75, color, 'left')
    elif value == '/':
        f.fill(x - cap * .5, y - cap * .09, cap * 1.0, cap * .18, color, cap * .03)
        for dy in (-.36, .36):
            f.ellipse(x, y + cap * dy, cap * .11, cap * .11, color)
    elif value == '*':
        for way in (1, -1):
            f.line(x - cap * .36, y - cap * .36 * way, x + cap * .36, y + cap * .36 * way, cap * .19, color)
    elif value == '-':
        f.fill(x - cap * .5, y - cap * .1, cap * 1.0, cap * .2, color, cap * .04)
    elif value == '+':
        f.fill(x - cap * .5, y - cap * .1, cap * 1.0, cap * .2, color, cap * .04)
        f.fill(x - cap * .1, y - cap * .5, cap * .2, cap * 1.0, color, cap * .04)
    elif value == '=':
        sym(S.EQUALS, x, y, cap * .62)
    elif value == '.':
        sym(S.DOT, x, y + cap * .38, cap * .34)
    elif value == 'sqrt':
        sym(SQRT_LONG, x, y, cap * 1.2)
    elif value == '+/-':
        sym(CHS_RAISED, x, y, cap * 1.05)
    elif value == '(':
        sym(S.LPAREN, x - cap * .5, y, cap * 1.25)
        triangle(f, x + cap * .68, y + cap * .22, cap * .5, cap * .38, color, 'down')
        f.fill(x + cap * .68 - cap * .06, y - cap * .3, cap * .12, cap * .55, color)
    elif value in (')', ')x'):
        sym(S.RPAREN, x - cap * .6, y, cap * 1.25)
        sym(S.SHUFFLE, x + cap * .6, y + cap * .1, cap * .8)
    elif value == 'e^x':
        sym(S.E, x - cap * .3, y + cap * .08, cap * .82)
        sym(S.X, x + cap * .62, y - cap * .3, cap * .48)
    elif value == 'x^2':
        sym(S.X, x - cap * .25, y + cap * .08, cap * .8)
        sym(S.TWO, x + cap * .55, y - cap * .3, cap * .5)
    elif value == 'y^x':
        sym(S.Y, x - cap * .25, y + cap * .08, cap * 1.05)
        sym(S.X, x + cap * .6, y - cap * .3, cap * .48)
    elif value == '1/x':
        sym(S.ONE, x - cap * .7, y, cap * .85)
        sym(S.SLASH, x - cap * .1, y, cap * 1.1)
        sym(S.X, x + cap * .55, y + cap * .05, cap * .8)
    elif value in ('nPr', 'nCr'):
        # n and r a little below the line, the capital between them
        weight, name = 'Medium', 'medium'
        small = size * .8
        parts = ((value[0], small, y + size * .08), (value[1], size, y), (value[2], small, y + size * .08))
        total = sum(advance(c, weight) * sz for c, sz, _ in parts)
        k = min(1, (f.key_width - 6) / total)
        left = x - total * k / 2
        for c, sz, py in parts:
            f.text(left, py, sz * k, color, c, name, 'left')
            left += advance(c, weight) * sz * k
    else:
        weight = 'bold' if color == f.white else 'medium'
        width = advance(value, 'Bold' if color == f.white else 'Medium') * size
        f.text(x, y, size * min(1, (f.key_width - 6) / width), color, value, weight)


def overlay_sign(f, x, y, size, color, value):
    """The overlay's "?≠", "?≤" and "?≥", which the font cannot write."""
    if value[-1] not in '≠≤≥':
        f.text(x, y, size, color, value)
        return
    u = size / 20
    left = x - advance('?=') * size / 2
    f.text(left, y, size, color, '?', align='left')
    cx, mid, stroke = left + advance('?') * size + 6 * u, y, 1.9 * u
    if value[-1] == '≠':
        for dy in (-3, 3):
            f.line(cx - 5 * u, mid + dy * u, cx + 5 * u, mid + dy * u, stroke, color)
        f.line(cx - 3 * u, mid + 8 * u, cx + 3 * u, mid - 8 * u, stroke, color)
    else:
        s = 1 if value[-1] == '≤' else -1
        f.line(cx + 5 * u * s, mid - 8 * u, cx - 5 * u * s, mid - 3 * u, stroke, color)
        f.line(cx - 5 * u * s, mid - 3 * u, cx + 5 * u * s, mid + 2 * u, stroke, color)
        f.line(cx - 5 * u, mid + 6 * u, cx + 5 * u, mid + 6 * u, stroke, color)


# ---- the badge and the window -----------------------------------------------

EMBLEM = (812, 86, 155, 98)     # the plate's box in the lines of data/emblem.face


def emblem(f, x, y, w, h, colors):
    """The HP emblem as the Emu48+ 50g face draws it (data/emblem.face): its lines as they are, moved and
    scaled into the box (x, y, w, h), with `colors` for the ones it names."""
    ex, ey, ew, eh = EMBLEM
    k = w / ew
    fx, fy = lambda v: (v - ex) * k + x, lambda v: (v - ey) * k + y
    kx = f.scale
    num = lambda v: '%g' % round(v * kx, 3)
    with open(os.path.join(HERE, 'data', 'emblem.face'), encoding='utf-8') as file:
        lines = [line.split() for line in file if not line.startswith('#') and line.strip()]
    for words in lines:
        out = [words[0]]
        if words[0] == 'rect':
            rx, ry, rw, rh = map(float, words[1:5])
            out += [num(fx(rx)), num(fy(ry)), num(rw * k), num(rh * k)]
            rest = words[5:]
            while rest:
                if rest[0] == 'radius':
                    out += ['radius', num(float(rest[1]) * k)]
                    rest = rest[2:]
                elif rest[0] in ('gradient', 'fill'):
                    n = 3 if rest[0] == 'gradient' else 2
                    out += [rest[0]] + [colors.get(c, c) for c in rest[1:n]]
                    rest = rest[n:]
                else:
                    out.append(rest[0])
                    rest = rest[1:]
        else:
            i = 1
            if words[0] == 'path':
                out.append(colors.get(words[1], words[1]))
                i = 2
            while i < len(words):
                out.append(words[i])
                nums = {'M': 2, 'L': 2, 'Q': 4, 'C': 6}[words[i]]
                for j in range(nums):
                    v = float(words[i + 1 + j])
                    out.append(num(fx(v) if j % 2 == 0 else fy(v)))
                i += 1 + nums
        f.lines.append(' '.join(out))


def display_box(window):
    """Where the page's picture of the glass goes in a face's window."""
    k = window[2] / WINDOW_20B[2]
    x = ORIGIN[0] + GLASS[0] * UNIT - WINDOW_20B[0]
    y = ORIGIN[1] + GLASS[1] * UNIT - WINDOW_20B[1]
    return window[0] + x * k, window[1] + y * k, GLASS[2] * UNIT * k, GLASS[3] * UNIT * k


# ---- the two cases ------------------------------------------------------------

# A gradient of 8-bit steps shows as columns where it is shallow: a speckle of one level either way hides them.
DITHER = ' texture sheen 1 1 %d signed 140'


def _mix(c1, c2, t):
    a, b = [[int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in (c1, c2)]
    return '#%02x%02x%02x' % tuple(round(p + (q - p) * t) for p, q in zip(a, b))


def two_radii(f, x, y, w, h, top, bottom, rtop, rbottom, solid=False, mid=.5):
    """A rounded sheet whose bottom corners are rounder than its top ones, shading from `top` to `bottom`
    (a face rect has one radius: two overlapping rects, each shading its share)."""
    at = lambda v: _mix(top, bottom, (v - y) / h)
    cut = y + h * mid
    lower = cut - rbottom
    if solid:
        f.fill(x, lower, w, y + h - lower, top, rbottom)
        f.fill(x, y, w, cut + rtop - y, top, rtop)
        return
    f.shade(x, lower, w, y + h - lower, at(lower), bottom, rbottom)
    f.shade(x, y, w, cut + rtop - y, top, at(cut + rtop), rtop)


def across_two_radii(f, x, y, w, h, left, right, rtop, rbottom, clauses='', mid=.5):
    """The same for a sheet shading from left to right: its colours do not change down it, so the two
    rects, each rounding its own end, meet without a seam."""
    cut = y + h * mid
    lower = cut - rbottom
    f.across(x, lower, w, y + h - lower, left, right, rbottom, clauses)
    f.across(x, y, w, cut + rtop - y, left, right, rtop, clauses)


def rounded_path(x, y, w, h, rtop, rbottom, clockwise=True):
    """The outline of a rounded rect (its top corners rtop, its bottom corners rbottom) as path commands."""
    k = .5523
    pts = [('M', x + rtop, y), ('L', x + w - rtop, y),
           ('C', x + w - rtop + k * rtop, y, x + w, y + rtop - k * rtop, x + w, y + rtop),
           ('L', x + w, y + h - rbottom),
           ('C', x + w, y + h - rbottom + k * rbottom, x + w - rbottom + k * rbottom, y + h, x + w - rbottom, y + h),
           ('L', x + rbottom, y + h),
           ('C', x + rbottom - k * rbottom, y + h, x, y + h - rbottom + k * rbottom, x, y + h - rbottom),
           ('L', x, y + rtop),
           ('C', x, y + rtop - k * rtop, x + rtop - k * rtop, y, x + rtop, y)]
    if clockwise:
        return pts
    # the same outline the other way round
    out, here = [('M', x + rtop, y)], (x + rtop, y)
    out += [('C', x + rtop - k * rtop, y, x, y + rtop - k * rtop, x, y + rtop), ('L', x, y + h - rbottom),
            ('C', x, y + h - rbottom + k * rbottom, x + rbottom - k * rbottom, y + h, x + rbottom, y + h),
            ('L', x + w - rbottom, y + h),
            ('C', x + w - rbottom + k * rbottom, y + h, x + w, y + h - rbottom + k * rbottom, x + w, y + h - rbottom),
            ('L', x + w, y + rtop),
            ('C', x + w, y + rtop - k * rtop, x + w - rtop + k * rtop, y, x + w - rtop, y), ('L', x + rtop, y)]
    return out


def case_30b(f):
    """black surround, brushed steel front"""
    # The bottom corners are rounded to run beside the steel front's (radius 44, 27 in from the side):
    # 71 there, so the corner is as thick, along the diagonal, as the side.
    # The case is the 20b's grey (the same colours as case_20b's two outer sheets).
    two_radii(f, 0, 0, 637, 1229, '#666e82', '#4a5062', 36, 71)
    two_radii(f, 4, 4, 629, 1221, '#5b6276', '#5b6276', 32, 67, solid=True)
    # The steel, in bands as the light falls on it: (top, its colour), each brushed across.
    bands = ((22, '#dddad7'), (150, '#e4e4e2'), (340, '#c4c4c6'), (400, '#999a9f'), (480, '#858992'),
             (600, '#90939d'), (720, '#bcbdc1'), (830, '#a9a9ab'), (935, '#e6e6e7'), (1040, '#eae9e9'),
             (1135, '#d3d1cc'))
    f.shade(27, 22, 583, 100, bands[0][1], bands[1][1], 32)
    f.shade(27, 80, 583, 42, _mix(bands[0][1], bands[1][1], (80 - 22) / 100), bands[1][1])     # its lower corners are square
    for i, ((top, color), (bottom, under)) in enumerate(zip(bands[1:], bands[2:])):
        f.shade(27, top - 40 if i == 0 else top, 583, bottom - top + (40 if i == 0 else 0), color, under,
                clauses=' texture brushed 0 %d 2 %d' % (16 if 340 <= top < 935 else 9, 11 + i))
    f.shade(27, 1088, 583, 110, '#e2e0de', '#8f867e', 44)     # the front turns under
    # The front's sides turn away from the light: along each edge a soft gradient, smooth to its end, rounded
    # at its ends as the front is.
    # (square-ended: what pokes past the front's rounded corners is dark on the black surround)
    f.across(27, 22, 30, 1176, '#22202078', '#22202000', 0, DITHER % 11)
    f.across(580, 22, 30, 1176, '#22202000', '#22202080', 0, DITHER % 12)
    # The surround again, as a frame round the steel: what the side shading pokes past the steel's rounded
    # corners is covered by it.
    f.path('#5b6276', rounded_path(5.5, 5.5, 626, 1218, 30.5, 64.5) + rounded_path(27, 22, 583, 1176, 32, 44, False))
    f.shade(50, 27, 537, 24, '#f4f2ee', '#f4f2ee00', 12)     # the highlight along the top edge
    f.fill(57, 53, 524, 1.5, '#8a888650', 1)
    # the badge
    emblem(f, 467, 61, 100, 100 * 98 / 155, {      # white plate, black disc, as in the photograph
        '#121215': '#262424', '#535355': '#4a4848', '#252527': '#141214', '#f3f0ed': '#fcfcfd',
        '#a6a5a7': '#dedee0', '#f5f3f1': '#fdfdfe', '#77777a': '#8c8c90', '#262628': '#141214'})
    title = 'HP 30b Business Professional'
    f.text(80, 89, (429 - 80) / advance(title, 'Regular'), '#383436', title, 'regular', 'left')
    # the window
    f.fill(58, 148, 522, 178, '#f2f1ee90', 14)
    # The page's glass reaches 1.3 left of the paper, over the frame, and shows as a thin frame beside it but
    # a thick one above and below it: the paper begins where the glass does, square as the glass is.
    gx = display_box(MODELS['30b']['window'])[0]
    f.fill(gx - 3, 150, 577 - gx + 3, 174, '#1b191a', 13)
    f.fill(gx, 156, 574 - gx, 165, PAPER, 7)
    f.shade(gx, 156, 574 - gx, 9, '#00000050', '#00000000', 4)


def case_20b(f):
    """blue-grey surround, glossy black front with a slanting reflection"""
    # The case is the 30b's shape, scaled (1.76 times): the same rounded corners, the same thin edge at the top.
    two_radii(f, 0, 0, 1123, 2177, '#666e82', '#4a5062', 63, 125)
    two_radii(f, 7, 7, 1109, 2163, '#5c6478', '#596074', 56, 118)
    across_two_radii(f, 38, 30, 1046, 2087, '#8a8b9e', '#3a3d4a', 65, 87, DITHER % 13)
    two_radii(f, 47, 39, 1030, 2069, '#111215', '#121316', 56, 78)      # the plate: its corners run beside the case's
    # The reflection: soft slanting sheets, one over another, over the lower right.
    for step in range(30):
        d = step * 7
        f.path('#8a8ca408' if step < 22 else '#8a8ca40d', [
            ('M', 1077, 930 + d * 1.6), ('C', 860 + d * .4, 1180 + d, 600 + d, 1640 + d * .6, 390 + d * 1.5, 1990),
            ('L', 1077, 1990)])
    f.shade(47, 1700, 1030, 290, '#12131600', '#121316ff')     # the reflection dims toward the foot, not ending in a block
    # The light down the left side. A rounded sheet takes the plate's corners (its radius), and a square one
    # carries the same shading on from the middle of it, so nothing shows of the sheet's own corners.
    light, plate = '#3c3d4b', '#111215'
    across_two_radii(f, 47, 39, 106, 2069, light, _mix(light, plate, 106 / 106), 56, 78, DITHER % 14)
    f.across(100, 39, 53, 2069, _mix(light, plate, 53 / 106), plate, 0, DITHER % 15)
    f.shade(47, 39, 1030, 289, '#43454f', '#11121500', 56)   # the light on the top edge: long, so its lower corners do not show
    # the badge
    emblem(f, 826, 126, 170, 170 * 98 / 155, {     # silver plate, black disc
        '#121215': '#34363f', '#535355': '#5a5c66', '#252527': '#101013', '#f3f0ed': '#f3f3f5',
        '#a6a5a7': '#b3b4bc', '#f5f3f1': '#f4f4f6', '#77777a': '#80818c', '#262628': '#101013'})
    title = 'HP 20b Business Consultant'
    f.text(143, 176, (662 - 143) / advance(title), '#f1f0ee', title, 'medium', 'left')
    # the window
    f.fill(103, 281, 916, 313, '#2b2d36', 18)
    gx = display_box(WINDOW_20B)[0]
    f.fill(gx - 6, 286, 1015 - gx + 6, 303, '#050507', 14)
    f.fill(gx, 292, 1007 - gx, 291, PAPER, 12)
    f.shade(gx, 292, 1007 - gx, 14, '#00000058', '#00000000', 6)


# ---- keys -------------------------------------------------------------------

def keys(model):
    name = os.path.join(HERE, '..', 'data', 'keys-%s.tsv' % model)
    with open(name, encoding='utf-8') as file:
        rows = csv.DictReader((line for line in file if not line.startswith('#')), delimiter='\t')
        return [{k: int(v) if k in ('column', 'row', 'visual_row', 'visual_slot', 'width') else v or ''
                 for k, v in row.items()} for row in rows]


def u_of(m):
    """one photo pixel of the 30b, in this photo's"""
    return m['height'] / 67


def key_box(m, key):
    y, h = m['rows'][key['visual_row']], m['height']
    centers, w = (m['six'], m['six_width']) if key['visual_row'] < 3 else (m['five'], m['five_width'])
    left = centers[key['visual_slot']] - w / 2
    if key['width'] > 1:
        w = centers[key['visual_slot'] + key['width'] - 1] + w / 2 - left
    return left, y, w, h


def draw_key(f, m, model, key):
    """A Voyager key, as the Nonpareil+ Voyager faces draw it (the HP-15C's, measured from its Lite page and
    face): a well; the cap, with a light line along its top and a dark and a light line down its
    sides; and on the cap's lower part the front, which carries the shifted legend. A pressed key slides
    up by its travel (the face's own press) while its cap and front stay fixed at the bottom, so they
    grow upward. Every size is the 15C's, scaled by the key's height (72 there); the front is as much of
    the key as the photograph shows."""
    x, y, w, h = key_box(m, key)
    u = h / 72
    code = key['column'] * 6 + key['row']
    travel = 3 * u
    well_top, well_bottom, well_edge = m['keys']['well']
    f.rect(x - 4 * u, y - 4 * u, w + 8 * u, h + 8 * u, 10 * u, 'gradient %s %s' % (well_top, well_bottom),
           ' stroke %s %s' % (well_edge, 1.5 * u))
    band = m['front'] * h
    f.key_width, f.white = w, m['white']
    cx = x + w / 2
    for state in (0, 1):
        c = m['keys']['down' if state else 'up']
        f.when = 'when key %d %d ' % (code, state)
        f.fill(x, y, w, h + state * travel, c['cap'], 7 * u)
        f.fill(x + u, y + 2 * u, w - 2 * u, 2.5 * u, c['high'], 1.5 * u)
        f.fill(x + u, y + 3 * u, 1.53 * u, h - 6 * u, c['left'], .7 * u)
        f.fill(x + w - 2.53 * u, y + 3 * u, 1.53 * u, h - 6 * u, c['right'], .7 * u)
        f.fill(x + u, y + h - band, w - 2 * u, band + state * travel, c['front'], 4 * u)
        size = h * .39
        f.yscale = 1.095 if state else None                  # the front's type stretches with it
        front_y = y + h - band / 2 + state * .75 * u
        if key['primary'] == 'shift':
            f.shade(x + w * .12, front_y - h * .12, w * .76, h * .24, *m['bar'], radius=3 * u)
        elif key['shifted']:
            legend(f, cx, front_y, size * .84, m['blue'], key['shifted'], c['front'])
        f.yscale = None
        if key['primary'] != 'shift':
            legend(f, cx, y + h * .34, size, m['white'], key['primary'], c['cap'])
    f.when = ''
    return 'key %d %s cover %s travel %s' % (
        code, f.box(x, y, w, h),
        f.box(x - 14 * u, y - 20 * u, w + 28 * u, h + 36 * u), f.n(-travel))


def face(model, overlay=False):
    m = MODELS[model]
    f = Face(m['scale'])
    head = ['face 1',
            '# HP %s%s: our own drawing of the calculator.' % (model, ' with the programming overlay' if overlay else ''),
            '# Generated by tools/gen_face.py: edit that, not this file.',
            'size %d %d' % (m['size'][0] * m['scale'], m['size'][1] * m['scale']),
            'aspect free', 'background #00000000']
    head += ['font %s "PrimeJost-%s.ttf"' % (name, style)
             for name, style in (('regular', 'Regular'), ('medium', 'Medium'), ('bold', 'Bold'))]
    # The face engine wants a dot matrix that divides the display into whole pixels.
    x, y, w, h = (v * m['scale'] for v in display_box(m['window']))
    w, h = 2 * round(w / 2), 2 * round(h / 2)
    head += ['display %d %d %d %d %s %s' % (round(x), round(y), w, h, PAPER, LCD_INK),
             'matrix %d %d' % (w // 2, h // 2)]
    (case_30b if model == '30b' else case_20b)(f)
    hot = []
    table = keys(model)
    for key in table:
        hot.append(draw_key(f, m, model, key))
        if key['tertiary']:
            x, y, w, h = key_box(m, key)
            f.text(x + w / 2, y - 14, 19.5 * u_of(m), '#1d1a1b', key['tertiary'])
    if overlay:
        for key in table:
            row = key['visual_row']
            value = OVERLAY[row].get(key['visual_slot']) if row < len(OVERLAY) else None
            if value:
                x, y, w, h = key_box(m, key)
                overlay_sign(f, x + w / 2, y - (12 if row == 0 else 14), 19.5, '#1d1a1b', value)
    return '\n'.join(head + hot + f.lines) + '\n'


if __name__ == '__main__':
    for name, model, overlay in (('30b', '30b', False), ('30b-overlay', '30b', True), ('20b', '20b', False)):
        with open(os.path.join(sys.argv[1], name + '.face'), 'w', encoding='utf-8', newline='\n') as file:
            file.write(face(model, overlay))
