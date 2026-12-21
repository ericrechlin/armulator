#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Write the HP 35s's face: our own drawing of the calculator, from the photograph's sizes and layout.

    python3 -B hp35s/tools/gen_face_35s.py hp35s/faces

Positions are in the pixels of the photograph of the calculator (774 by 1443), times SCALE. The keys are
numbered as they sit, row by row from the top (data/keys-face.tsv): R/S is 0, + is 38, and the four arrow keys
(up, left, right, down) are 39 to 42. The page maps these numbers to the core's keyboard matrix. Every legend
is typed in our font (Jost, single-story a); the signs it lacks are drawn here from shapes; the emblem is the
Emu48+ 50g face's, moved and scaled only.

The keys press as the Voyager faces' do (the cap slides up while its front grows), and have the 20b's and
30b's shape: a rounded cap in a well, with the shifted legends printed on its lower part.
"""
import csv
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'hp30b', 'tools'))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'hp10bii', 'tools'))
import gen_face as G  # noqa: E402
import gen_face_10b as T  # noqa: E402
import functools  # noqa: E402
G.advance = functools.lru_cache(None)(G.advance)

SCALE = 2
SIZE = (774, 1443)
PLATE, WHITE, YELLOW, BLUE, RED = '#2e2a25', '#f5f2ec', '#f2b81c', '#4aa8d8', '#e2686a'
PAPER, LCD_INK = '#96ab9d', '#141a12'
# The glass the page paints (hp35s/page: 84 by 22 dots, so 3.818 to 1), in photo pixels, centred in the photo's window.
WINDOW = (130, 182, 520, 181)            # the glass opening in the photograph
GLASS_W = 500
GLASS = (WINDOW[0] + (WINDOW[2] - GLASS_W) / 2, 0, GLASS_W, 0)
KEY_H = 66


# ---- the case -----------------------------------------------------------------------------------------------

# The silhouette of the case, measured on the photograph: its left and right edges by height.
EDGE = ((48, 53, 726), (180, 46, 733), (300, 42, 736), (420, 40, 738), (660, 38.5, 739), (900, 39, 737),
        (1020, 41, 735.5), (1140, 43, 731.5), (1260, 47, 728), (1320, 48, 726.5), (1370, 55, 719))
TOP, BOTTOM = 37, 1396


def edges(y):
    """the left and right edge of the case at height y (between the measured points)"""
    pts = EDGE
    if y <= pts[0][0]:
        return pts[0][1], pts[0][2]
    for (ya, la, ra), (yb, lb, rb) in zip(pts, pts[1:]):
        if ya <= y <= yb:
            t = (y - ya) / (yb - ya)
            t = t * t * (3 - 2 * t) * .35 + t * .65           # a little rounder than straight lines
            return la + (lb - la) * t, ra + (rb - ra) * t
    return pts[-1][1], pts[-1][2]


def silhouette(left=0, right=0, top=0, bottom=0, radius=26):
    """a closed outline of the case, moved in by the given amounts, as path commands"""
    import math
    t, b = TOP + top, BOTTOM - bottom
    r = radius
    pts = []
    ys = [t + r + i * 6 for i in range(int((b - t - 2 * r) / 6) + 1)] + [b - r]
    # top edge, right corner, right side, bottom right corner, bottom edge, left side
    xl0, xr0 = edges(t + r)
    xl1, xr1 = edges(b - r)
    pts.append((xl0 + left + r, t))
    for a in range(0, 91, 10):
        pts.append((xr0 - right - r + r * math.sin(math.radians(a)), t + r - r * math.cos(math.radians(a))))
    for y in ys:
        pts.append((edges(y)[1] - right, y))
    for a in range(0, 91, 10):
        pts.append((xr1 - right - r + r * math.cos(math.radians(a)), b - r + r * math.sin(math.radians(a))))
    for a in range(0, 91, 10):
        pts.append((xl1 + left + r - r * math.sin(math.radians(a)), b - r + r * math.cos(math.radians(a))))
    for y in reversed(ys):
        pts.append((edges(y)[0] + left, y))
    for a in range(0, 91, 10):
        pts.append((xl0 + left + r - r * math.cos(math.radians(a)), t + r - r * math.sin(math.radians(a))))
    return [('M' if i == 0 else 'L', x, y) for i, (x, y) in enumerate(pts)]


def case(f):
    f.path('#3a342f', silhouette())
    f.path('#5c544e', silhouette(1.6, 1.6, 1.6, 1.6, 25))
    # a lighter band down the middle of each side of the frame, where it turns away
    f.path('#625a54', silhouette(8, 8, 7, 6, 22))
    f.path('#2d2925', silhouette(19.5, 21, 19.5, 17.5, 22))                   # the shadow at the plate's edge
    f.path(PLATE, silhouette(29.5, 30, 22, 17.5, 20))
    trim(f)
    # the plate, with faint vertical brushing
    f.shade(86, 72, 604, 1282, '#2f2b26', '#2d2924', 18, ' texture brushed 90 3 2 35')


def trim(f):
    """The silver line runs down the left and the right side only (what looks like trim at the top and the
    foot of the photograph is reflection)."""
    y0, y1 = TOP + 44, BOTTOM - 40
    ys = [y0 + i * 8 for i in range(int((y1 - y0) / 8) + 1)] + [y1]
    for side in (0, 1):
        edge = [(edges(y)[side] + (31.5, -32)[side], y) for y in ys]
        inner = [(edges(y)[side] + (38, -38.5)[side], y) for y in ys]
        pts = edge + inner[::-1]
        f.path('#cdced0', [('M' if i == 0 else 'L', x, y) for i, (x, y) in enumerate(pts)])


def soft(f, x, y, w, h, radius, reach, strength, steps=14):
    """a blurred dark halo round a rect: many faint layers, the widest first"""
    for i in range(steps):
        t = (steps - i) / steps
        grow = reach * t
        alpha = max(1, round(strength * 255 / steps * (1.0 + .0 * t)))
        f.fill(x - grow, y - grow * .8, w + 2 * grow, h + 2 * grow * 1.2, '#000000%02x' % alpha, radius + grow)


def recess(f):
    x, y, w, h = WINDOW
    soft(f, x - 11, y - 12, w + 22, h + 24, 15, 22, .55)                          # the shadow round the recess
    f.shade(x - 11, y - 12, w + 22, h + 24, '#6a625c', '#48423d', 15)
    f.shade(x - 4.5, y - 5.5, w + 9, h + 11, '#37332f', '#46403b', 9)
    f.fill(x, y, w, h, PAPER, 5)
    # the shade the frame casts on the glass: soft at the top and the sides
    f.shade(x, y, w, 30, '#00000058', '#00000000', 5)
    f.across(x, y, 16, h, '#00000040', '#00000000', 5)
    f.across(x + w - 16, y, 16, h, '#00000000', '#00000040', 5)


def titles(f):
    for text, y in (('HP 35s', 102.5), ('Scientific Calculator', 138.3)):
        size = 32.8 if text == 'HP 35s' else 32.2           # the widths of the photograph's lines: 106 and 287
        f.text(130, y, size, '#f4f1ea', text, 'medium', 'left')
    T.G.emblem(f, 549, 84, 98, 98 * 98 / 155, {
        '#121215': '#202022', '#535355': '#5c5c60', '#252527': '#101012', '#f3f0ed': '#f1f1f3',
        '#a6a5a7': '#b4b5bb', '#f5f3f1': '#f3f3f5', '#77777a': '#828288', '#262628': '#101012'})


# ---- legends -------------------------------------------------------------------------------------------------

class Run(T.Run):
    """The 10bII+'s legend line, with the signs the 35s adds."""
    EXTRA = {'ta': .72, 'iy': .56, 'ie': .6, 'sx': .55, 'lg': .72, 'th': .5, 'int': .5, 'up': .62, '<-': .8, 'deg': .4}

    def piece_width(self, piece):
        braced, p = piece
        if braced and p in self.EXTRA:
            return self.EXTRA[p] * self.size
        return super().piece_width(piece)

    def one(self, piece, x, w, cy):
        braced, p = piece
        if not (braced and p in self.EXTRA):
            return super().one(piece, x, w, cy)
        f, s, color = self.f, self.size, self.color
        cap = s * .7
        lw = s * .08
        if p == 'iy':
            T.draw_glyph(f, 'y', x, cy + .35 * s, s, color, True)
        elif p == 'ie':
            G.symbol(f, G.S.E, x + s * .3, cy + cap * .12, cap * .82, color, self.bg)
        elif p == 'sx':
            T.draw_glyph(f, 'x', x, cy + .35 * s - s * .33, s * .8, color, True)
        elif p == 'lg':        # less over greater
            for dy, way in ((-.22, 1), (.26, -1)):
                a = (x + s * (.1 if way > 0 else .52), cy + cap * dy)
                b = (x + s * (.52 if way > 0 else .1), cy + cap * (dy - .17))
                c = (x + s * (.52 if way > 0 else .1), cy + cap * (dy + .17))
                f.line(*b, *a, lw * 1.2, color)
                f.line(*a, *c, lw * 1.2, color)
        elif p == 'ta':        # two small triangles pointing apart
            f.polygon(color, (x + s * .02, cy), (x + s * .3, cy - cap * .24), (x + s * .3, cy + cap * .24))
            f.polygon(color, (x + s * .7, cy), (x + s * .42, cy - cap * .24), (x + s * .42, cy + cap * .24))
        elif p == 'th':        # theta
            f.ellipse(x + s * .25, cy, s * .21, cap * .5, color)
            f.ellipse(x + s * .25, cy, s * .21 - lw, cap * .5 - lw, self.bg)
            f.line(x + s * .08, cy, x + s * .42, cy, lw, color)
        elif p == 'int':       # the italic integral sign
            f.line(x + s * .12, cy + cap * .62, x + s * .38, cy - cap * .58, lw * 1.1, color)
            f.ellipse(x + s * .43, cy - cap * .58, s * .075, s * .075, color)
            f.ellipse(x + s * .07, cy + cap * .64, s * .075, s * .075, color)
        elif p == 'up':        # an up arrow
            top, bottom = cy - cap * .5, cy + cap * .5
            f.line(x + w * .5, top + cap * .22, x + w * .5, bottom, s * .075, color)
            f.polygon(color, (x + w * .5, top), (x + w * .5 - cap * .26, top + cap * .34), (x + w * .5 + cap * .26, top + cap * .34))
        elif p == '<-':        # a left arrow
            f.line(x + s * .2, cy, x + w - s * .04, cy, lw, color)
            f.polygon(color, (x + s * .02, cy), (x + s * .28, cy - cap * .26), (x + s * .28, cy + cap * .26))
        elif p == 'deg':       # the degree sign
            f.ellipse(x + s * .2, cy - cap * .35, s * .14, s * .14, color)
            f.ellipse(x + s * .2, cy - cap * .35, s * .14 - lw * .9, s * .14 - lw * .9, self.bg)


def say(f, cx, cy, size, color, markup, bg, bold=False, fit=None, align='center'):
    run = Run(f, size, color, bg, 'Bold' if bold else 'Medium')
    if align == 'center':
        run.draw(cx, cy, markup, fit)
    else:
        w = run.width(markup[1:] if markup.startswith('~') else markup)
        run.draw(cx + (w / 2 if align == 'left' else -w / 2), cy, markup, fit)


# ---- the keys ------------------------------------------------------------------------------------------------

ROWS = (495, 602, 709, 816, 924, 1032, 1141, 1250)
FOUR = (101, 202, 302, 402)
SIX = (101, 201, 301, 402, 500, 602)
FIVE = (101.5, 221.5, 341.5, 461.5, 581.5)


def keys():
    name = os.path.join(HERE, '..', 'data', 'keys-face.tsv')
    with open(name, encoding='utf-8') as file:
        rows = csv.DictReader((line for line in file if not line.startswith('#')), delimiter='\t')
        return [{k: int(v) if k in ('code', 'row', 'slot') else v or '' for k, v in row.items()} for row in rows]


def key_box(key):
    row, slot = key['row'], key['slot']
    y = ROWS[row]
    if row < 2:
        return FOUR[slot], y, 73.5, KEY_H
    if row == 2:
        return SIX[slot], y, 74, KEY_H
    if row == 3:
        return (101, y, 173, KEY_H) if slot == 0 else ((301, 402, 500, 602)[slot - 1], y, 74, KEY_H)
    return FIVE[slot], y, 92.5, KEY_H


CAP = dict(up=dict(cap='#36322e', capt='#4b4642', high='#8f8780', left='#26221e', right='#4a433e', front='#443e39'),
           down=dict(cap='#33302c', capt='#46413d', high='#79726b', left='#24201c', right='#433d38', front='#3f3935'))


def draw_key(f, key):
    x, y, w, h = key_box(key)
    u = h / 72
    code = key['code']
    travel = 3.2 * u
    f.rect(x - 3.5 * u, y - 3.5 * u, w + 7 * u, h + 7 * u, 10 * u, 'gradient #2a2622 #2c2824', ' stroke #221f1b %s' % (1.2 * u))
    band = .43 * h
    cx = x + w / 2
    shift = key['primary'] in ('yellow', 'blue')
    size = 24 if w < 80 else 35 if key['primary'] in tuple('0123456789C+-*/.') + ('{S}+',) else 26
    if code == 14:
        size = 24
    small = 16 if w < 80 else 18
    pad_blue, pad_red = (6, 7.5) if w < 80 else (7.5, 11)
    for state in (0, 1):
        c = CAP['down' if state else 'up']
        f.when = 'when key %d %d ' % (code, state)
        f.shade(x, y, w, h + state * travel, c['capt'], c['cap'], 8 * u)
        f.fill(x + u, y + 1.4 * u, w - 2 * u, 2.2 * u, c['high'], 1.4 * u)
        f.fill(x + .8 * u, y + 3 * u, 1.4 * u, h - 6 * u, c['left'], .7 * u)
        f.fill(x + w - 2.2 * u, y + 3 * u, 1.4 * u, h - 6 * u, c['right'], .7 * u)
        f.fill(x + u, y + h - band, w - 2 * u, band + state * travel, c['front'], 5 * u)
        front_y = y + h - band / 2 + state * .75 * u
        f.yscale = 1.095 if state else None                  # the front's type stretches with it
        f.ycentre = front_y
        if key['red']:
            say(f, x + pad_blue, front_y, small, BLUE, key['blue'], c['front'], align='left', fit=w * .62)
            say(f, x + w - pad_red, front_y, small, RED, key['red'], c['front'], align='right')
        elif key['blue']:
            say(f, cx, front_y, small, BLUE, key['blue'], c['front'], fit=w - 12 * u)
        f.yscale = f.ycentre = None
        if shift:
            colour = ('#f0dc5a', '#e2c64e') if key['primary'] == 'yellow' else ('#6cc0e0', '#52acd0')
            f.shade(x + 5 * u, y + 5 * u, w - 10 * u, h * .5 - 4 * u, *colour, radius=3 * u)
            f.ycentre = None
            shift_arrow(f, cx, y + 5 * u + (h * .5 - 4 * u) / 2, key['primary'], u)
        else:
            primary(f, cx, y + h * .3, size, key['primary'], c['cap'], 66 if code == 14 else w - 8 * u)
    f.when = ''
    return 'key %d %s cover %s travel %s' % (
        code, f.box(x, y, w, h), f.box(x - 12 * u, y - 24 * u, w + 24 * u, h + 38 * u), f.n(-travel))


def primary(f, cx, cy, size, value, bg, fit):
    if value in ('/', '*', '-', '+', '.'):
        G.legend(f, cx, cy, size * (1.05 if value != '.' else 1.0), WHITE, value, bg)
    elif value == '{<-}':
        G.legend(f, cx, cy, size * 1.7, WHITE, '<-', bg, head=.6)
    else:
        say(f, cx, cy, size, WHITE, value, bg, bold=True, fit=fit)


def shift_arrow(f, cx, cy, kind, u):
    """the two shift keys' bent arrows, dark on the colour"""
    ink = '#2a2420' if kind == 'yellow' else '#12242e'
    k = 1.45 * u
    lw = 2.5 * k / u * u
    s = 1 if kind == 'blue' else -1          # blue's points right, yellow's left
    x0, x1 = cx - s * 9 * k, cx + s * 9 * k
    f.line(x0, cy + 8 * k, x0, cy - 1.5 * k, lw, ink)
    f.line(x0, cy - 1.5 * k, x1, cy - 1.5 * k, lw, ink)
    f.polygon(ink, (x1 + s * 2.5 * k, cy - 1.5 * k), (x1 - s * 4.5 * k, cy - 7.5 * k), (x1 - s * 4.5 * k, cy + 4.5 * k))


def top_label(f, key):
    x, y, w, h = key_box(key)
    if key['yellow']:
        big = key['yellow'].startswith(('~', '{ix}?', '{ix}{lg}', '{int}'))
        say(f, x + w / 2, y - 18.5, 26 if big else 21, YELLOW, key['yellow'], PLATE, bold=big, fit=w + 10)


# ---- the arrow keys ------------------------------------------------------------------------------------------

CLUSTER = 590.5


def arrow_keys(f):
    """The four metallic keys: a flat face and a sloped one, drawn as the photograph shows them (lit from the upper
    left); pressed, they dip a little and darken."""
    # code: (flat face box, sloped face points, chevron centre, way, flat colours, slope colour, key box)
    shapes = {
        39: ((554.3, 495.5, 72.7, 34.5), [(554.3, 530, 627, 530, 615, 553.8, 566, 553.8)], (590.7, 512.5), 'up',
             ('#aba19b', '#938a84'), '#8c837e', (551, 490, 78, 66)),
        42: ((554.3, 628.8, 72.7, 36.7), [(554.3, 628.8, 627, 628.8, 615, 609, 569, 609)], (590.7, 647), 'down',
             ('#9a918b', '#857c76'), '#d6cfca', (551, 606, 78, 61)),
        40: ((505, 542, 36, 75), [(541, 542, 563, 564, 563, 595, 541, 617)], (524.5, 579.5), 'left',
             ('#b0a7a1', '#9b928c'), '#9d948d', (503, 540, 62, 80)),
        41: ((640, 542, 36, 75), [(640, 542, 618, 564, 618, 595, 640, 617)], (657.5, 579.5), 'right',
             ('#968d87', '#8a817b'), '#cdc6c1', (615, 540, 62, 80)),
    }
    out = []
    for code, (flat, slope, (cx, cy), way, (c0, c1), cs, (x, y, w, h)) in shapes.items():
        for state in (0, 1):
            f.when = 'when key %d %d ' % (code, state)
            d = 1.8 * state
            tone = .9 if state else 1

            def col(c):
                return '#%02x%02x%02x' % tuple(round(int(c[i:i + 2], 16) * tone) for i in (1, 3, 5))
            f.polygon(col(cs), *[(slope[0][i], slope[0][i + 1] + d) for i in range(0, 10, 2)] if len(slope[0]) == 10 else
                      [(slope[0][i], slope[0][i + 1] + d) for i in range(0, len(slope[0]), 2)])
            fx, fy, fw, fh = flat
            if way in ('up', 'down'):
                f.shade(fx, fy + d, fw, fh, col(c0), col(c1), 5)
            else:
                f.across(fx, fy + d, fw, fh, col(c0), col(c1), 5)
            f.line(fx + 4, fy + d + .8, fx + fw - 4, fy + d + .8, 1.3, col('#ddd6d1')) if way in ('up', 'left') else None
            chevron(f, cx, cy + d, way)
        f.when = ''
        out.append('key %d %s cover %s' % (code, f.box(x, y, w, h), f.box(x - 6, y - 6, w + 12, h + 14)))
    return out


def chevron(f, cx, cy, way):
    lw = 3.0
    a = {'up': ((-10, 3.5), (0, -4.5), (10, 3.5)), 'down': ((-10, -3.5), (0, 4.5), (10, -3.5)),
         'left': ((3.5, -10), (-4.5, 0), (3.5, 10)), 'right': ((-3.5, -10), (4.5, 0), (-3.5, 10))}[way]
    for (x0, y0), (x1, y1) in zip(a, a[1:]):
        f.line(cx + x0, cy + y0, cx + x1, cy + y1, lw, '#fafafa')


# ---- the face ------------------------------------------------------------------------------------------------

def face():
    f = G.Face(SCALE)
    gx, _, gw, _ = GLASS
    gh = gw * 22 / 84
    gy = WINDOW[1] + (WINDOW[3] - gh) / 2
    x, y, w, h = (v * SCALE for v in (gx, gy, gw, gh))
    w, h = 2 * round(w / 2), 2 * round(h / 2)
    head = ['face 1', '# HP 35s: our own drawing of the calculator.', '# Generated by tools/gen_face_35s.py: edit that, not this file.',
            'size %d %d' % (SIZE[0] * SCALE, SIZE[1] * SCALE), 'aspect free', 'background #00000000']
    head += ['font %s "PrimeJost-%s.ttf"' % (name, style) for name, style in (('regular', 'Regular'), ('medium', 'Medium'), ('bold', 'Bold'))]
    head += ['display %d %d %d %d %s %s' % (round(x), round(y), w, h, PAPER, LCD_INK), 'matrix %d %d' % (w // 2, h // 2)]
    case(f)
    recess(f)
    titles(f)
    hot = []
    table = keys()
    for key in table:
        top_label(f, key)
        hot.append(draw_key(f, key))
    hot += arrow_keys(f)
    cluster_labels(f)
    # ab/c, under the point key
    f.text(366, 1335, 28, '#e2503f', 'a', 'medium', 'left')
    f.text(384, 1338, 22, '#e2503f', 'b/c', 'medium', 'left')
    return cool('\n'.join(head + hot + f.lines) + '\n')


def cool_colour(match):
    """Eric's colours: the brown-grey of the plate, the keys and the frame is neutral to a little cool; the glass
    and the coloured legends move a little the same way."""
    h = match.group(1)
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    if g > r and g > b:                      # the glass: greener and a little bluer
        r, g, b = r * .97, g, b * 1.03
    elif max(r, g, b) - min(r, g, b) < 40:
        lum = (r + g + b) / 3
        r, g, b = lum * .985, lum, lum * 1.025
    else:
        r, g, b = r * .97, g, b * 1.03
    return '#%02x%02x%02x' % tuple(max(0, min(255, round(v))) for v in (r, g, b))


def cool(text):
    import re
    return re.sub(r'#([0-9a-fA-F]{6})(?![0-9a-fA-F])', cool_colour, text)


def cluster_labels(f):
    for text, x, y in (('FLAGS', CLUSTER, 478), ('DISPLAY', 514, 527.5), ('CONST', 666, 527.5), ('MEM', CLUSTER, 594)):
        say(f, x, y, 19.5, YELLOW, text, PLATE)


if __name__ == '__main__':
    with open(os.path.join(sys.argv[1], '35s.face'), 'w', encoding='utf-8', newline='\n') as file:
        file.write(face())
