# SPDX-License-Identifier: GPL-2.0-or-later
"""What is printed on each key, and where the keys are on the reference picture (its pixels).

Each key: code and name as in the page's keys table, the well (the black opening) x y w h, and its
legends by zone: "top" (the key's top), "blue" (the shifted legend) and "orange" (the alpha
letter), both on the key's front. A legend is (kind, value[, x0, x1]): "t" a text set in Jost,
"s" a traced symbol (symbols.py); x0 x1 limit the search for its ink where a zone holds two.
"""

# wells found by thresholding the picture
COL = (87, 250, 413, 576, 739, 902)
ROW = (1283, 1417, 1552, 1687, 1822, 1957, 2091)
NUM = (250, 467, 685)

BIG, SMALL, METAL = 'big', 'small', 'metal'


def black(code, name, x, y, w, h, kind, top, blue):
    return dict(code=code, name=name, well=(x, y, w, h), kind=kind, top=top, blue=blue, orange=[])


def metal(code, name, x, row, w, top, blue=(), orange=(), face='white'):
    return dict(code=code, name=name, well=(x, ROW[row], w, 104), kind=METAL, face=face,
                top=list(top), blue=list(blue), orange=list(orange))


def t(value, *x):
    return ('t', value) + x


def s(value, *x):
    return ('s', value) + x


KEYS = [
    black(0, 'apps', 85, 971, 134, 107, BIG, [t('Apps')], [t('Info')]),
    black(1, 'symb', 248, 958, 134, 73, SMALL, [t('Symb', 255, 340), s('symb', 340, 372)],
          [s('setup_arrow', 265, 293), t('Setup', 294, 370)]),
    black(3, 'help', 736, 958, 134, 73, SMALL, [s('help', 748, 782), t('Help', 785, 862)], [t('User')]),
    black(4, 'esc', 899, 970, 134, 109, BIG, [t('Esc')], [t('Clear')]),
    black(5, 'home', 85, 1111, 134, 107, BIG, [s('house')], [t('Settings')]),
    black(6, 'plot', 248, 1058, 134, 73, SMALL, [t('Plot', 255, 325), s('plot', 328, 372)],
          [s('setup_arrow', 265, 293), t('Setup', 294, 370)]),
    black(9, 'view', 736, 1058, 134, 73, SMALL, [s('view', 746, 783), t('View', 784, 862)], [t('Copy')]),
    black(10, 'cas', 899, 1111, 134, 107, BIG, [t('CAS')], [t('Settings')]),
    black(11, 'num', 248, 1158, 134, 73, SMALL, [t('Num', 255, 330), s('num', 332, 372)],
          [s('setup_arrow', 265, 293), t('Setup', 294, 370)]),
    black(13, 'menu', 736, 1158, 134, 73, SMALL, [s('menu', 746, 780), t('Menu', 781, 862)], [t('Paste')]),

    metal(14, 'vars', COL[0], 0, 129, [t('Vars')], [t('Chars')], [t('A')]),
    metal(15, 'toolbox', COL[1], 0, 129, [s('toolbox')], [t('Mem')], [t('B')], face='dark'),
    metal(16, 'template', COL[2], 0, 129, [s('template')], [t('Units')], [t('C')]),
    metal(17, 'xttn', COL[3], 0, 129, [s('xttn')], [t('Define')], [t('D')]),
    metal(18, 'frac', COL[4], 0, 129, [s('abc')], [s('dms', 748, 800)], [t('E')]),
    metal(19, 'bksp', COL[5], 0, 129, [s('backspace')], [t('Del')]),

    metal(20, 'pow', COL[0], 1, 129, [s('x_y')], [s('nroot', 95, 150)], [t('F')]),
    metal(21, 'sin', COL[1], 1, 129, [t('SIN')], [t('ASIN')], [t('G')]),
    metal(22, 'cos', COL[2], 1, 129, [t('COS')], [t('ACOS')], [t('H')]),
    metal(23, 'tan', COL[3], 1, 129, [t('TAN')], [t('ATAN')], [t('I')]),
    metal(24, 'ln', COL[4], 1, 129, [t('LN')], [s('e_x', 748, 800)], [t('J')]),
    metal(25, 'log', COL[5], 1, 129, [t('LOG')], [t('10', 910, 943), s('sup_x', 945, 968)], [t('K')]),

    metal(26, 'square', COL[0], 2, 129, [s('x_2')], [s('sqrt', 95, 140)], [t('L')]),
    metal(27, 'chs', COL[1], 2, 129, [s('chs')], [s('abs', 255, 310)], [t('M')]),
    metal(28, 'paren', COL[2], 2, 129, [s('lparen', 445, 470), s('rparen', 485, 510)],
          [s('quote_box', 420, 470)], [t('N')]),
    metal(29, 'comma', COL[3], 2, 129, [s('comma', 605, 645), s('shuffle', 655, 695)],
          [t('Eval')], [t('O')]),
    metal(30, 'enter', COL[4], 2, 292, [t('Enter')], [t('≈')]),

    metal(31, 'eex', COL[0], 3, 129, [t('EEX')], [t('Sto', 95, 141), s('sto_arrow', 142, 162)], [t('P')]),
    metal(32, '7', NUM[0], 3, 183, [t('7')], [t('List')], [t('Q')], face='num'),
    metal(33, '8', NUM[1], 3, 183, [t('8')], [t('{', 478, 496), t('}', 500, 520)], [t('R')], face='num'),
    metal(34, '9', NUM[2], 3, 183, [t('9')], [s('bang', 695, 775)], [t('S')], face='num'),
    metal(35, 'div', COL[5], 3, 129, [t('÷')], [s('x_inv', 910, 965)], [t('T')]),

    metal(36, 'alpha', COL[0], 4, 129, [t('ALPHA')], [t('alpha')], face='orange'),
    metal(37, '4', NUM[0], 4, 183, [t('4')], [t('Matrix')], [t('U')], face='num'),
    metal(38, '5', NUM[1], 4, 183, [t('5')], [t('[', 478, 496), t(']', 500, 522)], [t('V')], face='num'),
    metal(39, '6', NUM[2], 4, 183, [t('6')], [s('compare', 695, 775)], [t('W')], face='num'),
    metal(40, 'mul', COL[5], 4, 129, [t('×')], [s('angle', 910, 950)], [t('X')]),

    metal(41, 'shift', COL[0], 5, 129, [t('Shift')], face='blue'),
    metal(42, '1', NUM[0], 5, 183, [t('1')], [t('Program')], [t('Y')], face='num'),
    metal(43, '2', NUM[1], 5, 183, [t('2')], [s('italic_i', 478, 510)], [t('Z')], face='num'),
    metal(44, '3', NUM[2], 5, 183, [t('3')], [s('pi', 695, 745)], [t('#')], face='num'),
    metal(45, 'minus', COL[5], 5, 129, [t('−')], [t('Base')], [s('colon')]),

    metal(46, 'on', COL[0], 6, 129, [t('On')], [t('Off')]),
    metal(47, '0', NUM[0], 6, 183, [t('0')], [t('Notes', 258, 345)], [s('quotes')], face='num'),
    metal(48, 'dot', NUM[1], 6, 183, [s('dot')], [s('equals')], face='num'),
    metal(49, 'space', NUM[2], 6, 183, [s('space')], [s('underscore')], face='num'),
    metal(50, 'plus', COL[5], 6, 129, [t('+')], [t('Ans')], [s('semicolon')]),
]

# cap inside the well: left, top, right, bottom insets; and the line where the top meets the front
CAP = {BIG: (7, 11, 8, 7), SMALL: (7, 11, 7, 7), METAL: (4, 8, 5, 4)}
SPLIT = {BIG: 71, SMALL: 43, METAL: 66}
TRAVEL = {BIG: 4, SMALL: 3, METAL: 4}


def cap_box(key):
    x, y, w, h = key['well']
    l, top, r, b = CAP[key['kind']]
    return (x + l, y + top, x + w - r, y + h - b)


def split_of(key):
    return key['well'][1] + SPLIT[key['kind']]
