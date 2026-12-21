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
GLASS = (71, 115, 388, 132)           # the opening in the recess
SHADOW = 7                               # the shade the frame casts on the glass: the band above the display
DISPLAY = (71, 115 + SHADOW, 388, 132 - SHADOW)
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


def ramp(f, x, w, stops, steps=3):
    """A vertical run of tone through the (y, colour) stops, smooth: many short gradients along an eased curve."""
    for (ya, ca), (yb, cb) in zip(stops, stops[1:]):
        n = max(1, round((yb - ya) / steps))
        for i in range(n):
            t0, t1 = i / n, (i + 1) / n
            e0, e1 = t0 * t0 * (3 - 2 * t0), t1 * t1 * (3 - 2 * t1)
            f.shade(x, (ya + (yb - ya) * t0) * G_, w * G_, (yb - ya) * (t1 - t0) * G_ + .6,
                    T.mix(ca, cb, e0), T.mix(ca, cb, e1))


def case(f):
    """The case is the plate's own near-black charcoal all round, lit from the upper left: a gentle fall of tone down
    each part, a soft metallic sheen across it, the sides turning away, and a gradual rise where the upper part meets
    the keyboard. Only the two side strips are bright."""
    f.path('#1c1c1e', silhouette())
    f.path('#2a2a2d', silhouette(.8, .8, .8, .8))
    f.path('#3a3a3e', silhouette(1.6, 1.6, 1.6, 1.6))              # the lit edge round the case
    f.path('#262629', silhouette(2.6, 2.6, 2.6, 2.6))
    f.path(PLATE, silhouette(4, 4, 4, 4))
    px, pw = 24, 482
    ramp(f, px, pw, [(12, '#38383c'), (120, '#313134'), (270, '#2b2b2e'), (292, '#303034'), (308, '#3c3c40'),
                     (322, '#36363a'), (345, '#2e2e31'), (700, '#29292c'), (1006, '#212123')])
    # the plate curves away at the sides: darker towards the edges
    f.across(*D(px, 12, 70, 994), '#00000070', '#00000000')
    f.across(*D(px + pw - 70, 12, 70, 994), '#00000000', '#00000070')
    # the soft metallic sheen: a broad light band down the plate and a fainter one beyond it, left to right
    for y0, y1 in ((12, 280), (322, 1006)):
        for cx, half, a in ((150, 130, 15), (370, 100, 8)):
            f.across(*D(cx - half, y0, half, y1 - y0), '#ffffff00', '#ffffff%02x' % a)
            f.across(*D(cx, y0, half, y1 - y0), '#ffffff%02x' % a, '#ffffff00')
    # the bright rim along the top of the upper part and a thin dark line at the foot
    f.shade(*D(30, 12.5, 470, 1.6), '#6a6a70', '#4a4a50', D(1))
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
    # the shade the frame casts on the glass. The page's glass lies over the face from DISPLAY's top down, so the
    # shadow is the band above it, and a soft edge on each side of that band.
    sh = D(SHADOW)
    f.shade(gx, gy, gw, sh + 1.5, '#000000b4', '#00000000', 5)
    f.shade(gx, gy, gw, D(2.5), '#000000d0', '#000000a0', 5)
    f.across(gx, gy, D(5), sh + 1.5, '#00000060', '#00000000', 5)
    f.across(gx + gw - D(5), gy, D(5), sh + 1.5, '#00000000', '#00000060', 5)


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
    EXTRA = {'ar': .98, 'al': .98, 'ta': .72, 'iy': .56, 'ie': .6, 'sx': .55, 'lg': .72, 'th': .5, 'int': .5, 'up': .62, '<-': .8, 'deg': .4}

    def piece_width(self, piece):
        braced, p = piece
        if braced and p == 'ix' and self.weight == 'Regular':
            return T.serif_advance('x', False) * self.size
        if braced and p in self.EXTRA:
            return self.EXTRA[p] * self.size
        return super().piece_width(piece)

    def one(self, piece, x, w, cy):
        braced, p = piece
        if braced and p in ('ix', 'iy') and self.weight == 'Regular':     # the italic letters of the regular legends
            T.draw_glyph(self.f, p[1], x, cy + .35 * self.size, self.size, self.color, False)
            return
        if not braced and self.weight == 'Regular' and p not in '+\u2212':
            self.f.text(x, cy, self.size, self.color, p, 'regular', 'left')
            return
        if not (braced and p in self.EXTRA):
            return super().one(piece, x, w, cy)
        f, s, color = self.f, self.size, self.color
        cap = s * .7
        lw = s * .08
        if p in ('ar', 'al'):  # the block arrow: a thick shaft and a solid triangular head, as the legends of the photograph
            way = 1 if p == 'ar' else -1
            length, shaft, head, spread = .84 * s, .2 * s, .36 * s, .43 * s
            x0 = x + .06 * s if way > 0 else x + .98 * s - .06 * s - length
            x1 = x0 + length
            tail, tip = (x0, x1) if way > 0 else (x1, x0)
            base = tip - way * head
            f.rect(min(tail, base) - (.5 if way > 0 else 0), cy - shaft / 2, abs(base - tail) + .5, shaft, 0, 'fill ' + color)
            f.polygon(color, (tip, cy), (base, cy - spread / 2), (base, cy + spread / 2))
        elif p == 'iy':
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


LEGENDS = []                  # every legend drawn: (text, left, right, centre y, size), for the overlap test


def say(f, cx, cy, size, color, markup, bg, bold=False, fit=None, align='center', weight=None):
    run = Run(f, size, color, bg, weight or ('Bold' if bold else 'Medium'))
    width = run.width(markup[1:] if markup.startswith('~') else markup)
    if fit and width > fit:
        size, width = size * fit / width, fit
        run.size = size
    left = cx - width / 2 if align == 'center' else cx if align == 'left' else cx - width
    LEGENDS.append((markup, left, left + width, cy, size))
    run.draw(left + width / 2, cy, markup)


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


CAP = dict(up=dict(cap='#2d2a27', capt='#47423e', high='#9a938c', left='#1e1c1a', right='#4a4540', front='#37332f', frontt='#3f3a36'),
           down=dict(cap='#2a2724', capt='#403b37', high='#7e7771', left='#1c1a18', right='#433e39', front='#34302c', frontt='#3a3632'))


def draw_key(f, key):
    x, y, w, h = key_box(key)
    u = h / 66.5
    code = key['code']
    travel = 3.2 * u
    # the well, with a soft shadow round it so the key sits in the plate
    soft(f, x - 3.5 * u, y - 2.5 * u, w + 7 * u, h + 7 * u, 13 * u, 4, .34, steps=4)
    f.rect(x - 3.5 * u, y - 3.5 * u, w + 7 * u, h + 7 * u, 13 * u, 'gradient #151516 #343437', ' stroke #19191a %s' % (1.2 * u))
    band = .43 * h
    cx = x + w / 2
    shift = key['primary'] in ('yellow', 'blue')
    size = 26.5 if w < 80 else 36 if key['primary'] in tuple('0123456789C+-*/.') + ('{S}+',) else 26
    if code == 14:
        size = 26
    small = 18 if w < 80 else 19.5
    pad = D(6.5)
    r = 11 * u                                               # the cap's corners, a little rounder
    for state in (0, 1):
        c = CAP['down' if state else 'up']
        f.when = 'when key %d %d ' % (code, state)
        f.shade(x, y, w, h + state * travel, c['capt'], c['cap'], r)
        f.fill(x + 1.6 * u, y + 1.4 * u, w - 3.2 * u, 2.2 * u, c['high'], 1.4 * u)
        f.fill(x + .8 * u, y + 4 * u, 1.4 * u, h - 8 * u, c['left'], .7 * u)
        f.fill(x + w - 2.2 * u, y + 4 * u, 1.4 * u, h - 8 * u, c['right'], .7 * u)
        f.shade(x + u, y + h - band, w - 2 * u, band + state * travel, c['frontt'], c['front'], 6 * u)
        f.shade(x + 2.2 * u, y + 3.4 * u, w - 4.4 * u, (h - band) * .55, '#ffffff1a', '#ffffff00', 7 * u)      # the glare
        front_y = y + D(38.7) + state * .75 * u
        f.yscale = 1.095 if state else None                  # the front's type stretches with it
        f.ycentre = front_y
        if key['red']:
            blue_run = Run(f, small, BLUE, c['front'])
            red_run = Run(f, small, RED, c['front'])
            wb, wr = blue_run.width(key['blue']), red_run.width(key['red'])
            room = w - 2 * pad - .45 * small               # what the two may take, with a gap between them
            k = min(1, room / (wb + wr))
            say(f, x + pad, front_y, small * k, BLUE, key['blue'], c['front'], align='left')
            say(f, x + w - pad, front_y, small * k, RED, key['red'], c['front'], align='right')
        elif key['blue']:
            say(f, cx, front_y, small, BLUE, key['blue'], c['front'], fit=w - 2 * pad)
        f.yscale = f.ycentre = None
        if shift:
            colour = ('#eab94e', '#d49c36') if key['primary'] == 'yellow' else ('#62c8ee', '#3eaad8')
            ax, ay, aw, ah = x + D(5.5), y + D(7.5), w - D(11), D(20.5)
            f.shade(ax, ay, aw, ah, *colour, radius=D(3))
            f.shade(ax, ay, aw, ah * .45, '#ffffff38', '#ffffff00', D(3))
            f.ycentre = None
            shift_arrow(f, cx, ay + ah / 2, key['primary'], ah)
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


def shift_arrow(f, cx, cy, kind, height):
    """The shift keys' bent arrows, drawn as the photograph has them: a thick stroke that runs along, turns through a
    rounded corner and falls to the foot of the colored area, with an open head. Yellow's points left, blue's right
    (its mirror). The numbers are the photograph's pixels, k of them to the face's unit."""
    import math
    ink = '#2b2522' if kind == 'yellow' else '#15232b'
    k = height / 27.5
    lw = 4.4 * k
    m = 1 if kind == 'yellow' else -1                    # blue's drawn as yellow's mirror image
    tip, stem, radius, rise = -14.75, 15.6, 5.6, -1.25   # x of the tip, x of the stem, the corner's radius, y of the shaft
    path = [(tip, rise), (stem - radius, rise)]
    for i in range(1, 7):                                  # the corner, a quarter turn in six steps
        a = math.pi / 2 * i / 6
        path.append((stem - radius + radius * math.sin(a), rise + radius * (1 - math.cos(a))))
    path.append((stem, 13.75))
    for (xa, ya), (xb, yb) in zip(path, path[1:]):
        f.line(cx + m * xa * k, cy + ya * k, cx + m * xb * k, cy + yb * k, lw, ink)
    for ay in (-8.75, 7.5):                                # the head's two arms
        f.line(cx + m * tip * k, cy + rise * k, cx + m * (tip + 14.75) * k, cy + ay * k, lw, ink)


def top_label(f, key):
    x, y, w, h = key_box(key)
    if key['yellow']:
        big = key['yellow'].startswith(('~', '{ix}?', '{ix}{lg}', '{int}'))
        say(f, x + w / 2, y - D(14.3), 27 if big else 23, YELLOW, key['yellow'], PLATE, fit=w + D(8), weight='Regular')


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
        fx0, fy0, fw0, fh0 = D(*flat)
        pts0 = [(px * G_, py * G_) for px, py in slope]
        centre = (sum(px for px, _ in pts0) / 4, sum(py for _, py in pts0) / 4)
        # a soft shadow and a dark rim round the whole key, so it stands out of the plate
        soft(f, fx0 - 1, fy0 + 1, fw0 + 2, fh0 + 2, 8, 6, .55, steps=5)
        f.fill(fx0 - 2, fy0 - 2, fw0 + 4, fh0 + 4, '#131315', 8)
        f.polygon('#131315', *[(centre[0] + (px - centre[0]) * 1.1, centre[1] + (py - centre[1]) * 1.1) for px, py in pts0])
        for state in (0, 1):
            f.when = 'when key %d %d ' % (code, state)
            d = 1.8 * state
            tone = .88 if state else 1

            def col(c):
                return '#%02x%02x%02x' % tuple(min(255, round(int(c[i:i + 2], 16) * tone)) for i in (1, 3, 5))
            # the sloped face: nested shapes from the dark rim to the lit middle (a gradient made of steps too fine to see)
            for n, (scale, lift) in enumerate(((1.0, 0), (.88, .08), (.74, .16), (.58, .24))):
                f.polygon(col(T.mix(cs, '#f0eae6', lift)), *[(centre[0] + (px - centre[0]) * scale, centre[1] + d + (py - centre[1]) * scale)
                                                              for px, py in pts0])
            fx, fy, fw, fh = fx0, fy0 + d, fw0, fh0
            horizontal = way in ('left', 'right')
            clause = ' texture sheen 1 1 %d signed 140' % (code + 31)
            (f.across if horizontal else f.shade)(fx, fy, fw, fh, col(c0), col(c1), 6, clause)
            # a heavy metallic sheen: a bright band across the lit corner, a gloss over the upper half, a shaded foot
            if horizontal:
                f.across(fx + 1, fy + 1, fw * .55, fh - 2, '#ffffff58', '#ffffff00', 6)
                f.shade(fx + 1, fy + 1, fw - 2, fh * .3, '#ffffff30', '#ffffff00', 6)
                f.shade(fx + 1, fy + fh * .7, fw - 2, fh * .3 - 1, '#00000000', '#00000044', 6)
            else:
                f.across(fx + 1, fy + 1, fw * .6, fh - 2, '#ffffff4a', '#ffffff00', 6)
                f.shade(fx + 1, fy + 1, fw - 2, fh * .45, '#ffffff54', '#ffffff00', 6)
                f.shade(fx + 1, fy + fh * .75, fw - 2, fh * .25 - 1, '#00000000', '#00000040', 6)
            f.fill(fx + 3, fy + .8, fw - 6, 1.2, col('#f4efeb'), .6)
            chevron(f, cx, cy + d, way)
        f.when = ''
        out.append('key %d %s cover %s' % (code, f.box(x, y, w, h), f.box(x - 12, y - 12, w + 24, h + 26)))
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
    x, y, w, h = (v * SCALE for v in D(*DISPLAY))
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
    """the pad's four names, each fitted to the width the drawing gives it so none runs into a key beside it"""
    for text, x, y, width in (('FLAGS', 415.5, 332.5, 45), ('DISPLAY', 359, 368, 47), ('CONST', 473, 369, 46), ('MEM', 415.5, 409, 28)):
        say(f, D(x), D(y), 22, YELLOW, text, PLATE, fit=D(width), weight='Regular')


if __name__ == '__main__':
    with open(os.path.join(sys.argv[1], '35s.face'), 'w', encoding='utf-8', newline='\n') as file:
        file.write(face())
