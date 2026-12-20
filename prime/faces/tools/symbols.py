# SPDX-License-Identifier: GPL-2.0-or-later
"""The symbols Jost does not have, traced from the original photograph with as few curves as possible.

All coordinates are the picture's pixels. A symbol is a list of shapes:
  ('path', ink, [contour, ...])   a contour is a list of (x, y) points; a 3-tuple (cx, cy, (x, y))
                                  is a quadratic curve. Holes run the other way round (nonzero).
  ('rect', ink, x, y, w, h, r)    a rounded rectangle
  ('ellipse', ink, x, y, w, h)
  ('line', ink, x1, y1, x2, y2, width)
ink is 'ink' (the legend's color) or 'bg' (the key's own color, for knocked-out parts).

Traced on enlargements: 'zoom(u0, x0, v0, y0, scale)' turns a point of the enlargement back into
picture pixels.
"""
import math


def zoom(u0, x0, v0, y0, scale):
    def point(u, v):
        return (x0 + (u - u0) / scale, y0 + (v - v0) / scale)
    return point


def contour(point, spec):
    """spec: 'M u v L u v Q cu cv u v ...' in enlargement pixels"""
    words = spec.split()
    out, i = [], 0
    while i < len(words):
        cmd = words[i]
        if cmd in 'ML':
            out.append(point(float(words[i + 1]), float(words[i + 2])))
            i += 3
        elif cmd == 'Q':
            c = point(float(words[i + 1]), float(words[i + 2]))
            out.append((c[0], c[1], point(float(words[i + 3]), float(words[i + 4]))))
            i += 5
        else:
            raise ValueError(cmd)
    return out


def path(point, *specs, ink='ink'):
    return ('path', ink, [contour(point, s) for s in specs])


def poly(*points, ink='ink'):
    return ('path', ink, [list(points)])


def rect(x0, y0, x1, y1, r=0, ink='ink'):
    return ('rect', ink, x0, y0, x1 - x0, y1 - y0, r)


def points_of(shape):
    kind = shape[0]
    if kind == 'path':
        for c in shape[2]:
            for p in c:
                if len(p) == 3:
                    yield (p[0], p[1])
                    yield p[2]
                else:
                    yield p
    elif kind in ('rect', 'ellipse'):
        x, y, w, h = shape[2:6]
        yield (x, y)
        yield (x + w, y + h)
    else:
        yield shape[2:4]
        yield shape[4:6]


def box_of(shapes):
    """(x0, y0, x1, y1) of the shapes' ink (curves by their end points and middles)"""
    xs, ys = [], []
    for shape in shapes:
        if shape[0] == 'path':
            for c in shape[2]:
                last = None
                for p in c:
                    if len(p) == 3:
                        mid = (0.25 * last[0] + 0.5 * p[0] + 0.25 * p[2][0],
                               0.25 * last[1] + 0.5 * p[1] + 0.25 * p[2][1])
                        xs += [mid[0], p[2][0]]
                        ys += [mid[1], p[2][1]]
                        last = p[2]
                    else:
                        xs.append(p[0])
                        ys.append(p[1])
                        last = p
        else:
            for x, y in points_of(shape):
                xs.append(x)
                ys.append(y)
    return min(xs), min(ys), max(xs), max(ys)


def mapped(shapes, fx, fy, k=1.0):
    """the shapes with every point moved by x -> fx(x), y -> fy(y); widths and radii scaled by k"""
    def p(q):
        return (fx(q[0]), fy(q[1]))
    out = []
    for shape in shapes:
        kind, ink = shape[0], shape[1]
        if kind == 'path':
            out.append((kind, ink, [[(fx(q[0]), fy(q[1]), p(q[2])) if len(q) == 3 else p(q) for q in c]
                                    for c in shape[2]]))
        elif kind in ('rect', 'ellipse'):
            x, y, w, h = shape[2:6]
            new = (kind, ink, fx(x), fy(y), fx(x + w) - fx(x), fy(y + h) - fy(y))
            out.append(new + ((shape[6] * k,) if kind == 'rect' else ()))
        else:
            out.append((kind, ink, fx(shape[2]), fy(shape[3]), fx(shape[4]), fy(shape[5]), shape[6] * k))
    return out


def fit(shapes, x0, y0, x1, y1):
    """the shapes stretched into the box"""
    a, b, c, d = box_of(shapes)
    kx, ky = (x1 - x0) / (c - a), (y1 - y0) / (d - b)
    return mapped(shapes, lambda x: x0 + (x - a) * kx, lambda y: y0 + (y - b) * ky, min(kx, ky))


def moved(shapes, dx, dy):
    return mapped(shapes, lambda x: x + dx, lambda y: y + dy)


# ---- letters ------------------------------------------------------------

# the stylized x, traced once from the x^y key and used everywhere x is printed
_x = zoom(106, 130, 124, 1450, 36)
X = [path(_x, 'M 118 262 Q 270 150 420 118 Q 475 130 520 220 L 640 440 L 755 268 Q 740 215 655 225 '
              'L 650 150 Q 850 105 1010 125 Q 1060 140 1045 195 Q 930 360 700 590 L 790 760 '
              'Q 840 870 900 885 L 985 860 Q 1025 890 1005 930 Q 860 1060 740 1075 Q 670 1075 610 990 '
              'L 505 805 L 360 990 Q 330 1030 280 1028 L 90 1065 Q 40 1050 60 1010 Q 250 850 450 640 '
              'L 330 360 Q 290 305 220 300 L 130 320 Q 100 290 118 262')]

# the stylized y (the x^y key)
_y = zoom(1226, 155, 196, 1445, 36)
Y = [path(_y, 'M 1308 175 Q 1400 95 1490 88 Q 1535 90 1552 140 Q 1600 280 1645 450 L 1745 225 '
              'Q 1730 180 1660 188 L 1655 140 Q 1740 80 1840 75 Q 1895 90 1880 140 Q 1780 400 1640 660 '
              'Q 1520 880 1420 905 Q 1300 920 1215 860 Q 1205 830 1225 800 L 1280 735 Q 1310 720 1330 750 '
              'Q 1365 790 1400 785 Q 1480 740 1530 660 Q 1540 620 1520 560 L 1430 260 Q 1405 195 1370 195 '
              'L 1320 195 Q 1300 185 1308 175')]

_t = zoom(885, 625, 200, 1315, 26.34)
T = [path(_t, 'M 1045 102 L 1030 230 L 1145 232 Q 1160 240 1150 260 L 1100 305 L 1010 300 '
              'Q 990 420 985 520 Q 975 580 1030 580 L 1105 545 Q 1130 550 1122 580 Q 1040 670 945 690 '
              'Q 855 690 850 590 Q 850 450 885 298 L 830 295 Q 820 270 835 265 L 905 215 '
              'Q 915 170 930 155 Q 980 125 1045 102')]

_th = zoom(1660, 645, 147, 1310, 26.34)
THETA = [path(_th,
              'M 1870 60 Q 1955 60 1990 150 Q 2020 230 2010 330 Q 1990 540 1920 650 Q 1850 765 1760 765 '
              'Q 1680 760 1645 680 Q 1620 610 1625 500 Q 1640 330 1710 200 Q 1780 70 1870 60',
              'M 1855 122 Q 1795 135 1752 230 Q 1722 300 1712 385 L 1940 380 Q 1950 270 1930 195 '
              'Q 1910 120 1855 122',
              'M 1702 432 Q 1685 530 1700 610 Q 1720 710 1780 705 Q 1850 695 1890 600 '
              'Q 1915 520 1925 430 L 1702 432')]

_n = zoom(85, 670, 852, 1315, 26.34)
N = [path(_n, 'M 30 930 Q 90 885 180 868 Q 200 900 195 955 Q 290 870 385 868 Q 462 875 458 950 '
              'L 420 1170 Q 400 1240 440 1235 L 480 1222 Q 500 1230 490 1252 Q 400 1320 330 1333 '
              'Q 268 1335 272 1262 L 318 1010 Q 325 970 290 972 Q 225 990 195 1090 Q 170 1180 155 1275 '
              'Q 100 1320 45 1332 Q 30 1325 35 1305 L 65 1000 Q 70 955 30 960 L 30 930')]

_a = zoom(885, 765, 931, 1315, 26.34)
A = [path(_a,
          'M 1190 902 Q 1220 910 1240 925 L 1300 903 Q 1330 908 1322 940 Q 1290 975 1285 1030 L 1262 1190 '
          'Q 1255 1265 1290 1265 L 1335 1262 Q 1355 1280 1335 1300 Q 1260 1365 1200 1365 '
          'Q 1140 1360 1140 1270 Q 1060 1370 985 1372 Q 880 1360 878 1210 Q 882 1080 990 980 '
          'Q 1080 900 1190 902',
          'M 1105 978 Q 1040 985 1015 1080 Q 1000 1150 1005 1200 Q 1015 1270 1050 1265 '
          'Q 1110 1240 1140 1170 L 1168 1020 Q 1160 975 1105 978')]

_b = zoom(1607, 795, 878, 1300, 26.34)
B = [path(_b,
          'M 1607 912 Q 1670 870 1780 855 Q 1815 865 1808 900 L 1765 1165 Q 1840 1100 1920 1105 '
          'Q 2030 1125 2025 1250 Q 2010 1380 1900 1460 Q 1830 1525 1750 1525 Q 1605 1510 1605 1380 '
          'L 1660 975 Q 1662 930 1610 940 L 1607 912',
          'M 1860 1185 Q 1790 1190 1745 1290 Q 1720 1360 1735 1400 Q 1755 1440 1805 1440 '
          'Q 1860 1420 1885 1340 Q 1905 1240 1860 1185')]

_c = zoom(154, 820, 64, 1320, 24)
C = [path(_c, 'M 470 78 Q 540 85 585 125 Q 590 150 560 165 Q 520 205 490 205 Q 455 150 420 148 '
              'Q 335 165 330 310 Q 330 435 400 435 Q 450 430 525 365 Q 550 370 548 390 '
              'Q 450 510 350 510 Q 215 500 210 365 Q 215 240 310 150 Q 390 80 470 78')]

_sl = zoom(794, 810, 88, 1305, 24)
SLASH = [path(_sl, 'M 1090 135 Q 1120 100 1165 100 L 1178 108 L 850 800 Q 820 830 775 828 '
                   'L 768 815 L 1090 135')]

_e = zoom(1530, 755, 64, 1495, 24)
E = [path(_e,
          'M 1462 320 Q 1475 180 1600 95 Q 1680 40 1760 48 Q 1865 60 1870 150 Q 1855 270 1720 320 '
          'L 1615 355 Q 1600 410 1680 408 Q 1740 390 1825 335 L 1860 370 Q 1770 480 1640 505 '
          'Q 1470 520 1462 320',
          'M 1600 255 Q 1650 245 1690 190 Q 1730 140 1690 130 Q 1625 150 1600 255')]

_pi = zoom(130, 710, 878, 2030, 24)
PI = [path(_pi, 'M 88 1010 Q 140 930 200 915 L 540 920 L 580 940 L 520 1025 L 440 1030 '
                'Q 420 1130 440 1180 Q 455 1215 500 1190 L 535 1215 Q 470 1325 390 1325 '
                'Q 325 1310 330 1240 Q 340 1130 360 1030 L 285 1028 Q 265 1150 245 1260 '
                'Q 170 1330 105 1320 Q 80 1300 100 1275 Q 170 1180 200 1030 Q 140 1025 120 1035 '
                'Q 85 1030 88 1010')]

_i = zoom(842, 490, 926, 2030, 24)
I = [path(_i, 'M 880 1000 Q 900 940 955 935 Q 1005 945 1000 990 Q 990 1035 930 1038 Q 875 1035 880 1000'),
     path(_i, 'M 820 1125 Q 870 1085 950 1078 Q 985 1095 978 1135 L 945 1290 Q 940 1310 985 1305 '
              'Q 990 1330 975 1345 Q 920 1385 870 1390 Q 825 1370 825 1330 L 858 1160 '
              'Q 855 1145 822 1140 L 820 1125')]

_two = zoom(130, 160, 64, 1570, 24)
TWO = [path(_two, 'M 150 200 Q 165 90 330 80 Q 440 100 440 175 Q 425 290 215 470 L 340 480 '
                  'Q 375 465 380 405 L 412 412 L 390 550 L 90 552 L 85 535 Q 310 315 330 240 '
                  'Q 355 140 300 130 Q 260 130 250 190 Q 220 230 160 230 Q 140 225 150 200')]

_one = zoom(818, 950, 112, 1760, 24)
ONE = [path(_one, 'M 752 82 Q 815 68 848 36 L 880 40 L 880 280 Q 890 300 935 305 Q 945 335 905 342 L 780 342 '
                  'Q 745 335 750 305 Q 795 300 800 280 L 800 92 L 762 110 L 752 82')]

# ---- signs --------------------------------------------------------------

_r = zoom(1482, 100, 136, 1625, 24)
SQRT = [path(_r, 'M 1470 310 Q 1490 280 1540 282 L 1600 290 L 1680 500 L 1840 130 Q 1880 90 1955 110 '
                 'Q 1975 140 1945 165 L 1885 180 L 1700 610 Q 1665 650 1615 630 L 1525 370 '
                 'Q 1510 345 1475 340 L 1470 310')]

_nr = zoom(1506, 100, 926, 1490, 24)
NROOT_SIGN = [path(_nr, 'M 1580 1190 Q 1600 1160 1650 1155 L 1700 1165 L 1770 1330 L 1940 1010 '
                        'Q 1990 975 2060 990 Q 2080 1020 2055 1040 L 1995 1055 L 1800 1450 '
                        'Q 1770 1490 1720 1490 L 1640 1240 Q 1625 1215 1590 1220 L 1580 1190')]

_cm = zoom(226, 620, 806, 1580, 24)
COMMA = [path(_cm, 'M 160 930 Q 170 815 300 810 Q 455 820 460 1000 Q 455 1170 370 1290 Q 300 1390 215 1435 '
                   'L 135 1365 Q 290 1210 300 1075 Q 215 1090 190 1030 Q 160 990 160 930')]

_sh = zoom(794, 665, 830, 1590, 24)
SHUFFLE = [('line', 'ink') + _sh(840, 830) + _sh(1185, 1185) + (2.1,),
           ('line', 'ink') + _sh(1062, 942) + _sh(1190, 812) + (2.1,),
           ('line', 'ink') + _sh(845, 1165) + _sh(955, 1060) + (2.1,),
           poly(_sh(1035, 805), _sh(1208, 790), _sh(1232, 970), _sh(1198, 970), _sh(1178, 828),
                _sh(1035, 838)),
           poly(_sh(1198, 1025), _sh(1232, 1028), _sh(1215, 1210), _sh(1032, 1202), _sh(1032, 1170),
                _sh(1182, 1175))]

_an = zoom(1458, 920, 758, 1895, 24)
ANGLE = [path(_an,
              'M 1440 1215 L 1805 785 L 1865 830 L 1715 1005 Q 1825 1065 1830 1170 L 1945 1170 '
              'Q 1985 1215 1945 1255 L 1470 1255 Q 1425 1245 1440 1215',
              'M 1560 1170 L 1748 1170 Q 1740 1100 1665 1065 L 1560 1170')]

# the degrees, minutes and seconds marks
_d = zoom(1375, 750, 743, 1360, 12.3)


def _tick(u):
    return poly(_d(u, 765), _d(u + 62, 752), _d(u + 55, 905), _d(u + 22, 912), _d(u + 12, 880))


DMS = [('path', 'ink', [contour(_d, 'M 1381 825 Q 1381 757 1457 757 Q 1533 757 1533 825 Q 1533 893 1457 893 '
                                    'Q 1381 893 1381 825'),
                        contour(_d, 'M 1435 825 Q 1435 847 1457 847 Q 1479 847 1479 825 Q 1479 803 1457 803 '
                                    'Q 1435 803 1435 825')]),
       _tick(1638), _tick(1822), _tick(1924)]

STO_ARROW = [poly((146.2, 1763), (158.8, 1769.7), (146.4, 1777.2))]

# the compact "!,∞,→" of the 9 key
_bg = zoom(885, 700, 480, 1760, 12.18)
BANG = [poly(_bg(935, 470), _bg(992, 458), _bg(976, 625), _bg(950, 628)),
        ('ellipse', 'ink') + _bg(933, 642) + (64 / 12.18, 52 / 12.18),
        ('path', 'ink', [
            contour(_bg, 'M 1118 598 Q 1120 545 1180 545 Q 1215 548 1232 572 Q 1255 545 1295 545 '
                         'Q 1345 550 1343 598 Q 1335 648 1280 650 Q 1250 650 1230 622 Q 1205 650 1170 650 '
                         'Q 1120 648 1118 598'),
            contour(_bg, 'M 1154 598 Q 1154 614 1178 614 Q 1200 614 1200 598 Q 1200 582 1178 582 '
                         'Q 1154 582 1154 598'),
            contour(_bg, 'M 1258 598 Q 1258 614 1282 614 Q 1306 614 1306 598 Q 1306 582 1282 582 '
                         'Q 1258 582 1258 598')]),
        *fit(COMMA, 712.3, 1773.4, 718.8, 1782.4), *fit(COMMA, 739.4, 1773.4, 746.0, 1782.4),
        path(_bg, 'M 1460 588 L 1598 586 L 1590 535 L 1660 597 L 1590 660 L 1602 610 L 1460 608 '
                  'Q 1448 598 1460 588')]

# +/-: the plus high, the minus low
CHS = [rect(296.0, 1574.0, 300.2, 1594.0, 0.3), rect(288.0, 1582.0, 308.0, 1586.2, 0.3),
       poly((321.4, 1572.4), (325.2, 1572.4), (309.2, 1607.0), (305.2, 1607.0)),
       rect(322.4, 1595.8, 343.2, 1600.2, 0.3)]

LPAREN = [('path', 'ink', [[(461.0, 1572.0), (447.0, 1590.0, (461.4, 1608.4)), (464.4, 1606.0),
                           (452.0, 1590.0, (464.2, 1574.2))]])]
RPAREN = [('path', 'ink', [[(495.0, 1572.0), (509.0, 1590.0, (495.0, 1608.4)), (492.0, 1606.0),
                           (504.0, 1590.0, (492.2, 1574.2))]])]

COLON = [('ellipse', 'ink', 1009.2, 2031.4, 7.2, 7.2), ('ellipse', 'ink', 1009.2, 2041.6, 7.2, 7.2)]
SEMICOLON = [('ellipse', 'ink', 1009.2, 2165.2, 7.2, 7.2)] + fit(COMMA, 1009.0, 2175.6, 1016.4, 2187.0)

# ---- icons --------------------------------------------------------------


def _offset(line, d):
    """a closed polygon moved d to the left of its direction of travel (mitered corners)"""
    out = []
    n = len(line)
    for i in range(n):
        p, q, r = line[i - 1], line[i], line[(i + 1) % n]

        def normal(a, b):
            dx, dy = b[0] - a[0], b[1] - a[1]
            length = math.hypot(dx, dy)
            return (dy / length, -dx / length)
        n1, n2 = normal(p, q), normal(q, r)
        k = d / max(0.2, 1 + n1[0] * n2[0] + n1[1] * n2[1])
        out.append((q[0] + (n1[0] + n2[0]) * k, q[1] + (n1[1] + n2[1]) * k))
    return out


# the house: one stroked outline of eleven straight lines
_HOUSE = [(151.6, 1131.3), (173.0, 1153.4), (167.0, 1153.4), (167.0, 1170.6), (151.2, 1170.6),
          (151.2, 1158.5), (143.1, 1158.5), (143.1, 1170.6), (135.9, 1170.6), (135.9, 1153.4),
          (130.3, 1153.4)]
HOUSE = [('path', 'ink', [_offset(_HOUSE, 1.45), _offset(_HOUSE, -1.45)[::-1]])]

# two axes with arrows, and a curve
PLOT = [rect(336.6, 1077, 338.6, 1095.3), poly((335.2, 1078.4), (337.6, 1073.0), (340.2, 1078.4)),
        rect(336.6, 1093.4, 356.5, 1095.3), poly((354.8, 1091.8), (359.5, 1094.3), (354.8, 1096.8)),
        ('path', 'ink', [[(338.6, 1088.4), (341.0, 1082.0, (345.6, 1082.0)), (348.0, 1082.0, (351.2, 1084.4)),
                          (353.0, 1085.2, (354.6, 1082.0)), (357.4, 1075.7), (358.7, 1076.8),
                          (356.0, 1082.6), (353.6, 1086.6, (350.6, 1086.0)), (348.2, 1083.8, (345.4, 1083.8)),
                          (342.4, 1084.2, (339.7, 1090.2))]])]

# two rectangles, one an outline and one filled
VIEW = [rect(750.0, 1073.9, 771.0, 1075.9), rect(750.0, 1073.9, 752.0, 1089.3),
        rect(750.0, 1087.2, 758.0, 1089.3), rect(768.9, 1073.9, 771.0, 1081.5),
        rect(757.5, 1080.7, 778.9, 1095.3, 0.6)]

# a rounded rectangle with a question mark
_q = [(759.5, 979.3), (760.3, 975.4, (765.2, 975.3)), (771.6, 975.4, (771.4, 980.7)),
      (771.2, 984.3, (767.3, 986.5)), (766.4, 987.3, (766.4, 989.8)), (763.0, 989.8),
      (763.0, 985.7, (765.6, 984.0)), (768.1, 982.8, (768.0, 980.6)), (767.9, 978.2, (765.2, 978.1)),
      (762.9, 978.1, (762.5, 980.2))]
HELP = [rect(753.7, 973.7, 777.1, 996.1, 5), ('path', 'bg', [_q]),
        ('ellipse', 'bg', 762.7, 991.0, 4.4, 4.4)]

# a rounded rectangle with the x
SYMB = [rect(342.8, 973.7, 366.4, 997.1, 4.5)] + [
    (s[0], 'bg', s[2]) for s in fit(X, 347.6, 979.0, 362.2, 992.2)]

# a grid: a rounded rectangle with lines
NUM = [('path', 'ink', [
    [(339.6, 1175.0), (361.4, 1175.0), (363.8, 1175.0, (363.8, 1177.4)), (363.8, 1194.6),
     (363.8, 1197.0, (361.4, 1197.0)), (339.6, 1197.0), (337.2, 1197.0, (337.2, 1194.6)),
     (337.2, 1177.4), (337.2, 1175.0, (339.6, 1175.0))],
    *[[(x0, y0), (x0, y1), (x1, y1), (x1, y0)]
      for x0, x1 in ((339.2, 349.6), (351.7, 361.9))
      for y0, y1 in ((1176.8, 1181.6), (1183.4, 1188.3), (1190.0, 1195.0))]])]

# three dots and three bars
MENU = [r for y in (1176.3, 1184.9, 1193.8) for r in
        (rect(749.0, y - 2.3, 754.0, y + 2.3, 1.3), rect(758.8, y - 2.3, 776.0, y + 2.3, 1.3))]

# the arrow before Setup (the Symb key's; the others are the same, 100 and 200 lower)
SETUP_ARROW = [poly((275.1, 1004.1), (276.8, 1004.1), (276.8, 1009.9), (287.2, 1009.9), (287.2, 1006.4),
                    (293.1, 1010.7), (287.2, 1014.8), (287.2, 1011.5), (275.1, 1011.5))]

# the Mem key's box: a body, a five-sided lid, the latch and three lines of handle
_KEY_DARK = 'bg'
TOOLBOX = [poly((281.0, 1316.0), (289.0, 1304.8), (339.4, 1304.8), (346.8, 1316.0), (346.8, 1341.7),
                (281.0, 1341.7)),
           rect(281.0, 1321.9, 346.8, 1324.1, 0, _KEY_DARK),
           rect(309.0, 1315.8, 319.4, 1330.8, 3, _KEY_DARK), rect(311.4, 1318.0, 317.0, 1328.4, 1.5),
           rect(301.4, 1298.8, 326.6, 1301.6, 0.8), rect(301.4, 1298.8, 304.0, 1305.0),
           rect(324.0, 1298.8, 326.6, 1305.0)]


def _dashed(x0, y0, x1, y1, s=2.4):
    """a box whose lines are eight small boxes: four corners and the middles of four sides"""
    out = []
    xm, ym = (x0 + x1) / 2, (y0 + y1) / 2
    for x, y, i, j in ((x0, y0, 1, 1), (x1, y0, -1, 1), (x1, y1, -1, -1), (x0, y1, 1, -1)):
        pts = [(x, y), (x + 3.7 * i, y), (x + 3.7 * i, y + s * j), (x + s * i, y + 3.7 * j), (x, y + 3.7 * j)]
        out.append(poly(*(pts if i == j else pts[::-1])))
    out += [rect(xm - 2.1, y0, xm + 2.1, y0 + s, 0.3), rect(xm - 2.1, y1 - s, xm + 2.1, y1, 0.3),
            rect(x0, ym - 2.5, x0 + s, ym + 2.5, 0.3), rect(x1 - s, ym - 2.5, x1, ym + 2.5, 0.3)]
    return out


_tm = zoom(1427, 430, 423, 1300, 11.2)
TEMPLATE = (_dashed(428.9, 1299.0, 442.8, 1315.7) + _dashed(428.9, 1323.0, 442.8, 1339.9)
            + _dashed(470.9, 1312.9, 485.4, 1330.2) + _dashed(505.9, 1309.2, 520.6, 1326.6)
            + [rect(425.4, 1318.4, 446.4, 1320.9, 0.5),
               poly(_tm(1695, 590), _tm(1740, 576), _tm(1778, 688), _tm(1862, 497), _tm(2065, 497),
                    _tm(2065, 513), _tm(1875, 513), _tm(1788, 740), _tm(1755, 746), _tm(1718, 612),
                    _tm(1695, 606)),
               rect(500.8, 1304.6, 503.8, 1332.4, 0.8), rect(525.4, 1304.6, 528.4, 1332.4, 0.8)]
            + fit(COMMA, 448.3, 1326.6, 453.3, 1335.8) + fit(COMMA, 489.8, 1326.6, 494.8, 1335.8))

_bs = zoom(88, 930, 743, 1300, 12.3)
BACKSPACE = [path(_bs, 'M 100 998 L 405 770 L 780 770 Q 835 775 835 830 L 835 1165 Q 830 1225 770 1228 '
                       'L 405 1228 L 100 998'),
             poly(_bs(432, 885), _bs(482, 842), _bs(585, 945), _bs(697, 842), _bs(747, 885), _bs(642, 998),
                  _bs(742, 1105), _bs(692, 1153), _bs(585, 1050), _bs(478, 1153), _bs(432, 1105),
                  _bs(535, 998), ink='bg')]

# the quoted box of the ( ) key
_qb = zoom(55, 425, 989, 1625, 10.65)
QUOTE_BOX = ([poly(_qb(80, 995), _qb(128, 990), _qb(118, 1112), _qb(92, 1116)),
              poly(_qb(335, 995), _qb(390, 990), _qb(376, 1112), _qb(348, 1116))]
             + _dashed(434.6, 1629.4, 448.9, 1644.8))

_qt = zoom(926, 380, 740, 2170, 11.1)
QUOTES = [poly(_qt(912 + d, 727), _qt(972 + d, 712), _qt(958 + d, 835), _qt(932 + d, 838))
          for d in (0, 83, 306, 390)]

SPACE = [('path', 'ink', [[(752.0, 2124.0), (756.3, 2124.0), (756.3, 2134.8), (797.9, 2134.8), (797.9, 2124.0),
                           (802.2, 2124.0), (802.2, 2137.0), (802.2, 2139.2, (800.0, 2139.2)),
                           (754.2, 2139.2), (752.0, 2139.2, (752.0, 2137.0))]])]
DOT = [('ellipse', 'ink', 551.9, 2123.0, 13.4, 13.4)]
EQUALS = [rect(545.0, 2168.0, 571.2, 2173.6, 2), rect(545.0, 2178.2, 571.2, 2183.8, 2)]
UNDERSCORE = [rect(765.0, 2176.6, 789.0, 2183.0, 2)]


def _x_at(x0, y0, x1, y1):
    return fit(X, x0, y0, x1, y1)


def _n_over_root():
    return fit(N, 98.0, 1487.2, 109.6, 1497.6) + NROOT_SIGN


# a key's symbol by the name legends.py gives it
SYMBOLS = {
    'house': HOUSE, 'plot': PLOT, 'view': VIEW, 'help': HELP, 'symb': SYMB, 'num': NUM, 'menu': MENU,
    'setup_arrow': SETUP_ARROW, 'toolbox': TOOLBOX, 'template': TEMPLATE, 'backspace': BACKSPACE,
    'xttn': (_x_at(597.0, 1315.5, 615.0, 1333.6) + T + THETA + N),
    'abc': A + B + SLASH + C,
    'dms': DMS,
    'x_y': X + Y,
    'nroot': _n_over_root(),
    'x_2': _x_at(130.9, 1579.3, 158.0, 1605.6) + TWO,
    'sqrt': SQRT,
    'abs': [rect(262.7, 1621.2, 265.9, 1648.0, 1.5), rect(293.4, 1621.2, 296.2, 1648.0, 1.4)]
    + _x_at(267.8, 1625.2, 290.4, 1644.0),
    'e_x': E + _x_at(772.4, 1488.0, 785.2, 1499.8),
    'sup_x': _x_at(944.0, 1488.2, 957.1, 1501.6),
    'x_inv': _x_at(915.9, 1762.0, 937.2, 1781.5) + [rect(940.4, 1763.0, 947.0, 1765.4, 1)] + ONE,
    'quote_box': QUOTE_BOX, 'shuffle': SHUFFLE, 'comma': COMMA, 'sto_arrow': STO_ARROW, 'bang': BANG,
    'angle': ANGLE, 'chs': CHS, 'lparen': LPAREN, 'rparen': RPAREN,
    'colon': COLON, 'semicolon': SEMICOLON, 'italic_i': I, 'pi': PI, 'space': SPACE, 'dot': DOT, 'equals': EQUALS,
    'underscore': UNDERSCORE, 'quotes': QUOTES,
}
# the Plot and Num keys' arrows are the Symb key's, lower
OFFSET = {('setup_arrow', 6): (0, 100), ('setup_arrow', 11): (0, 200)}
