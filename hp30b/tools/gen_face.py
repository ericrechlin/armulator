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
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'hp39gii', 'tools', 'face'))
from roundel import ROUNDEL  # noqa: E402  (the HP logo, the same outline as on the other faces)

# The glass as the page paints it, in the LCD maker's units (page/model.js), and where a unit
# of it falls in the 20b photograph: the digits and annunciators there give both numbers.
GLASS = (280, 450, 1755, 465)
UNIT, ORIGIN = .501, (-26, 94)
WINDOW_20B = (113, 292, 894, 291)
TRAVEL = 3                      # how far a key sinks, in photo pixels of the 30b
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
        window=(62, 152, 514, 170), white='#f4f2f0', blue='#62b4ee', bar=('#7cc6f8', '#2a78bd'),
        cap=('#2f2d2e', '#3d3b3c', '#4f4c4c', '#474444'), well='#0e0d0d', radius=9),
    '20b': dict(
        scale=1, size=(1123, 2177), title='HP 20b Business Consultant',
        rows=(714, 896, 1138, 1319, 1502, 1686, 1869), height=111,
        six=(176, 330, 484.5, 638.5, 793, 947), six_width=112,
        five=(196, 378.5, 562, 745, 927.5), five_width=145,
        window=WINDOW_20B, white='#eceae8', blue='#9fc0d8', bar=('#a9c8d6', '#93b3c4'),
        cap=('#383945', '#292a35', '#1a1c28', '#161823'), well='#08080b', radius=15),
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

    def across(self, x, y, w, h, left, right, radius=0):
        self.shade(x, y, w, h, left, right, radius, ' horizontal')

    def ellipse(self, cx, cy, rx, ry, color):
        self.add('ellipse %s fill %s' % (self.box(cx - rx, cy - ry, 2 * rx, 2 * ry), color))

    def path(self, color, commands):
        """commands: a list of ('M', x, y), ('L', x, y) and ('C', x1, y1, x2, y2, x, y)"""
        words = []
        for command, *numbers in commands:
            words.append(command + ' ' + ' '.join(map(self.n, numbers)))
        for i in range(0, len(words), 16):      # a line holds 128 fields; a "when key" path cannot go on
            self.add('%s %s' % ('path+' if i else 'path ' + color, ' '.join(words[i:i + 16])))

    def polygon(self, color, *points):
        self.path(color, [('M' if not i else 'L', *p) for i, p in enumerate(points)])

    def line(self, x1, y1, x2, y2, width, color):
        self.add('line %s %s %s' % (' '.join(map(self.n, (x1, y1, x2, y2))), self.n(width), color))

    def text(self, x, y, size, color, value, weight='medium', align='center'):
        """y is the middle of the capitals"""
        self.add('text %s %s %s %s %s %s "%s"' % (self.n(x), self.n(y), self.n(size), color, align,
                                                  '' if weight == 'regular' else weight, value))


def advance(value, weight='Medium'):
    """The width of a line of our font, per unit of size."""
    from fontTools.ttLib import TTFont
    font = TTFont(os.path.join(HERE, '..', 'faces', 'PrimeJost-%s.ttf' % weight))
    cmap, metrics = font.getBestCmap(), font['hmtx']
    return sum(metrics[cmap[ord(c)]][0] for c in value) / font['head'].unitsPerEm


# ---- signs the font lacks, and ones the calculator draws its own way --------

def arrow(f, x1, y1, x2, y2, width, head, color):
    """a stroke from (x1, y1) with a solid head at (x2, y2)"""
    length = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** .5
    ux, uy = (x2 - x1) / length, (y2 - y1) / length
    bx, by = x2 - ux * head, y2 - uy * head
    f.line(x1, y1, bx, by, width, color)
    f.polygon(color, (x2, y2), (bx - uy * head * .65, by + ux * head * .65),
              (bx + uy * head * .65, by - ux * head * .65))


def legend(f, x, y, size, color, value):
    """A key legend centred on (x, y)."""
    u = size / 26                               # signs are drawn for size 26
    mid = y
    if value in ('up', 'down'):
        s = 1 if value == 'up' else -1
        f.polygon(color, (x - 10 * u, mid + 6 * u * s), (x, mid - 7 * u * s), (x + 10 * u, mid + 6 * u * s))
    elif value == '<-':
        arrow(f, x + 14 * u, mid, x - 14 * u, mid, 5 * u, 11 * u, color)
    elif value in ('/', '*', '-', '+', '='):
        if value == '*':
            for s in (1, -1):
                f.line(x - 7 * u, mid - 7 * u * s, x + 7 * u, mid + 7 * u * s, 4.2 * u, color)
        else:
            for dy in ((-4.5, 4.5) if value == '=' else (0,)):
                f.line(x - 9 * u, mid + dy * u, x + 9 * u, mid + dy * u, 4 * u, color)
            if value == '+':
                f.line(x, mid - 9 * u, x, mid + 9 * u, 4 * u, color)
            if value == '/':
                for dy in (-7.5, 7.5):
                    f.ellipse(x, mid + dy * u, 2.8 * u, 2.8 * u, color)
    elif value == '.':
        f.ellipse(x, y + 7 * u, 3.8 * u, 3.8 * u, color)
    elif value == '(':
        f.text(x - 7 * u, y, size, color, '(')
        arrow(f, x + 10 * u, mid - 4 * u, x + 10 * u, mid + 11 * u, 2.6 * u, 7 * u, color)
    elif value == ')' or value == ')x':
        f.text(x - 9 * u, y, size, color, ')')
        for s in (1, -1):                       # the two crossing arrows: swap
            f.line(x + 3 * u, mid + 3 * u - 4 * u * s, x + 8 * u, mid + 3 * u, 1.8 * u, color)
            arrow(f, x + 8 * u, mid + 3 * u, x + 16 * u, mid + 3 * u + 5 * u * s, 1.8 * u, 4.5 * u, color)
    elif value == 'sqrt':
        points = ((-11, 1), (-6, -1), (-3, 5), (2, -11), (13, -11), (13, -8), (4, -8), (-2, 10), (-5, 10))
        f.polygon(color, *[(x + px * u, mid + py * u) for px, py in points])
    elif value in ('e^x', 'x^2', 'y^x'):
        base, power = value.split('^')          # the x is italic, as on the keys
        if base == 'x':
            italic_x(f, x - 6 * u, y + 1 * u, 6 * u, 3 * u, color)
        else:
            f.text(x + 1 * u, y, size * 1.08, color, base, align='right')
        if power == 'x':
            italic_x(f, x + 8 * u, y - 6 * u, 4.5 * u, 2.2 * u, color)
        else:
            f.text(x + 2 * u, y - size * .28, size * .72, color, power, align='left')
    elif value == '1/x':
        f.text(x + 2 * u, y, size, color, '1/', align='right')
        italic_x(f, x + 9 * u, y + 1 * u, 5.5 * u, 2.6 * u, color)
    else:
        width = advance(value, 'Bold' if color == f.white else 'Medium') * size
        limit = f.key_width - 6
        weight = 'bold' if color == f.white else 'medium'
        f.text(x, y, size * min(1, limit / width), color, value, weight)


def italic_x(f, x, y, half, stroke, color):
    """the curly x of mathematics, two hooks back to back"""
    lean = half * .3
    f.line(x - half * .55, y + half, x + half * .55 + lean, y - half, stroke * .65, color)
    f.line(x - half * .3 + lean * .5, y - half, x + half * .3, y + half, stroke, color)
    for dx, dy, to in ((-.3 + .15, -1, -.6), (.3, 1, .6), (.85, -1, .4), (-.55, 1, -.4)):
        f.line(x + half * dx, y + half * dy, x + half * (dx + to), y + half * dy * .75, stroke * .65, color)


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

def logo(f, cx, cy, d, color):
    """the letters of the HP logo on a disc of diameter d"""
    k, pos, commands = d / 56.693, (0.0, 0.0), []
    words = re.findall(r'[A-Za-z]|-?\d*\.?\d+', ROUNDEL)
    i, command = 0, 'm'

    def at(p):
        return cx - d / 2 + p[0] * k, cy - d / 2 + p[1] * k

    while i < len(words):
        if words[i].isalpha():
            command = words[i]
            i += 1
            if command in 'zZ':
                pos = start
                continue
        relative, kind = command.islower(), command.upper()
        base = pos if relative else (0.0, 0.0)

        def point(j):
            return base[0] + float(words[j]), base[1] + float(words[j + 1])

        if kind == 'C':
            points = [point(i), point(i + 2), point(i + 4)]
            i += 6
            commands.append(('C', *[v for p in points for v in at(p)]))
            pos = points[-1]
            continue
        if kind == 'H':
            pos = (base[0] + float(words[i]), pos[1])
            i += 1
        elif kind == 'V':
            pos = (pos[0], base[1] + float(words[i]))
            i += 1
        else:
            pos = point(i)
            i += 2
        if kind == 'M':
            start, command = pos, 'l' if relative else 'L'
            commands.append(('M', *at(pos)))
        else:
            commands.append(('L', *at(pos)))
    f.path(color, commands)


def display_box(window):
    """Where the page's picture of the glass goes in a face's window."""
    k = window[2] / WINDOW_20B[2]
    x = ORIGIN[0] + GLASS[0] * UNIT - WINDOW_20B[0]
    y = ORIGIN[1] + GLASS[1] * UNIT - WINDOW_20B[1]
    return window[0] + x * k, window[1] + y * k, GLASS[2] * UNIT * k, GLASS[3] * UNIT * k


# ---- the two cases ------------------------------------------------------------

def case_30b(f):
    """black surround, brushed steel front"""
    f.shade(0, 0, 637, 1229, '#2c2a2a', '#1c1a1a', 36)
    f.fill(3, 3, 631, 1190, '#4a4747', 33)
    f.shade(6, 6, 625, 1216, '#262424', '#1e1c1c', 31)
    # The steel, in bands as the light falls on it: (top, its colour), each brushed across.
    bands = ((22, '#dddad7'), (150, '#e4e4e2'), (340, '#c4c4c6'), (400, '#999a9f'), (480, '#858992'),
             (600, '#90939d'), (720, '#bcbdc1'), (830, '#a9a9ab'), (935, '#e6e6e7'), (1040, '#eae9e9'),
             (1135, '#d3d1cc'))
    f.shade(27, 22, 583, 100, bands[0][1], bands[1][1], 32)
    f.fill(27, 80, 583, 42, bands[1][1] + 'a0')     # its lower corners are square
    for i, ((top, color), (bottom, under)) in enumerate(zip(bands[1:], bands[2:])):
        f.shade(27, top - 40 if i == 0 else top, 583, bottom - top + (40 if i == 0 else 0), color, under,
                clauses=' texture brushed 0 %d 2 %d' % (16 if 340 <= top < 935 else 9, 11 + i))
    f.shade(27, 1088, 583, 110, '#e2e0de', '#8f867e', 44)     # the front turns under
    # The rounded sides of the front: sheets one over another, each a little wider, bent in at
    # both ends as the corners are.
    for edge, way, color, widths in ((27, 1, '#2020281a', range(5, 65, 4)),
                                     (610, -1, '#20202826', range(3, 21, 2)),
                                     (582, -1, '#ffffff08', range(6, 40, 4))):
        for w in widths:
            x, far = edge, edge + w * way
            f.path(color, [('M', x, 96), ('C', x, 66, x, 56, far, 54), ('L', far, 1150),
                           ('C', x, 1146, x, 1134, x, 1104)])
    f.shade(50, 27, 537, 24, '#f4f2ee', '#f4f2ee00', 12)     # the highlight along the top edge
    f.fill(57, 53, 524, 1.5, '#8a888650', 1)
    # the badge
    f.fill(467, 61, 100, 64, '#2e2c2c', 11)
    f.shade(470, 64, 94, 58, '#ffffff', '#e8e8ea', 8)
    f.ellipse(517, 93, 26.5, 26.5, '#f6f6f8')
    logo(f, 517, 93, 54, '#141214')
    title = 'HP 30b Business Professional'
    f.text(80, 89, (429 - 80) / advance(title, 'Regular'), '#383436', title, 'regular', 'left')
    # the window
    f.fill(58, 148, 522, 178, '#f2f1ee90', 14)
    f.fill(61, 150, 516, 174, '#1b191a', 13)
    f.fill(64, 156, 510, 165, PAPER, 8)
    f.shade(64, 156, 510, 9, '#00000050', '#00000000', 4)


def case_20b(f):
    """blue-grey surround, glossy black front with a slanting reflection"""
    f.shade(0, 0, 1123, 2177, '#666e82', '#4a5062', 62)
    f.shade(7, 7, 1109, 2161, '#5c6478', '#596074', 56)
    f.across(38, 62, 1046, 2066, '#8a8b9e', '#3a3d4a', 62)
    f.shade(47, 68, 1030, 2040, '#111215', '#121316', 58)
    f.shade(47, 68, 1030, 44, '#585a66', '#11121500', 22)   # the light on the top edge
    f.across(47, 140, 58, 1860, '#80819448', '#80819400')
    f.across(47, 100, 16, 1930, '#9a9bb0c0', '#9a9bb000')
    # The reflection: soft slanting sheets, one over another, over the lower right.
    for step in range(30):
        d = step * 7
        f.path('#8a8ca408' if step < 22 else '#8a8ca40d', [
            ('M', 1018, 930 + d * 1.6), ('C', 860 + d * .4, 1180 + d, 600 + d, 1640 + d * .6, 390 + d * 1.5, 2045),
            ('L', 1018, 2045)])
    f.shade(62, 2050, 1000, 56, '#121316', '#101114', 26)
    f.fill(90, 2046, 944, 4, '#6f708260', 2)
    # the badge
    f.fill(826, 126, 170, 110, '#3c3e48', 18)
    f.shade(829, 129, 164, 104, '#f2f2f4', '#b9bac0', 15)
    f.ellipse(911, 181, 46, 46, '#e9e9ee')
    logo(f, 911, 181, 94, '#101013')
    title = 'HP 20b Business Consultant'
    f.text(143, 176, (662 - 143) / advance(title), '#f1f0ee', title, 'medium', 'left')
    # the window
    f.fill(103, 281, 916, 313, '#2b2d36', 18)
    f.fill(107, 286, 908, 303, '#050507', 14)
    f.fill(113, 292, 894, 291, PAPER, 9)
    f.shade(113, 292, 894, 14, '#00000058', '#00000000', 6)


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
    """the hole, and the key in it up and down"""
    x, y, w, h = key_box(m, key)
    u = w / 68 if model == '30b' else w / 112               # 1 on a narrow key
    unit = h / 67                                           # 1 photo pixel of the 30b
    travel = TRAVEL * unit
    radius = m['radius']
    if model == '30b':
        f.shade(x - 5 * unit, y - 4 * unit, w + 10 * unit, h + 11 * unit, '#5f5d5d90', '#ffffffe0', radius + 5)
    else:
        f.shade(x - 4 * unit, y - 3 * unit, w + 8 * unit, h + 8 * unit, '#00000090', '#aaabc038', radius + 4)
    f.fill(x - 2 * unit, y - 2 * unit, w + 4 * unit, h + 3 * unit + travel, m['well'], radius + 2)
    code = key['column'] * 6 + key['row']
    top, middle, lower, bottom = m['cap']
    for state in (0, 1):
        f.when = 'when key %d %d ' % (code, state)
        t = y + state * travel
        half = h * .5
        f.shade(x, t, w, h, top, middle, radius)
        f.shade(x, t + half, w, h - half, lower, bottom, radius)
        f.fill(x, t + half, w, radius, lower)               # square the lower half's top
        if model == '30b':
            f.across(x + 2, t + 1, w - 4, 1.2, '#ffffff38', '#ffffff18', 0.6)
        else:
            f.across(x + radius, t + 1.5, w - 2 * radius, 2.5, '#d8d9ea90', '#d8d9ea30', 1)
            f.ellipse(x + radius * .8, t + radius * .7, 4, 3, '#e8e9f4a0')
        if state:
            f.shade(x, t, w, h * .3, '#00000060', '#00000000', radius)
        cx = x + w / 2
        f.key_width, f.white = w, m['white']
        if key['primary'] == 'shift':
            f.shade(x + w * .12, t + h * .64, w * .76, h * .25, *m['bar'], radius=radius * .4)
        else:
            size = h * .39
            legend(f, cx, t + h * .34, size, m['white'], key['primary'])
            if key['shifted']:
                legend(f, cx, t + h * .745, size * .84, m['blue'], key['shifted'])
    f.when = ''
    pad = 6 * unit
    return 'key %d %s cover %s travel %s' % (
        code, f.box(x - pad / 2, y - pad / 2, w + pad, h + pad),
        f.box(x - pad, y - pad, w + 2 * pad, h + 2 * pad + travel + 10 * unit), f.n(travel))  # room for descenders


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
