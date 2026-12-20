# SPDX-License-Identifier: GPL-2.0-or-later
"""Outlines for the symbols Jost does not have: the ones shared with our HP Prime face, unchanged.
Shapes are (kind, ink, ...) lists; fit() stretches one into a box."""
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


_r = zoom(1482, 100, 136, 1625, 24)


SQRT = [path(_r, 'M 1470 310 Q 1490 280 1540 282 L 1600 290 L 1680 500 L 1840 130 Q 1880 90 1955 110 '
                 'Q 1975 140 1945 165 L 1885 180 L 1700 610 Q 1665 650 1615 630 L 1525 370 '
                 'Q 1510 345 1475 340 L 1470 310')]


_nr = zoom(1506, 100, 926, 1490, 24)


NROOT_SIGN = [path(_nr, 'M 1580 1190 Q 1600 1160 1650 1155 L 1700 1165 L 1770 1330 L 1940 1010 '
                        'Q 1990 975 2060 990 Q 2080 1020 2055 1040 L 1995 1055 L 1800 1450 '
                        'Q 1770 1490 1720 1490 L 1640 1240 Q 1625 1215 1590 1220 L 1580 1190')]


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
