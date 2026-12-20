#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Write a first face of the HP 10bII+: our own plain drawing of the calculator, until the finished one comes.

    python3 -B hp10bii/tools/gen_face_10b.py hp10bii/faces

Positions are in the pixels of one photograph of the calculator (568 by 1011), times SCALE. The keys are
numbered across the rows, 0 to 39 (code = row * 5 + column); page/keys.js and the core's matrix go by
the same numbers (hp10bii/data/keys-10bii.tsv). The legends are the ones on the calculator, written in our own font.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'hp30b', 'tools'))
import gen_face as G  # noqa: E402   (the 30b's: the emblem and the drawn signs)

SCALE = 2
SIZE = (568, 1011)
WINDOW = (52, 94, 466, 116)          # the glass, in photo pixels
WHITE, ORANGE, BLUE_SHIFT = '#f2f2ee', '#e0773a', '#5aa9d8'
COLUMNS = (96, 196, 283, 376, 473)
# centre of each row of keys, and the height of its keys
ROWS = ((322, 42), (409, 40), (497, 40), (578, 40), (661, 52), (742, 52), (832, 52), (912, 52))

# (on the key, the orange legend under it, the label printed above it): rows of five keys, left to right.
KEYS = (
    ('N', '×P/YR', 'AccInt'), ('I/YR', 'NOM%', 'YTM'), ('PV', 'EFF%', 'PRICE'), ('PMT', 'P/YR', 'CPN%'), ('FV', 'AMORT', 'CALL'),
    ('INPUT', 'DATE', 'D.MY/M.DY'), ('MU', 'ΔDAYS', '360/Act'), ('CST', 'IRR/YR', 'Semi/Ann'), ('PRC', 'NPV', 'SetDate'), ('MAR', 'Beg/End', 'MatDate'),
    ('K', 'SWAP', 'UNITS'), ('%', '%CHG', 'SP'), ('CFj', 'Nj', 'VC'), ('Σ+', 'Σ−', 'FC'), ('<-', 'RND', 'PROFIT'),
    ('+/-', 'E', 'SL'), ('RCL', 'STO', 'SOYD'), ('→M', 'C STAT', 'DB'), ('RM', '(', 'HYP'), ('M+', ')', 'INV'),
    ('up', '', ''), ('7', 'x̄,ȳ', 'Σx²'), ('8', 'Sx,Sy', 'Σy²'), ('9', 'σx,σy', 'Σxy'), ('÷', '1/x', 'SIN'),
    ('down', '', ''), ('4', 'x̂,r', 'n'), ('5', 'ŷ,m', 'Σx'), ('6', 'x̄w,b', 'Σy'), ('×', 'yˣ', 'COS'),
    ('C', 'C ALL', 'C MEM'), ('1', 'eˣ', 'REGR'), ('2', 'LN', 'df,t⇄P'), ('3', 'n!', 'Z⇄P'), ('−', '√x', 'TAN'),
    ('ON', 'OFF', 'Alg/Chain'), ('0', 'π', 'ₙPᵣ'), ('.', ',/.', 'ₙCᵣ'), ('=', 'DISP', 'RAND'), ('+', 'x²', 'Rad/Deg'),
)
# Stand-ins for signs our font lacks, until the finished face draws them.
PLAIN = {'Σ': 'Sum', 'Δ': 'd', 'σ': 's', 'π': 'pi', '√': 'sqrt ', '→': '->', '⇄': '<>', '²': '2', 'ˣ': '^x',
         'ₙ': 'n', 'ᵣ': 'r', '\u0302': '', '\u0304': '', 'ŷ': 'y', 'ȳ': 'y', '−': '-', '×': '*', '÷': '/'}


def plain(value):
    return ''.join(PLAIN.get(c, c) for c in value)


BOXED = {'HYP', 'INV', 'C MEM'}       # printed in a blue box
BODY = ('#4a4a4a', '#232323', '#161616', '#0b0b0b')
TRAVEL = 3


def box(code):
    row, column = divmod(code, 5)
    y, h = ROWS[row]
    w = 70 if row < 4 else 66
    if KEYS[code][0] in ('up', 'down'):
        w, h = 64, 34
    x = COLUMNS[column] - (4 if column == 0 and row >= 4 else 0)
    return x - w / 2, y - h / 2, w, h


def draw_key(f, code):
    x, y, w, h = box(code)
    primary, shifted, _ = KEYS[code]
    radius = h / 2 if h < 46 else 14
    f.fill(x, y + TRAVEL, w, h, BODY[3], radius)
    for state in (0, 1):
        f.when = 'when key %d %d ' % (code, state)
        t = y + state * TRAVEL
        top = BLUE_SHIFT if primary == 'up' else ORANGE if primary == 'down' else BODY[0]
        bottom = '#2d7bad' if primary == 'up' else '#b2531f' if primary == 'down' else BODY[1]
        f.rect(x, t, w, h, radius, 'gradient %s %s' % (top, bottom), ' stroke %s 1' % BODY[3])
        if state:
            f.shade(x, t, w, h * .4, '#00000050', '#00000000', radius)
        f.key_width, f.white = w, WHITE
        cx = x + w / 2
        if primary in ('up', 'down'):
            G.legend(f, cx, t + h / 2, 17, '#101010', primary, top)
        elif shifted:
            G.legend(f, cx, t + h * .34, 17, WHITE, plain(primary), BODY[0])
            f.text(cx, t + h * .76, 10.5 if len(shifted) < 7 else 9, ORANGE, plain(shifted))
        else:
            G.legend(f, cx, t + h * .5, 17, WHITE, plain(primary), BODY[0])
    f.when = ''
    pad = 6
    return 'key %d %s cover %s travel %s' % (
        code, f.box(x - pad / 2, y - pad / 2, w + pad, h + pad),
        f.box(x - pad, y - pad - 4, w + 2 * pad, h + 2 * pad + TRAVEL + 8), f.n(TRAVEL))


def case(f):
    f.shade(0, 0, 568, 1011, '#3b3b3b', '#161616', 30)
    f.shade(6, 6, 556, 999, '#202020', '#101010', 27)
    # the silver top with the glass
    f.shade(14, 8, 540, 240, '#d9d9d9', '#a9a9ab', 24)
    f.fill(14, 120, 540, 128, '#b9b9bb')
    f.across(14, 8, 540, 240, '#ffffff30', '#00000020', 24)
    G.emblem(f, 430, 26, 84, 84 * 98 / 155, {
        '#121215': '#262424', '#535355': '#4a4848', '#252527': '#141214', '#f3f0ed': '#fcfcfd',
        '#a6a5a7': '#dedee0', '#f5f3f1': '#fdfdfe', '#77777a': '#8c8c90', '#262628': '#141214'})
    f.text(58, 40, 25, '#26262a', 'HP 10bII+', 'regular', 'left')
    f.text(58, 69, 25 * 1.0, '#26262a', 'Financial Calculator', 'regular', 'left')
    x, y, w, h = WINDOW
    f.fill(x - 8, y - 8, w + 16, h + 16, '#6d6d70', 8)
    f.fill(x - 4, y - 4, w + 8, h + 8, '#1b1b1c', 6)
    f.fill(x, y, w, h, G.PAPER, 3)
    f.shade(x, y, w, 8, '#00000050', '#00000000', 3)


def decoration(f):
    for code, (_, _, above) in enumerate(KEYS):
        if not above:
            continue
        x, y, w, h = box(code)
        cx, cy = x + w / 2, y - 15
        if above in BOXED:
            f.fill(cx - 30, cy - 10, 60, 19, '#3f87c0' if above != 'INV' else '#3f87c0', 3)
            f.text(cx, cy, 13, WHITE, plain(above))
        else:
            f.text(cx, cy, 13.5, ORANGE if code >= 20 else WHITE, plain(above))


def face():
    f = G.Face(SCALE)
    head = ['face 1', '# HP 10bII+: our own plain drawing of the calculator.',
            '# Generated by tools/gen_face_10b.py: edit that, not this file.',
            'size %d %d' % (SIZE[0] * SCALE, SIZE[1] * SCALE), 'aspect free', 'background #00000000']
    head += ['font %s "PrimeJost-%s.ttf"' % (name, style)
             for name, style in (('regular', 'Regular'), ('medium', 'Medium'), ('bold', 'Bold'))]
    x, y, w, h = (v * SCALE for v in WINDOW)
    w, h = 2 * round(w / 2), 2 * round(h / 2)
    head += ['display %d %d %d %d %s %s' % (round(x), round(y), w, h, G.PAPER, G.LCD_INK), 'matrix %d %d' % (w // 2, h // 2)]
    case(f)
    decoration(f)
    hot = [draw_key(f, code) for code in range(40)]
    return '\n'.join(head + hot + f.lines) + '\n'


if __name__ == '__main__':
    with open(os.path.join(sys.argv[1], '10b.face'), 'w', encoding='utf-8', newline='\n') as file:
        file.write(face())
