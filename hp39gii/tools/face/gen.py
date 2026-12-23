#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Write the 39gII faceplate (faces/39gii.face) and its fonts.

    python3 -B tools/face/gen.py JOST.ttf faces

JOST.ttf is the variable font Jost[wght].ttf. All numbers below are pixels of the reference
photograph the calculator was measured from (the photograph itself is not part of this repository);
the face is drawn from these measurements alone.
"""
import copy
import math
import os
import sys

from fontTools import subset
from fontTools.pens.recordingPen import RecordingPen

import jost
import symbols as S

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'lite', 'tools'))
from joined import joined  # noqa: E402

K = 1.5                       # design units per photo pixel
X0, Y0 = 345, 114             # the face's top left corner
X1, Y1 = 1157, 1852
FONTS = {'regular': (410, 'Regular'), 'medium': (500, 'Medium'), 'bold': (660, 'Bold')}

INK = '#1b1917'
BLUE = '#1b6283'
ORANGE = '#b24a24'
BRAND = '#57575a'
LIGHT = '#dcdad6'             # lettering knocked out of the ALPHA and SHIFT patches
# cap colors: (top, bottom, the lit edge, the side)
GRAY = ('#b4b2ac', '#9c9a95', '#cbc9c2', '#77756f')
WHITE = ('#e6e6e4', '#c6c6c6', '#f7f7f5', '#9b9b99')
MINT = ('#bfd0d0', '#abbfbf', '#d8e6e5', '#7f9191')

# The wells (the dark openings the keys sit in): code -> x y w h.
FX = (431, 542, 654, 765, 876, 987)
COLS = (432, 566, 700, 833, 967)
ROWS = ((1106, 57), (1195, 58), (1284, 58), (1373, 69), (1474, 69), (1575, 70), (1676, 69))
WELLS = {i: (x, 802, 82, 45) for i, x in enumerate(FX)}
for _code, _x, _y in ((6, 432, 890), (7, 543, 890), (8, 654, 890), (11, 432, 998), (12, 543, 998),
                      (13, 654, 998)):
    WELLS[_code] = (_x, _y, 82, 65)
for _r, (_y, _h) in enumerate(ROWS):
    for _c, _x in enumerate(COLS):
        WELLS[16 + _r * 5 + _c] = (_x, _y, 104, _h)

PAD = (916.5, 980.5, 98.5)    # the cursor pad's center and the radius of its well
PAD_PUSH = 3.6                # how far its button moves when pressed (the page draws that)
TRAVEL = -4                   # a pressed key rises, as on our 39gs face
ARROWS = {9: 'up', 10: 'right', 14: 'left', 15: 'down'}
WHITE_KEYS = {30, 32, 33, 34, 35, 37, 38, 39, 40, 42, 43, 44, 45, 47, 48, 49, 50}


def t(value, x0, y0, x1, y1, weight='medium'):
    return ('t', value, (x0, y0, x1, y1), weight)


def s(value, x0, y0, x1, y1):
    return ('s', value, (x0, y0, x1, y1), None)


# What is printed on each key: (the black legend, the blue one, the orange one).
LEGENDS = {
    0: ([t('F1', 464, 818, 480, 834)], [], []),
    1: ([t('F2', 573, 817, 596, 834)], [], []),
    2: ([t('F3', 684, 817, 706, 834)], [], []),
    3: ([t('F4', 796, 817, 819, 834)], [], []),
    4: ([t('F5', 909, 816, 931, 833)], [], []),
    5: ([t('F6', 1019, 818, 1042, 835)], [], []),
    6: ([t('Symb', 444, 906, 502, 930)], [t('Setup', 449, 927, 499, 947)], []),
    7: ([t('Plot', 567, 901, 606, 920)], [t('Setup', 560, 924, 610, 943)], []),
    8: ([t('Num', 672, 902, 721, 920)], [t('Setup', 672, 925, 722, 945)], []),
    11: ([t('Home', 442, 1009, 504, 1027)], [t('Modes', 442, 1034, 503, 1050)], []),
    12: ([t('Apps', 559, 1010, 612, 1034)], [t('Info', 571, 1033, 604, 1051)], []),
    13: ([t('Views', 666, 1009, 729, 1026)], [t('Help', 676, 1031, 718, 1052)], []),
    16: ([t('Vars', 462, 1118, 508, 1135)], [t('Chars', 442, 1137, 493, 1152)],
         [t('A', 510, 1138, 524, 1153)]),
    17: ([t('Math', 591, 1118, 646, 1137)], [t('Cmds', 576, 1138, 626, 1153)],
         [t('B', 648, 1137, 659, 1154)]),
    18: ([s('abc', 721, 1118, 788, 1139)], [s('angle_dms', 712, 1141, 775, 1153)],
         [t('C', 779, 1138, 792, 1154)]),
    19: ([s('xttn', 855, 1117, 922, 1137)], [t('EEX', 845, 1137, 875, 1152)],
         [t('D', 915, 1137, 928, 1153)]),
    20: ([s('back', 999, 1119, 1047, 1134)], [t('Clear', 979, 1139, 1027, 1155)], []),
    21: ([t('SIN', 468, 1210, 504, 1227)], [t('ASIN', 444, 1228, 489, 1243)],
         [t('E', 513, 1228, 522, 1245)]),
    22: ([t('COS', 595, 1210, 642, 1227)], [t('ACOS', 577, 1229, 629, 1244)],
         [t('F', 649, 1228, 656, 1244)]),
    23: ([t('TAN', 731, 1208, 776, 1226)], [t('ATAN', 711, 1228, 763, 1242)],
         [t('G', 776, 1227, 792, 1244)]),
    24: ([t('LN', 876, 1210, 902, 1227)], [s('e_x', 847, 1229, 869, 1244)],
         [t('H', 915, 1230, 929, 1246)]),
    25: ([t('LOG', 999, 1209, 1045, 1227)], [s('ten_x', 980, 1227, 1007, 1243)],
         [t('I', 1054, 1230, 1058, 1246)]),
    26: ([s('x2', 472, 1296, 496, 1317)], [s('sqrt', 445, 1314, 460, 1331)],
         [t('J', 519, 1317, 525, 1332)]),
    27: ([s('xy', 605, 1295, 634, 1318)], [s('nroot', 578, 1306, 599, 1330)],
         [t('K', 649, 1315, 660, 1330)]),
    28: ([t('(', 748, 1295, 755, 1317)], [t('Copy', 711, 1311, 759, 1330)],
         [t('L', 788, 1316, 795, 1332)]),
    29: ([t(')', 882, 1295, 888, 1317)], [t('Paste', 846, 1314, 892, 1328)],
         [t('M', 913, 1317, 931, 1332)]),
    30: ([s('divide', 1010, 1296, 1033, 1319)], [s('x_inv', 983, 1312, 1006, 1327)],
         [t('N', 1048, 1317, 1063, 1332)]),
    31: ([s('comma', 477, 1395, 486, 1412)], [t('Mem', 445, 1416, 490, 1430)],
         [t('O', 512, 1414, 529, 1430)]),
    32: ([t('7', 607, 1386, 626, 1413, 'bold')], [t('List', 579, 1416, 604, 1429)],
         [t('P', 652, 1415, 662, 1429)]),
    33: ([t('8', 744, 1387, 762, 1414, 'bold')], [t('{', 711, 1411, 716, 1430)],
         [t('Q', 780, 1415, 796, 1430)]),
    34: ([t('9', 875, 1387, 896, 1414, 'bold')], [t('}', 848, 1411, 853, 1430)],
         [t('R', 920, 1415, 930, 1430)]),
    35: ([s('times', 1013, 1393, 1031, 1411)], [s('bang', 981, 1414, 987, 1429)],
         [t('S', 1055, 1418, 1063, 1433)]),
    36: ([], [t('alpha', 444, 1513, 495, 1533)], []),
    37: ([t('4', 605, 1488, 625, 1514, 'bold')], [t('Matrix', 580, 1516, 636, 1531)],
         [t('T', 653, 1517, 661, 1531)]),
    38: ([t('5', 744, 1488, 762, 1515, 'bold')], [t('[', 713, 1511, 718, 1532)],
         [t('U', 784, 1518, 796, 1532)]),
    39: ([t('6', 874, 1487, 895, 1514, 'bold')], [t(']', 849, 1511, 854, 1532)],
         [t('V', 918, 1518, 930, 1531)]),
    40: ([s('minus', 1011, 1500, 1033, 1505)], [s('angle', 982, 1516, 998, 1531)],
         [t('W', 1045, 1521, 1065, 1535)]),
    41: ([], [], []),
    42: ([t('1', 610, 1590, 619, 1615, 'bold')], [t('Prgm', 578, 1615, 623, 1634)],
         [t('X', 649, 1620, 659, 1633)]),
    43: ([t('2', 744, 1589, 763, 1616, 'bold')], [s('i', 717, 1618, 723, 1631)],
         [t('Y', 784, 1619, 795, 1632)]),
    44: ([t('3', 877, 1590, 896, 1616, 'bold')], [s('pi', 851, 1619, 868, 1631)],
         [t('Z', 920, 1619, 930, 1633)]),
    45: ([s('plus', 1011, 1591, 1034, 1613)], [s('sigma', 984, 1618, 996, 1634)],
         [s('space', 1037, 1629, 1065, 1635)]),
    46: ([t('ON/C', 445, 1688, 521, 1711)], [t('OFF', 444, 1719, 478, 1734)], []),
    47: ([t('0', 607, 1690, 628, 1716, 'bold')], [t('Notes', 580, 1719, 631, 1733)],
         [s('quote', 649, 1720, 660, 1732)]),
    48: ([s('dot', 749, 1702, 757, 1710)], [s('equals', 716, 1721, 735, 1732)],
         [s('colon', 789, 1720, 794, 1733)]),
    49: ([t('(−)', 870, 1691, 912, 1714)], [t('ABS', 851, 1719, 897, 1732)],
         [s('semicolon', 926, 1717, 931, 1734)]),
    50: ([t('ENTER', 973, 1691, 1062, 1709)], [t('ANS', 985, 1719, 1031, 1732)], []),
}
BRAND_LINES = (('HP 39gII', (426, 160, 558, 197)), ('Graphing Calculator', (424, 204, 746, 242)))
SCREEN_GLASS = (424, 267, 649, 398)      # x y w h
# The dots: square, 256 by 127, under the annunciator row. Measured on a second picture, of the display alone,
# whose window (the glass) is x 80..1965, y 75..1228 and whose dots are x 150..1897 from y 222.
_S = SCREEN_GLASS[2] / 1885
SCREEN = (SCREEN_GLASS[0] + 70 * _S, SCREEN_GLASS[1] + 147 * _S, 1747 * _S, 1747 * _S * 127 / 256)
ROUNDEL_AT = (1041.5, 198.5, 69)         # center and diameter


# ---- the face file ------------------------------------------------------

def n(v):
    text = '%.1f' % v
    return text.rstrip('0').rstrip('.') if '.' in text else text


def dx(x):
    return n((x - X0) * K)


def dy(y):
    return n((y - Y0) * K)


class Face:
    def __init__(self):
        self.lines = []
        self.off = (0, 0)                       # move what follows, photo pixels

    def add(self, line, when=None):
        self.lines.append(('when key %d %d ' % when if when else '') + line)

    def rect(self, x, y, w, h, paint, r=0, when=None):
        radius = ' radius %s' % n(r * K) if r else ''
        x, y = x + self.off[0], y + self.off[1]
        self.add('rect %s %s %s %s%s %s' % (dx(x), dy(y), n(w * K), n(h * K), radius, paint), when)

    def ellipse(self, cx, cy, rx, ry, paint, when=None):
        cx, cy = cx + self.off[0], cy + self.off[1]
        self.add('ellipse %s %s %s %s %s' % (dx(cx - rx), dy(cy - ry), n(2 * rx * K), n(2 * ry * K), paint),
                 when)

    def path(self, color, contours, when=None, extra=''):
        """contours of points; a 3-tuple (cx, cy, (x, y)) is a quadratic curve, a 4-tuple
        ('C', c1, c2, end) a cubic one"""
        words, (ox, oy) = [], self.off
        for c in contours:
            words.append(['M', dx(c[0][0] + ox), dy(c[0][1] + oy)])
            for p in c[1:]:
                if len(p) == 4:
                    words.append(['C'] + [f(q[i] + o) for q in p[1:] for i, f, o in ((0, dx, ox), (1, dy, oy))])
                elif len(p) == 3:
                    words.append(['Q', dx(p[0] + ox), dy(p[1] + oy), dx(p[2][0] + ox), dy(p[2][1] + oy)])
                else:
                    words.append(['L', dx(p[0] + ox), dy(p[1] + oy)])
        head, row = 'path %s%s' % (color, extra), []
        for w in words:
            if row and len(row) + len(w) > 44:
                self.add(head + ' ' + ' '.join(row), when)
                head, row, when = 'path+', [], None
            row += w
        self.add(head + ' ' + ' '.join(row), when)

    def line_(self, a, b, width, color):
        self.add('line %s %s %s %s %s %s' % (dx(a[0]), dy(a[1]), dx(b[0]), dy(b[1]), n(width * K), color))

    def shapes(self, shapes, color, bg, when=None):
        for shape in shapes:
            ink = color if shape[1] == 'ink' else bg
            if shape[0] == 'path':
                self.path(ink, shape[2], when)
            elif shape[0] == 'rect':
                x, y, w, h, r = shape[2:]
                self.rect(x, y, w, h, 'fill ' + ink, r, when)
            else:
                x, y, w, h = shape[2:]
                self.ellipse(x + w / 2, y + h / 2, w / 2, h / 2, 'fill ' + ink, when)


def rounded(x0, y0, x1, y1, rt, rb=None):
    """a rounded rectangle's contour, its bottom corners possibly rounder"""
    rb = rt if rb is None else rb
    k = 0.5523

    def c(a, b, end):
        return ('C', a, b, end)
    return [(x0 + rt, y0), (x1 - rt, y0),
            c((x1 - rt + k * rt, y0), (x1, y0 + rt - k * rt), (x1, y0 + rt)), (x1, y1 - rb),
            c((x1, y1 - rb + k * rb), (x1 - rb + k * rb, y1), (x1 - rb, y1)), (x0 + rb, y1),
            c((x0 + rb - k * rb, y1), (x0, y1 - rb + k * rb), (x0, y1 - rb)), (x0, y0 + rt),
            c((x0, y0 + rt - k * rt), (x0 + rt - k * rt, y0), (x0 + rt, y0))]


# ---- lettering ----------------------------------------------------------

def outlines(text, weight):
    """the text's Jost outlines as one shape, pen origin at 0, y down"""
    font = jost.instance(weight)
    cmap, hmtx, glyphs = font.getBestCmap(), font['hmtx'], font.getGlyphSet()
    x, contours = 0, []
    for ch in text:
        name = cmap[ord(ch)]
        pen = RecordingPen()
        glyphs[name].draw(pen)

        def put(q, x=x):
            return (x + q[0], -q[1])
        for op, args in pen.value:
            if op == 'moveTo':
                contours.append([put(args[0])])
            elif op == 'lineTo':
                contours[-1].append(put(args[0]))
            elif op == 'qCurveTo':
                for i, c in enumerate(args[:-1]):
                    end = args[-1] if i == len(args) - 2 else ((c[0] + args[i + 1][0]) / 2,
                                                              (c[1] + args[i + 1][1]) / 2)
                    contours[-1].append((*put(c), put(end)))
            else:
                assert op in ('closePath', 'endPath'), op
        x += hmtx[name][0]
    return [('path', 'ink', contours)]


def word(text, box, weight=500):
    return S.fit(outlines(text, weight), *box)


def bar(x0, y0, x1, y1, r=0.6):
    return ('rect', 'ink', x0, y0, x1 - x0, y1 - y0, r)


def dot(x0, y0, d):
    return ('ellipse', 'ink', x0, y0, d, d)


def polygon(*points):
    return ('path', 'ink', [list(points)])


def arrows(x0, y0, x1, y1):
    """a double-headed arrow"""
    m, h = (y0 + y1) / 2, (y1 - y0) / 2
    a, t = h * 1.2, h * 0.28
    return polygon((x0, m), (x0 + a, y0), (x0 + a, m - t), (x1 - a, m - t), (x1 - a, y0), (x1, m),
                   (x1 - a, y1), (x1 - a, m + t), (x0 + a, m + t), (x0 + a, y1))


def angle(x0, y0, x1, y1):
    """the angle sign: a base line and a rising one"""
    w, h, t = x1 - x0, y1 - y0, 1.9
    return polygon((x1 - 2.4, y0), (x1, y0 + .6), (x0 + 3.4, y1 - t), (x1, y1 - t), (x1, y1), (x0, y1), (x0, y1 - 1))


def symbol(name, box):
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0

    def part(shapes, a, b, c, d):
        """shapes fitted into a part of the box given in fractions of it"""
        return S.fit(shapes, x0 + a * w, y0 + b * h, x0 + c * w, y0 + d * h)
    if name == 'abc':
        return (part(S.A, 0, .28, .17, 1) + [arrows(x0 + .19 * w, y0 + .45 * h, x0 + .45 * w, y0 + .78 * h)]
                + part(S.B, .47, 0, .63, 1) + part(S.SLASH, .64, 0, .81, 1) + part(S.C, .83, .28, 1, 1))
    if name == 'angle_dms':
        return ([angle(x0, y0 + .05 * h, x0 + .2 * w, y1), arrows(x0 + .22 * w, y0 + .2 * h, x0 + .52 * w, y0 + .9 * h),
                dot(x0 + .56 * w, y0, 5), ('ellipse', 'bg', x0 + .56 * w + 1.4, y0 + 1.4, 2.2, 2.2),
                polygon((x0 + .71 * w, y0), (x0 + .75 * w, y0), (x0 + .72 * w, y0 + .55 * h),
                        (x0 + .70 * w, y0 + .55 * h))]
                + [polygon((x0 + f * w, y0), (x0 + (f + .05) * w, y0), (x0 + (f + .02) * w, y0 + .55 * h),
                           (x0 + f * w - .01 * w, y0 + .55 * h)) for f in (.84, .94)])
    if name == 'xttn':
        head, tail = outlines('X,T,', 500), outlines(',N', 500)
        scale = h * .86 / -extent(outlines('X', 500))[1]
        line = y0 + h * .86

        def stand(shapes, a, b):
            left, _, right, _ = extent(shapes)
            return S.mapped(shapes, lambda x: x0 + a * w + (x - left) * (b - a) * w / (right - left),
                            lambda v: line + v * scale, scale)
        head, tail = stand(head, 0, .50), stand(tail, .72, 1)
        return head + part(S.THETA, .54, 0, .69, .86) + tail
    if name == 'back':
        m = (y0 + y1) / 2
        return [polygon((x0, m), (x0 + 16, y0), (x0 + 14, m - 3.6), (x1, m - 3.6), (x1, m + 3.6),
                        (x0 + 14, m + 3.6), (x0 + 16, y1))]
    if name == 'e_x':
        return word('e', (x0, y0 + .3 * h, x0 + .48 * w, y1)) + part(S.X, .52, 0, 1, .62)
    if name == 'ten_x':
        return word('10', (x0, y0 + .25 * h, x0 + .66 * w, y1)) + part(S.X, .68, 0, 1, .55)
    if name == 'x2':
        return part(S.X, 0, .3, .62, 1) + word('2', (x0 + .66 * w, y0, x1, y0 + .55 * h), 660)
    if name == 'xy':
        return part(S.X, 0, .28, .6, .92) + part(S.Y, .62, 0, 1, .7)
    if name == 'sqrt':
        return part(S.SQRT, 0, 0, 1, 1)
    if name == 'nroot':
        return part(S.N, 0, 0, .46, .36) + part(S.SQRT, .16, .26, 1, 1)
    if name == 'x_inv':
        return (part(S.X, 0, .28, .55, 1) + [bar(x0 + .58 * w, y0 + .2 * h, x0 + .78 * w, y0 + .31 * h, .3)]
                + part(S.ONE, .83, 0, 1, .52))
    if name == 'divide':
        m, c = (y0 + y1) / 2, (x0 + x1) / 2
        return [dot(c - 3.2, y0, 6.4), bar(x0, m - 2.6, x1, m + 2.6), dot(c - 3.2, y1 - 6.4, 6.4)]
    if name == 'times':
        t = 3.4
        return [polygon((x0, y0 + t), (x0 + t, y0), ((x0 + x1) / 2, (y0 + y1) / 2 - t), (x1 - t, y0),
                        (x1, y0 + t), ((x0 + x1) / 2 + t, (y0 + y1) / 2), (x1, y1 - t), (x1 - t, y1),
                        ((x0 + x1) / 2, (y0 + y1) / 2 + t), (x0 + t, y1), (x0, y1 - t),
                        ((x0 + x1) / 2 - t, (y0 + y1) / 2))]
    if name == 'minus':
        return [bar(x0, y0, x1, y1)]
    if name == 'plus':
        mx, my, t = (x0 + x1) / 2, (y0 + y1) / 2, 2.7
        return [bar(x0, my - t, x1, my + t), bar(mx - t, y0, mx + t, y1)]
    if name == 'comma':
        return [dot(x0 + .1 * w, y0, .9 * w), ('path', 'ink', [[(x1, y0 + .45 * w), (x1, y0 + .9 * w, (x0 + .8 * w, y0 + .75 * h)),
                (x0 + .55 * w, y0 + .9 * h, (x0, y1)), (x0 + .05 * w, y1 - 1.5), (x0 + .5 * w, y0 + .72 * h, (x0 + .6 * w, y0 + .5 * h))]])]
    if name == 'bang':
        return [polygon((x0 + .5 * w, y0), (x1, y0), (x0 + .4 * w, y0 + .66 * h), (x0 + .22 * w, y0 + .66 * h)),
                dot(x0, y1 - 3, 3)]
    if name == 'angle':
        return [angle(x0, y0, x1, y1)]
    if name == 'i':
        return part(S.I, 0, 0, 1, 1)
    if name == 'pi':
        return part(S.PI, 0, 0, 1, 1)
    if name == 'sigma':
        return [polygon((x0, y0), (x1, y0), (x1, y0 + 3.6), (x1 - 1.4, y0 + 3.6), (x1 - 1.8, y0 + 1.8),
                        (x0 + 3.2, y0 + 1.8), (x0 + .62 * w, y0 + .5 * h), (x0 + 3, y1 - 1.8),
                        (x1 - 1.8, y1 - 1.8), (x1 - 1.4, y1 - 4), (x1, y1 - 4), (x1, y1), (x0, y1),
                        (x0, y1 - 1), (x0 + .44 * w, y0 + .52 * h), (x0, y0 + 1))]
    if name == 'space':
        return [bar(x0, y1 - 2.4, x1, y1, .3), bar(x0, y0, x0 + 2.4, y1, .3), bar(x1 - 2.4, y0, x1, y1, .3)]
    if name == 'quote':
        return [polygon((x0 + f * w, y0), (x0 + (f + .3) * w, y0), (x0 + (f + .14) * w, y1),
                        (x0 + f * w, y1)) for f in (.08, .66)]
    if name == 'dot':
        return [dot(x0, y0, w)]
    if name == 'equals':
        return [bar(x0, y0, x1, y0 + 3.8), bar(x0, y1 - 3.8, x1, y1)]
    if name == 'colon':
        return [dot(x0, y0, w), dot(x0, y1 - w, w)]
    if name == 'semicolon':
        return [dot(x0, y0, w)] + S.fit(outlines(',', 660), x0, y1 - 8, x1, y1)
    raise KeyError(name)


# ---- the case -----------------------------------------------------------

def body(x0, y0, x1, y1, rt, side, rise, run):
    """the case's outline: round top corners, and sides that draw in along a long curve at the bottom:
    they leave the straight 'rise' above the bottom, lean in by 'side' and meet it 'run' from the side"""
    k = 0.5523

    def c(a, b, end):
        return ('C', a, b, end)
    return [(x0 + rt, y0), (x1 - rt, y0),
            c((x1 - rt + k * rt, y0), (x1, y0 + rt - k * rt), (x1, y0 + rt)), (x1, y1 - rise),
            c((x1, y1 - rise * .5), (x1 - side * .45, y1 - rise * .16), (x1 - side, y1 - rise * .08)),
            c((x1 - side - (run - side) * .25, y1), (x1 - run + (run - side) * .3, y1), (x1 - run, y1)),
            (x0 + run, y1),
            c((x0 + run - (run - side) * .3, y1), (x0 + side + (run - side) * .25, y1), (x0 + side, y1 - rise * .08)),
            c((x0 + side * .45, y1 - rise * .16), (x0, y1 - rise * .5), (x0, y1 - rise)), (x0, y0 + rt),
            c((x0, y0 + rt - k * rt), (x0 + rt - k * rt, y0), (x0 + rt, y0))]


def cubics(contour, steps=10):
    out = [contour[0]]
    for p in contour[1:]:
        if len(p) == 2:
            out.append(p)
        else:
            a, (b, c, d) = out[-1], p[1:]
            out += [tuple((1 - u) ** 3 * a[i] + 3 * u * (1 - u) ** 2 * b[i] + 3 * u * u * (1 - u) * c[i]
                          + u ** 3 * d[i] for i in (0, 1)) for u in (k / steps for k in range(1, steps + 1))]
    return out


def blend(stops, at_):
    """the color at a place in a list of (place, color)"""
    if at_ <= stops[0][0]:
        return stops[0][1]
    for (a, c0), (b, c1) in zip(stops, stops[1:]):
        if at_ <= b:
            u = (at_ - a) / (b - a)
            return '#%02x%02x%02x' % tuple(round(int(c0[i:i + 2], 16) * (1 - u) + int(c1[i:i + 2], 16) * u)
                                           for i in (1, 3, 5))
    return stops[-1][1]


def case(f):
    # a soft shadow under the case
    for grow, alpha in ((7, '18'), (4, '2c'), (2, '44')):
        f.path('#000000' + alpha, [body(349 - grow, 122, 1153 + grow, 1844 + grow, 52, 24, 125, 62)])
    # the gray frame: a dark outer edge, the lit band, and the seam around the white front
    f.path('#6f6b63', [body(349, 118, 1153, 1845, 48, 18, 120, 52)])
    f.path('#97938b', [body(350.5, 119.5, 1151.5, 1843.5, 46.5, 18, 119, 52)])
    f.path('#aaa69f', [body(353, 122, 1149, 1842, 44, 18, 116, 52)])
    f.path('#a5a29b', [body(362, 132, 1140, 1841.5, 36, 14, 108, 46)])
    f.path('#57524a', [body(370, 142, 1131, 1841, 31.5, 13, 112, 42)])
    # the white front, curving away below: it darkens to a reflection line, then stays gray
    front = body(372, 144, 1129, 1839, 30, 13, 112, 42)
    f.path('#e1dfe0', [front])
    outline = cubics(front)
    tones = ((1700, '#dddbdd'), (1745, '#d3d1d4'), (1772, '#c1c0c3'), (1793, '#a9a8ac'), (1806, '#939296'),
             (1807.5, '#8f8e91'), (1809, '#a3a2a2'), (1812, '#94928f'), (1822, '#93908c'), (1832, '#99968f'),
             (1839, '#8b8780'))
    y = 1700.0
    while y < 1839:
        band = clip(clip(outline, 1, y, True), 1, y + 2.5, False)
        if len(band) > 2:
            f.path(blend(tones, y + 1), [band])
        y += 2
    # light along the front's curved edges
    for side in (0, 1):
        def m(x, y):
            return (1501 - x if side else x, y)
        f.path('#ffffff70', [[m(372.5, 1660), m(374, 1660), (*m(375, 1750), m(377.5, 1788)),
                              (*m(380, 1812), m(387, 1828)), (*m(378, 1812), m(375, 1788)),
                              (*m(372.5, 1750), m(372.5, 1660))]])
    # the raised glossy keyboard: its top edge casts a shade, then fades into the front
    shade = ((0, '#dfdddf'), (5, '#d2d1d0'), (11, '#b6b4b2'), (15, '#aeadab'), (20, '#bbbab9'), (27, '#d0cfcf'),
             (33, '#dbdadb'), (40, '#e1e0e1'))
    for d in range(0, 40, 2):
        y = 753 + d
        f.path(blend(shade, d + 1), [[(374, y + 30), (376, y + 22), (382, y + 11), (392, y + 4), (406, y),
                                      (1096, y), (1110, y + 4), (1120, y + 11), (1126, y + 22), (1128, y + 30),
                                      (1128, y + 34), (374, y + 34)]])
    f.path('#e4e3e4', [rounded(375, 793, 1127, 1700, 26, 0)])
    f.rect(375, 1060, 752, 640, 'gradient #e4e3e400 #dddbddff')
    # the gloss down both sides: a crisp streak with a round top, fading toward the bottom
    for x, w, near in ((381, 17, 0), (1103, 19, 1)):
        # one piece down to where it starts to fade, then short pieces, each a little fainter
        pieces = [(789, 1560, 1.0)] + [(1560 + 14 * k, 1574 + 14 * k, 1 - (k + 1) / 13) for k in range(12)]
        for y0, y1, strength in pieces:
            top = 8 if y0 == 789 else 0
            f.path('#ffffff%02x' % round((0xc0 if near else 0x80) * strength), [rounded(x + 2, y0, x + w - 2, y1, top, 0)])
            f.path('#ffffff%02x' % round((0x68 if near else 0x44) * strength), [rounded(x, y0 + (3 if top else 0), x + w, y1, top, 0)])
        f.rect(x + w if near else x - 9, 795, 9, 880,
               'gradient #ffffff70 #ffffff00 horizontal' if near else 'gradient #ffffff00 #ffffff70 horizontal', 4)
    f.rect(1124.5, 792, 2, 930, 'gradient #ffffffd0 #ffffff40', 1)
    f.rect(375, 792, 2, 930, 'gradient #ffffffd0 #ffffff40', 1)


# ---- the landscape face: the screen, F keys, mode keys and pad as upright, the other keys to their right ----

WIDE_X1, WIDE_Y1 = 1907, 1150
WIDE_DX, WIDE_TOP, WIDE_PITCH = 748, 282, 121      # the keys 16 to 50: moved right, rows from here at this pitch


def wide_offset(code):
    """how far a key moves from its upright place"""
    if code < 16:
        return (0, 0)
    row = (code - 16) // 5
    return (WIDE_DX, WIDE_TOP + row * WIDE_PITCH - ROWS[row][0])


def panel(f, x0, y0, x1, y1):
    """a raised glossy keyboard: its top edge casts a shade, a gloss streak runs down both sides"""
    shade = ((0, '#dfdddf'), (5, '#d2d1d0'), (11, '#b6b4b2'), (15, '#aeadab'), (20, '#bbbab9'), (27, '#d0cfcf'),
             (33, '#dbdadb'), (40, '#e1e0e1'))
    for d in range(0, 40, 2):
        y = y0 + d
        f.path(blend(shade, d + 1), [[(x0, y + 30), (x0 + 2, y + 22), (x0 + 8, y + 11), (x0 + 18, y + 4), (x0 + 32, y),
                                      (x1 - 32, y), (x1 - 18, y + 4), (x1 - 8, y + 11), (x1 - 2, y + 22), (x1, y + 30),
                                      (x1, y + 34), (x0, y + 34)]])
    f.path('#e4e3e4', [rounded(x0 + 1, y0 + 40, x1 - 1, y1, 26, 26)])
    for x, w, near in ((x0 + 7, 17, 0), (x1 - 25, 19, 1)):
        f.path('#ffffff%02x' % (0xb0 if near else 0x80), [rounded(x + 2, y0 + 36, x + w - 2, y1 - 24, 8, 8)])
        f.path('#ffffff%02x' % (0x60 if near else 0x44), [rounded(x, y0 + 39, x + w, y1 - 27, 8, 8)])


def case_wide(f):
    x1, y1 = WIDE_X1 - 4, WIDE_Y1 - 8
    for grow, alpha in ((7, '18'), (4, '2c'), (2, '44')):
        f.path('#000000' + alpha, [body(349 - grow, 122, x1 + grow, y1 - 1 + grow, 52, 24, 90, 62)])
    f.path('#6f6b63', [body(349, 118, x1, y1, 48, 18, 86, 52)])
    f.path('#97938b', [body(350.5, 119.5, x1 - 1.5, y1 - 1.5, 46.5, 18, 85, 52)])
    f.path('#aaa69f', [body(353, 122, x1 - 4, y1 - 3, 44, 18, 82, 52)])
    f.path('#a5a29b', [body(362, 132, x1 - 13, y1 - 3.5, 36, 14, 76, 46)])
    f.path('#57524a', [body(370, 142, x1 - 22, y1 - 4, 31.5, 13, 80, 42)])
    f.path('#e1dfe0', [body(372, 144, x1 - 24, y1 - 6, 30, 13, 80, 42)])
    panel(f, 374, 753, 1128, y1 - 24)
    panel(f, 1152, 224, x1 - 30, y1 - 24)


def screen(f):
    f.path('#c9c7c5', [rounded(410.5, 251, 1078.5, 671, 22)])
    f.path('#98968f', [rounded(413, 253, 1076, 666.5, 19)])
    f.rect(415, 262, 659, 403, 'gradient #a9a8a4 #c4c3c2', 17)
    x, y, w, h = SCREEN_GLASS
    f.rect(x - 1.5, y - 1.5, w + 3, h + 2.5, 'fill #53564f', 15)
    f.rect(x, y, w, h, 'fill #c4cbc6', 14)


ROUNDEL = None      # filled from roundel.py


def svg_contours(path_data):
    """the contours of an SVG path (m c h v l z, either case)"""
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
        rel, c = cmd.islower(), cmd.upper()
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


def roundel(f):
    """the HP logo, the same outline as on our HP Prime face, silver with dark letters"""
    cx, cy, d = ROUNDEL_AT
    f.ellipse(cx + 1, cy + 1.5, d / 2 + 2, d / 2 + 2, 'fill #00000030')
    f.ellipse(cx, cy, d / 2 + 1.2, d / 2 + 1.2, 'gradient #f2f2f2 #8c8c8c')
    f.ellipse(cx, cy, d / 2 - 1, d / 2 - 1, 'fill #55565a')
    k = d / 56.693                                # the disc fills 0..56.693 of the path
    ox, oy = cx - d / 2, cy - d / 2

    def p(q):
        return (ox + q[0] * k, oy + q[1] * k)
    contours = [[p(c[0])] + [('C', p(s[1]), p(s[2]), p(s[3])) if len(s) == 4 else p(s) for s in c[1:]]
                for c in svg_contours(ROUNDEL)]
    f.path('#d9d9da', contours, extra=' texture brushed 90 8 3 3')


def brand(f):
    for text, box in BRAND_LINES:
        f.shapes(word(text, box, 350), BRAND, BRAND)


# ---- the cursor pad -----------------------------------------------------

def flatten(contour, steps=8):
    out = [contour[0]]
    for p in contour[1:]:
        if len(p) == 2:
            out.append(p)
        else:
            a, c, b = out[-1], p[:2], p[2]
            out += [tuple((1 - u) ** 2 * a[i] + 2 * u * (1 - u) * c[i] + u * u * b[i] for i in (0, 1))
                    for u in (k / steps for k in range(1, steps + 1))]
    return out


def clip(poly, axis, limit, above):
    """the part of a polygon on one side of x = limit (axis 0) or y = limit (axis 1)"""
    out = []
    for a, b in zip(poly, poly[1:] + poly[:1]):
        ina, inb = (a[axis] >= limit) == above, (b[axis] >= limit) == above
        if ina:
            out.append(a)
        if ina != inb:
            u = (limit - a[axis]) / (b[axis] - a[axis])
            out.append((a[0] + u * (b[0] - a[0]), a[1] + u * (b[1] - a[1])))
    return out


def inside(p, poly):
    x, y, hit = p[0], p[1], False
    for a, b in zip(poly, poly[1:] + poly[:1]):
        if (a[1] > y) != (b[1] > y) and x < a[0] + (y - a[1]) * (b[0] - a[0]) / (b[1] - a[1]):
            hit = not hit
    return hit


def shaded(f, poly, tone, cell=3.0, step=5, hidden=None, grain=28):
    """a polygon painted with a smooth field of grays: rows of small cells, neighbors of one shade joined.
    'tone(x, y)' gives the gray; cells wholly inside 'hidden' (painted over later) are left out"""
    xs, ys = [p[0] for p in poly], [p[1] for p in poly]
    y = min(ys)
    while y < max(ys):
        row = clip(clip(poly, 1, y, True), 1, y + cell + .5, False)
        runs, x = [], min(xs)
        while x < max(xs) and row:
            covered = hidden and all(inside((x + i * cell, y + j * cell), hidden) for i in (0, 1) for j in (0, 1))
            v = None if covered else max(0, min(255, int(round(tone(x + cell / 2, y + cell / 2) / step)) * step))
            if runs and runs[-1][2] == v:
                runs[-1][1] = x + cell
            else:
                runs.append([x, x + cell, v])
            x += cell
        for x0, x1, v in runs:
            if v is None:
                continue
            part = clip(clip(row, 0, x0, True), 0, x1 + .5, False)
            if len(part) > 2:
                f.path('#%02x%02x%02x' % (v, v, max(0, v - 2)), [part], extra=' texture grain %d 4 11' % grain)
        y += cell


def at(x, y):
    """a point of the cursor pad as measured on a 6x enlargement, in photo pixels"""
    return (805 + x / 6, 870 + y / 6)


def lit(base, lights):
    """a gray field: a base and soft lights (positive) and shades (negative), each at a place on the 6x
    enlargement with its direction in degrees (0 to the right, 90 down), length, width and strength"""
    made = []
    for x, y, angle, long, wide, amount in lights:
        cx, cy = at(x, y)
        made.append((cx, cy, math.cos(math.radians(angle)), math.sin(math.radians(angle)), long / 6, wide / 6,
                     amount))

    def tone(x, y):
        v = base
        for cx, cy, c, s, long, wide, amount in made:
            u, w = ((x - cx) * c + (y - cy) * s) / long, ((y - cy) * c - (x - cx) * s) / wide
            v += (amount * .86 if amount > 0 else amount) * math.exp(-(u * u + w * w) ** 1.25)
        return v
    return tone


# The dished disc around the cross: bright on the flanks of the arms, dark between.
DISC = lit(112, ((330, 290, -45, 210, 105, 120), (460, 225, -55, 110, 55, 90), (215, 440, -65, 90, 45, 75),
                 (835, 235, 55, 120, 60, 135), (1000, 350, 50, 150, 80, 30),
                 (480, 1085, 55, 130, 62, 140), (320, 1010, 40, 130, 80, 45), (230, 850, 60, 150, 90, -60),
                 (860, 1070, -55, 130, 62, 135), (1000, 960, -45, 130, 80, -25), (1110, 820, -70, 130, 90, -65),
                 (672, 150, 0, 230, 90, -55), (672, 1170, 0, 250, 90, -30), (170, 660, 90, 200, 80, -45),
                 (1175, 660, 90, 200, 80, -40)))
# The top of the raised cross: its upper arm in shade, a long catch of light below and right of the nub.
CROSS = lit(100, ((640, 230, 0, 250, 200, -62), (930, 710, -52, 310, 140, 112), (850, 800, -52, 170, 75, 55),
                  (700, 700, 0, 260, 230, 25), (270, 610, 0, 170, 130, 55), (300, 700, -40, 120, 80, 20),
                  (650, 1060, 0, 220, 130, -28), (430, 800, 40, 160, 90, -18), (830, 450, 45, 160, 90, 28)))


def pad(f):
    """the cursor pad: one disc of bright metal with a raised cross, lit from the upper right"""
    cx, cy, r = PAD
    f.ellipse(cx, cy + 2, r + 2.5, r + 2.5, 'gradient #c9c7c4 #ffffff')
    f.ellipse(cx, cy, r, r, 'gradient #3a3733 #5f5b55')
    f.ellipse(cx, cy, r - 3, r - 3, 'gradient #55524e #908e8a')
    f.ellipse(cx, cy, r - 6, r - 6, 'gradient #b4b9b8 #6f6d6a')
    face = r - 8.5

    def q(c, e):
        c, e = at(*c), at(*e)
        return (c[0], c[1], e)

    def ring(a0, a1, radius=face, steps=8):
        return [(cx + radius * math.cos(math.radians(a0 + (a1 - a0) * i / steps)),
                 cy + radius * math.sin(math.radians(a0 + (a1 - a0) * i / steps))) for i in range(steps + 1)]
    cross = [at(590, 190), at(760, 190), q((800, 440), (1070, 505)), q((1150, 540), (1155, 545)),
             at(1172, 765), q((1150, 785), (1070, 795)), q((870, 850), (805, 1135)), at(550, 1137),
             q((480, 880), (210, 790)), q((195, 775), (190, 765)), at(197, 545), q((210, 525), (290, 505)),
             q((530, 450), (590, 190))]
    top = flatten(cross)
    f.ellipse(cx, cy, face, face, 'fill #707070')
    shaded(f, ring(0, 360, steps=60)[:-1], DISC, hidden=top)

    def shifted(sx, sy):
        return [(p[0] + sx, p[1] + sy) if len(p) == 2 else (p[0] + sx, p[1] + sy, (p[2][0] + sx, p[2][1] + sy))
                for p in cross]
    f.path('#1d1b19a0', [shifted(-1.8, 2.8)])
    f.path('#f4f4f2', [shifted(1, -1.2)])
    shaded(f, top, CROSS)
    # the rounded ends of the side arms catch the light
    for x0, x1 in ((209, 196), (1140, 1153)):
        inner = 17 if x0 < x1 else -17
        a, b = at(x0, 548), at(x0 - 6 if x0 < 600 else x0 + 16, 762)
        f.line_(a, b, 1.9, '#e9e9e7')
        f.line_((a[0] + inner / 12, a[1] + .5), (b[0] + inner / 12, b[1] - .5), 1.4, '#00000050')
    # the four grooves: a dark slot with a bright lip
    for x, y, sx in ((322, 315, 1), (1020, 310, -1), (338, 1010, -1), (1005, 1012, 1)):
        a, b = at(x - 36, y - 36 * sx), at(x + 36, y + 36 * sx)
        f.line_(a, b, 6.2, '#46443f')
        f.line_((a[0] + .7, a[1] + .7), (b[0] + .7, b[1] + .7), 4.2, '#f6f6f4')
        f.line_((a[0] + .3 * sx + .7, a[1] - .1), (b[0] + .3 * sx + .7, b[1] - .1), 1.5, '#8d8b87')
    f.ellipse(cx, cy, 8.5, 8.5, 'gradient #4a4845 #f4f4f2')
    f.ellipse(cx, cy, 6, 6, 'gradient #ffffff #45433f')
    f.ellipse(cx - 1.6, cy - 1.8, 2.2, 2.2, 'fill #ffffff')


# ---- the keys -----------------------------------------------------------

def key(f, code):
    x, y, w, h = WELLS[code]
    colors = WHITE if code in WHITE_KEYS else MINT if code < 6 else GRAY
    # the opening, with a lit lip below it and the little latches seen in its gap
    f.rect(x - 1.5, y - .5, w + 3, h + 3, 'gradient #cfcdcb #fdfdfc', 11)
    f.rect(x, y, w, h, 'gradient #1d1a16 #38342b', 9.5)
    for share in (.2, .46, .72):
        f.rect(x + share * w, y + 1.6, .11 * w, 2.6, 'fill #77746a', 1)
        f.rect(x + share * w, y + h - 3.8, .11 * w, 2.6, 'fill #8b887e', 1)
    for state in (0, 1):
        when = (code, state)
        top, low, lit, side = colors
        f.rect(x + 3.5, y + 4.5, w - 7, h - 7, 'gradient %s %s' % (side, dim(side, .8)), 7, when)
        f.rect(x + 4, y + 4.5, w - 8, h - 10, 'fill ' + lit, 6.5, when)
        f.rect(x + 4.5, y + 6, w - 9, h - 9.8, 'gradient %s %s' % (top, low), 6, when)
        lettering(f, code, when, dim(top, 1))


def dim(color, k):
    return '#%02x%02x%02x' % tuple(min(255, round(int(color[i:i + 2], 16) * k)) for i in (1, 3, 5))


def centered(code, legends):
    """the legends moved sideways together so that they are centered on the key"""
    if not legends:
        return legends
    x, _, w, _ = WELLS[code]
    move = x + w / 2 - (min(l[2][0] for l in legends) + max(l[2][2] for l in legends)) / 2
    return [(kind, value, (x0 + move, y0, x1 + move, y1), weight) for kind, value, (x0, y0, x1, y1), weight in legends]


# ---- one baseline for every row ------------------------------------------
# The boxes above were measured on a photograph whose perspective moves them up and down a little. Sizes and widths
# are kept; vertically every row of keys gets one baseline for its black legends and one for the blue and orange ones.

# signs that are not letters sit around the middle of the capitals, not on the baseline
MIDDLE = {'back', 'divide', 'times', 'minus', 'plus', 'dot', 'equals', 'colon', 'semicolon', 'quote'}
MIDDLE_TEXT = {'(−)'}
BRACKETS = {'(', ')', '[', ']', '{', '}'}     # they stand on the line too, but their tails don't say where it is
CAP = 700                     # a capital's height in the font's units


def extent(shapes):
    x0, y0, x1, y1 = S.box_of(shapes)
    return x0, y0, x1, y1


def text_fit(value, box, weight):
    """the word's outlines (baseline at 0) and the scale that fits them to its box"""
    shapes = outlines(value, weight)
    _, top, _, bottom = extent(shapes)
    scale = (box[3] - box[1]) / (bottom - top)
    return shapes, scale, box[3] - bottom * scale        # and the baseline the box implies


def median(values):
    v = sorted(values)
    return (v[(len(v) - 1) // 2] + v[len(v) // 2]) / 2


def laid_out():
    """code -> [(line, color, shapes)]; and for the face test, where each word's first letter is"""
    rows = {}
    for code in WELLS:
        rows.setdefault(WELLS[code][1], []).append(code)
    laid, marks = {code: [] for code in WELLS}, []
    weights = {'medium': 500, 'bold': 640}
    for codes in rows.values():
        for line, colors in (('black', (0,)), ('shifted', (1, 2))):
            items = []
            for code in codes:
                black, blue, orange = LEGENDS[code]
                all_ = (centered(code, black), blue, orange)
                items += [(code, c, l) for c in colors for l in all_[c]]
            words = [(l[1], text_fit(l[1], l[2], weights[l[3]])) for _, _, l in items if l[0] == 't' and l[1] not in MIDDLE_TEXT | BRACKETS]
            if words:
                base = median([w[1][2] for w in words])
                size = median([w[1][1] for w in words])
            else:                                       # a row of signs alone
                base = median([l[2][3] for _, _, l in items]) if items else 0
                size = median([(l[2][3] - l[2][1]) / CAP for _, _, l in items]) if items else 0
            middle = base - CAP * size / 2
            for code, c, (kind, value, box, weight) in items:
                color = (INK, BLUE, ORANGE)[c]
                if kind == 't':
                    shapes, scale, _ = text_fit(value, box, weights[weight])
                    if abs(scale / size - 1) < .2:      # the same print size, but for the photograph
                        scale = size
                    left, top, right, bottom = extent(shapes)
                    wide = (box[2] - box[0]) / (right - left)
                    y = base
                    if value in BRACKETS:
                        y = base - bottom * scale
                    if value in MIDDLE_TEXT:
                        y = middle - (top + bottom) / 2 * scale
                    shapes = S.mapped(shapes, lambda x: box[0] + (x - left) * wide, lambda v: y + v * scale, min(wide, scale))
                    if value[0] not in 'ypgqjJQ,' and value not in MIDDLE_TEXT | BRACKETS:
                        first = extent(outlines(value[0], weights[weight]))
                        marks.append((code, line, c, value, box[0] + (first[0] - left) * wide,
                                      box[0] + (first[2] - left) * wide, base - CAP * size, base))
                else:
                    shapes = symbol(value, box)
                    _, top, _, bottom = extent(shapes)
                    if value in MIDDLE:
                        move = middle - (top + bottom) / 2
                        if color == INK:
                            x0, _, x1, _ = extent(shapes)
                            marks.append((code, 'sign', c, value, x0, x1, middle, base))
                    elif value == 'xy':                 # the x stands on the line, the y hangs higher
                        move = base - (box[1] + .92 * (box[3] - box[1]))
                    else:
                        move = base - bottom
                    shapes = S.moved(shapes, 0, move)
                laid[code].append((color, shapes))
    return laid, marks


LAID = None


def lettering(f, code, when, bg):
    middle = WELLS[code][0] + WELLS[code][2] / 2
    if code == 36:
        f.rect(middle - 43, 1483, 86, 27, 'fill ' + ORANGE, 1.5, when)
        f.shapes(word('ALPHA', (middle - 36, 1488, middle + 36, 1505), 450), LIGHT, ORANGE, when)
    if code == 41:
        f.rect(middle - 42.5, 1586, 85, 27, 'fill #0d6c8c', 1.5, when)
        f.shapes(word('SHIFT', (middle - 32.5, 1591, middle + 32.5, 1608), 450), LIGHT, '#0d6c8c', when)
    for color, shapes in LAID[code]:
        f.shapes(shapes, color, bg, when)


def hit_boxes(move):
    """each key's touch box: its well and half of the gap to its neighbors, photo pixels"""
    boxes = {}
    for code, (x, y, w, h) in WELLS.items():
        if code < 6:
            boxes[code] = (x - 14, y - 18, w + 29, h + 36)
        elif code < 16:
            boxes[code] = (x - 14, y - 19, w + 29, h + 41)
        else:
            boxes[code] = (x - 15, y - 16, w + 30, h + 31)
    for code, (x, y, w, h) in list(boxes.items()):
        boxes[code] = (x + move(code)[0], y + move(code)[1], w, h)
    cx, cy, r = PAD
    for code in ARROWS:
        boxes[code] = (cx - r - 6, cy - r - 6, 2 * r + 12, 2 * r + 12)
    return boxes


COLLAPSE = (850, 85)            # the band of the upright face (design units) that Compact takes out


def compact(move, wide):
    """the part of the face around the screen's surround and every key"""
    boxes = [(410.5, 251, 668, 420)] + list(hit_boxes(move).values())
    x0, y0 = min(b[0] for b in boxes) - 6, min(b[1] for b in boxes) - 6
    x1, y1 = max(b[0] + b[2] for b in boxes) + 6, max(b[1] + b[3] for b in boxes) + 6
    lines = ['compact %s %s %s %s' % (dx(x0), dy(y0), n((x1 - x0) * K), n((y1 - y0) * K))]
    if not wide:
        # half of the space between the display's surround and the F keys goes
        lines.append('compact-collapse y %s %s' % (n(COLLAPSE[0]), n(COLLAPSE[1])))
    return lines


def face(wide=False):
    global LAID
    LAID, marks = laid_out()
    f = Face()
    move = wide_offset if wide else (lambda code: (0, 0))
    right, bottom = (WIDE_X1, WIDE_Y1) if wide else (X1, Y1)
    (case_wide if wide else case)(f)
    screen(f)
    f.off = (WIDE_DX + 2, 0) if wide else (0, 0)
    roundel(f)
    f.off = (0, 0)
    brand(f)
    pad(f)
    for code in sorted(WELLS):
        f.off = move(code)
        key(f, code)
    f.off = (0, 0)
    keys = []
    for code, (x, y, w, h) in sorted(hit_boxes(move).items()):
        if code in ARROWS:
            # The page finds a key by the nearest center, so each arrow's box leans to
            # its own side of the pad; pressed, the whole pad is one button.
            cover, travel = (x, y, w, h), 0
            sx, sy = {9: (0, -1), 10: (1, 0), 14: (-1, 0), 15: (0, 1)}[code]
            x, y, w, h = x + w * (.104 + .111 * sx), y + h * (.104 + .111 * sy), w * .792, h * .792
        else:
            wx, wy, ww, wh = WELLS[code]
            wx, wy = wx + move(code)[0], wy + move(code)[1]
            cover, travel = (wx - 1, wy + TRAVEL, ww + 2, wh + 4 - TRAVEL), TRAVEL
        keys.append('key %d %s %s %s %s cover %s %s %s %s travel %s' % (
            code, dx(x), dy(y), n(w * K), n(h * K), dx(cover[0]), dy(cover[1]), n(cover[2] * K),
            n(cover[3] * K), n(travel * K)))
    x, y, w, h = SCREEN
    head = ['face 1', '# HP 39gII, %s: drawn from measurements of a picture of the calculator.' % ('landscape' if wide else 'upright'),
            '# Generated by tools/face/gen.py: edit that, not this file.',
            'size %d %d' % (math.ceil((right - X0) * K), math.ceil((bottom - Y0) * K)), 'aspect free',
            # Compact: the screen and the keys without the case around them.
            *compact(move, wide),
            'background #00000000']
    head += ['font %s "PrimeJost-%s.ttf"' % (name, style) for name, (_, style) in FONTS.items()]
    # The engine wants a display of whole dots per dot, which the photographed screen is not: the page
    # takes the true rectangle from the "# screen" line and the engine gets one centered in it.
    gx, gy, gw, gh = SCREEN_GLASS
    head.append('# glass %s %s %s %s' % (dx(gx), dy(gy), n(gw * K), n(gh * K)))
    head.append('# screen %s %s %s %s' % (dx(x), dy(y), n(w * K), n(h * K)))
    # the cursor pad's button: center, radius, and how far it moves toward a pressed arrow
    head.append('# pad %s %s %s %s' % (dx(PAD[0]), dy(PAD[1]), n((PAD[2] - 6) * K), n(PAD_PUSH * K)))
    ex, ey = (x + w / 2 - X0) * K - 384, (y + h / 2 - Y0) * K - 190
    head.append('display %d %d 768 381 #c4cbc6 #080a08' % (round(ex), round(ey)))
    head.append('matrix 256 127')
    # for the face test: where each word's first letter is (its row's line, color, x from and to, capital top, baseline)
    for code, line, color, value, a, b, top, base in marks:
        ox, oy = move(code)
        if line == 'sign':
            head.append('# sign %d %s %s %s %s %s' % (code, dx(a + ox), dx(b + ox), dy(top + oy), dy(base + oy), value))
            continue
        head.append('# legend %d %s %d %s %s %s %s %s' % (code, line, color, dx(a + ox), dx(b + ox), dy(top + oy), dy(base + oy), value))
    return joined('\n'.join(head + keys + f.lines) + '\n')


def write_fonts(out):
    """the HP Prime face's fonts (the same shapes and names), with the characters the page prints"""
    chars = ''.join(map(chr, range(32, 127))) + '−–×÷±·…’“”←→'
    for weight, style in FONTS.values():
        font = copy.deepcopy(jost.instance(weight))
        options = subset.Options()
        options.layout_features = []
        options.name_IDs = ['*']
        options.name_languages = ['*']
        options.drop_tables += ['STAT']         # it points at names that are removed below
        options.glyph_names = False
        options.recalc_timestamp = False
        sub = subset.Subsetter(options)
        sub.populate(text=chars)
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
    global ROUNDEL
    from roundel import ROUNDEL as path
    ROUNDEL = path
    jost.SOURCE, out = sys.argv[1:3]
    write_fonts(out)
    for name, wide in (('39gii.face', False), ('39gii-wide.face', True)):
        with open(os.path.join(out, name), 'w', encoding='utf-8', newline='\n') as file:
            file.write(face(wide))


if __name__ == '__main__':
    main()
