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
# The proportions come from the dimension drawing (531 by 1020 units: Eric's line drawing of the faceplate); D turns its
# units into the units this file draws in (about the size of the photograph's pixels, which the legend sizes use).
G_ = 1.33
SIZE = (round(531 * G_), round(1020 * G_))
PLATE, WHITE, YELLOW, BLUE, RED = '#2a2a2b', '#f5f2ec', '#f0a828', '#4aa8d8', '#e2686a'
PAPER, LCD_INK = '#96ab9d', '#141a12'


def D(*values):
    return tuple(v * G_ for v in values) if len(values) > 1 else values[0] * G_


# the glass opening, the recess round it, in drawing units
GLASS = (71, 115, 388, 132)
RECESS = (60, 103, 409, 154)


# ---- the case -----------------------------------------------------------------------------------------------

# The outer outline of the case in the drawing: its left and right edges by height (the case is widest in the middle).
EDGE = ((0, 21, 509), (4, 15, 515), (8, 11, 519), (12, 10, 520), (20, 9, 521), (60, 8, 522), (100, 6, 524), (200, 4, 526),
        (285, 2, 528), (300, 1, 529), (400, 0, 530), (600, 0, 530), (800, 3, 527), (950, 7, 523), (1000, 9, 520),
        (1010, 11, 519), (1015, 15, 515), (1019, 21, 509))


def edges(y):
    """the left and right edge of the case at height y (drawing units), between the measured points"""
    pts = EDGE
    if y <= pts[0][0]:
        return pts[0][1], pts[0][2]
    for (ya, la, ra), (yb, lb, rb) in zip(pts, pts[1:]):
        if ya <= y <= yb:
            t = (y - ya) / (yb - ya)
            return la + (lb - la) * t, ra + (rb - ra) * t
    return pts[-1][1], pts[-1][2]


def silhouette(left=0, right=0, top=0, bottom=0):
    """a closed outline of the case, moved in by the given amounts (drawing units), in the face's units"""
    ys = [i * 3 for i in range(0, 340)] + [1019]
    ys = [y for y in ys if top <= y <= 1019 - bottom]
    pts = [(edges(y)[0] + left, y) for y in ys] + [(edges(y)[1] - right, y) for y in reversed(ys)]
    return [('M' if i == 0 else 'L', x * G_, y * G_) for i, (x, y) in enumerate(pts)]


def case(f):
    """the case is the plate's own near-black charcoal all round; only the two side strips are bright"""
    f.path('#222224', silhouette())
    f.path('#2d2d2f', silhouette(1, 1, 1, 1))
    f.path(PLATE, silhouette(3, 3, 3, 3))
    # the plate, with faint vertical brushing
    f.shade(*D(24, 12, 482, 996), '#2c2b2b', '#2a2929', D(12), ' texture brushed 90 3 2 35')
    # the step between the upper part and the keyboard: a faint ledge between the two lines in the drawing
    f.shade(*D(24, 285, 482, 31), '#343436', '#2a2a2b')
    f.fill(*D(24, 285, 482, .9), '#4a4a4d')
    f.fill(*D(24, 315.5, 482, .9), '#1c1c1e')
    trim(f)


def trim(f):
    """The silver line runs down the left and the right side only (what looks like trim at the top and the
    foot of the photograph is reflection): between the drawing's second and third lines."""
    ys = [20 + i * 8 for i in range(0, 124)] + [1000]
    for side in (0, 1):
        edge = [(edges(y)[side] + (11.5, -11.5)[side], y) for y in ys]
        inner = [(edges(y)[side] + (18.5, -18.5)[side], y) for y in ys]
        pts = edge + inner[::-1]
        f.path('#e2dfdc', [('M' if i == 0 else 'L', x * G_, y * G_) for i, (x, y) in enumerate(pts)])


def soft(f, x, y, w, h, radius, reach, strength, steps=14):
    """a blurred dark halo round a rect: many faint layers, the widest first"""
    for i in range(steps):
        t = (steps - i) / steps
        grow = reach * t
        alpha = max(1, round(strength * 255 / steps))
        f.fill(x - grow, y - grow * .8, w + 2 * grow, h + 2 * grow * 1.2, '#000000%02x' % alpha, radius + grow)


def recess(f):
    x, y, w, h = D(*RECESS)
    soft(f, x, y, w, h, D(14), 20, .55)                                           # the shadow round the recess
    f.shade(x, y, w, h, '#6a625c', '#48423d', D(14))
    f.shade(*D(64, 107, 401, 146), '#37332f', '#46403b', D(10))
    gx, gy, gw, gh = D(*GLASS)
    f.fill(gx, gy, gw, gh, PAPER, 5)
    # the shade the frame casts on the glass: soft at the top and the sides
    f.shade(gx, gy, gw, 30, '#00000058', '#00000000', 5)
    f.across(gx, gy, 16, gh, '#00000040', '#00000000', 5)
    f.across(gx + gw - 16, gy, 16, gh, '#00000000', '#00000040', 5)


def titles(f):
    f.text(D(70.5), D(56), 30.4, '#f4f1ea', 'HP 35s', 'medium', 'left')
    f.text(D(70.5), D(81), 32.2, '#f4f1ea', 'Scientific Calculator', 'medium', 'left')
    ex, ey, ew, eh = D(382, 42, 77, 77 * 98 / 155)
    T.G.emblem(f, ex, ey, ew, eh, {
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

# The keys' outer rings in the drawing: each row's top and height, and the lefts of its keys (drawing units).
ROWS = ((342, 54), (422, 53), (501, 54), (581, 54), (661, 55), (742, 56), (824, 55), (905, 56))
FOUR = (45, 121, 197, 272)
SIX = (45, 121, 197, 272, 348, 423)
FIVE = (45, 136, 227, 318, 409)
RING = 2.5                                   # the ring round a key's cap


def keys():
    name = os.path.join(HERE, '..', 'data', 'keys-face.tsv')
    with open(name, encoding='utf-8') as file:
        rows = csv.DictReader((line for line in file if not line.startswith('#')), delimiter='\t')
        return [{k: int(v) if k in ('code', 'row', 'slot') else v or '' for k, v in row.items()} for row in rows]


def key_box(key):
    """a key's cap (the thick outline inside the drawing's thin ring), in the face's units"""
    row, slot = key['row'], key['slot']
    top, h = ROWS[row]
    if row < 2:
        left, w = FOUR[slot], 61
    elif row == 2:
        left, w = SIX[slot], 61
    elif row == 3:
        left, w = ((45, 137) if slot == 0 else ((197, 272, 348, 423)[slot - 1], 61))
    else:
        left, w = FIVE[slot], 76
    return D(left + RING, top + RING, w - 2 * RING, h - 2 * RING)


CAP = dict(up=dict(cap='#2f2b27', capt='#413c37', high='#8a837c', left='#22201d', right='#443e39', front='#38332f'),
           down=dict(cap='#2c2825', capt='#3c3733', high='#756e68', left='#201d1a', right='#3d3833', front='#35302c'))


def draw_key(f, key):
    x, y, w, h = key_box(key)
    u = h / 66.5
    code = key['code']
    travel = 3.2 * u
    f.rect(x - 3.5 * u, y - 3.5 * u, w + 7 * u, h + 7 * u, 10 * u, 'gradient #2a2622 #2c2824', ' stroke #221f1b %s' % (1.2 * u))
    band = .43 * h
    cx = x + w / 2
    shift = key['primary'] in ('yellow', 'blue')
    size = 26.5 if w < 100 and w < 80 else 36 if key['primary'] in tuple('0123456789C+-*/.') + ('{S}+',) else 26
    if code == 14:
        size = 26
    small = 18 if w < 80 else 19.5
    pad_blue = pad_red = D(6.5)
    for state in (0, 1):
        c = CAP['down' if state else 'up']
        f.when = 'when key %d %d ' % (code, state)
        f.shade(x, y, w, h + state * travel, c['capt'], c['cap'], 8 * u)
        f.fill(x + u, y + 1.4 * u, w - 2 * u, 2.2 * u, c['high'], 1.4 * u)
        f.fill(x + .8 * u, y + 3 * u, 1.4 * u, h - 6 * u, c['left'], .7 * u)
        f.fill(x + w - 2.2 * u, y + 3 * u, 1.4 * u, h - 6 * u, c['right'], .7 * u)
        f.fill(x + u, y + h - band, w - 2 * u, band + state * travel, c['front'], 5 * u)
        front_y = y + D(38.7) + state * .75 * u
        f.yscale = 1.095 if state else None                  # the front's type stretches with it
        f.ycentre = front_y
        if key['red']:
            say(f, x + pad_blue, front_y, small, BLUE, key['blue'], c['front'], align='left', fit=w * .62)
            say(f, x + w - pad_red, front_y, small, RED, key['red'], c['front'], align='right')
        elif key['blue']:
            say(f, cx, front_y, small, BLUE, key['blue'], c['front'], fit=w - 12 * u)
        f.yscale = f.ycentre = None
        if shift:
            colour = ('#e8b84e', '#d4a03c') if key['primary'] == 'yellow' else ('#5cc6ec', '#44b0da')
            ax, ay, aw, ah = x + D(5.5), y + D(7.5), w - D(11), D(20.5)
            f.shade(ax, ay, aw, ah, *colour, radius=D(3))
            f.ycentre = None
            shift_arrow(f, cx, ay + ah / 2, key['primary'], u)
        else:
            primary(f, cx, y + D(17.5), size, key['primary'], c['cap'], D(48) if code == 14 else w - 8 * u)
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
        say(f, x + w / 2, y - D(14.3), 28 if big else 23, YELLOW, key['yellow'], PLATE, bold=big, fit=w + 10)


# ---- the arrow keys ------------------------------------------------------------------------------------------

def arrow_keys(f):
    """The four metallic keys: a flat face and a sloped one, as the dimension drawing shows them (lit from the upper
    left); pressed, they dip a little and darken. Drawing units; D turns them into the face's."""
    # code: (flat face box, the sloped face's points, chevron centre, way, flat colours, slope colour, key box)
    shapes = {
        39: ((388, 344, 56, 29), [(388, 373), (444, 373), (426, 388), (406, 388)], (416, 357.5), 'up',
             ('#aba19b', '#938a84'), '#8c837e', (383, 339, 66, 54)),
        42: ((388, 445, 56, 29), [(388, 445), (444, 445), (426, 430), (406, 430)], (416, 459), 'down',
             ('#9a918b', '#857c76'), '#d6cfca', (383, 425, 66, 54)),
        40: ((351, 381, 29, 56), [(380, 381), (396, 397), (396, 421), (380, 437)], (366, 409), 'left',
             ('#b0a7a1', '#9b928c'), '#9d948d', (346, 376, 54, 66)),
        41: ((451, 381, 29, 56), [(451, 381), (435, 397), (435, 421), (451, 437)], (466, 409), 'right',
             ('#968d87', '#8a817b'), '#cdc6c1', (431, 376, 54, 66)),
    }
    out = []
    for code, (flat, slope, (cx, cy), way, (c0, c1), cs, key) in shapes.items():
        x, y, w, h = D(*key)
        cx, cy = D(cx, cy)
        for state in (0, 1):
            f.when = 'when key %d %d ' % (code, state)
            d = 1.8 * state
            tone = .9 if state else 1

            def col(c):
                return '#%02x%02x%02x' % tuple(round(int(c[i:i + 2], 16) * tone) for i in (1, 3, 5))
            f.polygon(col(cs), *[(px * G_, py * G_ + d) for px, py in slope])
            fx, fy, fw, fh = D(*flat)
            if way in ('up', 'down'):
                f.shade(fx, fy + d, fw, fh, col(c0), col(c1), 5)
            else:
                f.across(fx, fy + d, fw, fh, col(c0), col(c1), 5)
            if way in ('up', 'left'):
                f.line(fx + 4, fy + d + .8, fx + fw - 4, fy + d + .8, 1.3, col('#ddd6d1'))
            chevron(f, cx, cy + d, way)
        f.when = ''
        out.append('key %d %s cover %s' % (code, f.box(x, y, w, h), f.box(x - 6, y - 6, w + 12, h + 14)))
    return out


def chevron(f, cx, cy, way):
    lw = 3.4
    a = {'up': ((-12, 4.5), (0, -5.5), (12, 4.5)), 'down': ((-12, -4.5), (0, 5.5), (12, -4.5)),
         'left': ((4.5, -12), (-5.5, 0), (4.5, 12)), 'right': ((-4.5, -12), (5.5, 0), (-4.5, 12))}[way]
    for (x0, y0), (x1, y1) in zip(a, a[1:]):
        f.line(cx + x0, cy + y0, cx + x1, cy + y1, lw, '#fafafa')


# ---- the face ------------------------------------------------------------------------------------------------

def face():
    f = G.Face(SCALE)
    x, y, w, h = (v * SCALE for v in D(*GLASS))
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
    f.text(D(247), D(977), 24, '#e2503f', 'a', 'medium', 'left')
    f.text(D(260), D(979), 18.5, '#e2503f', 'b/c', 'medium', 'left')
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
        r, g, b = lum * .995, lum, lum * 1.012
    elif b > r:
        r, g, b = r * .97, g, b * 1.03
    return '#%02x%02x%02x' % tuple(max(0, min(255, round(v))) for v in (r, g, b))


def cool(text):
    import re
    return re.sub(r'#([0-9a-fA-F]{6})(?![0-9a-fA-F])', cool_colour, text)


def cluster_labels(f):
    for text, x, y in (('FLAGS', 415.5, 332.5), ('DISPLAY', 361, 368), ('CONST', 473, 369), ('MEM', 415.5, 409)):
        say(f, D(x), D(y), 22, YELLOW, text, PLATE)


if __name__ == '__main__':
    with open(os.path.join(sys.argv[1], '35s.face'), 'w', encoding='utf-8', newline='\n') as file:
        file.write(face())
