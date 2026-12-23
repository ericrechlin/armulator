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
import ink  # noqa: E402
from eric_glyphs import GLYPHS  # noqa: E402
from italic_greek import GREEK  # noqa: E402
GLYPHS.update(GREEK)

SCALE = 2
# The proportions come from the dimension drawing (531 by 1020 units: Eric's line drawing of the faceplate); D turns its
# units into the units this file draws in (about the size of the photograph's pixels, which the legend sizes use).
G_ = 1.33
CUT = 9                                  # taken off each side of the drawing's case, outside the outer key columns
SIZE = (round((531 - 2 * CUT) * G_), round(1020 * G_))
PLATE, WHITE, YELLOW, BLUE, RED = '#2f2b27', '#fdfdfb', '#f0a828', '#4aa8d8', '#e2686a'
PAPER, LCD_INK = '#96ab9d', '#141a12'
# the yellow legends: with the weight and the height scale, as wide and as heavy as in the photograph
TOP_SIZE, TOP_BIG, TOP_WEIGHT, TOP_TALL = 21, 25, 'Medium', 1.085
TOP_BASE = 10.5          # their base line, above the cap of the key under them
FRONT = .965             # the blue and red letters on the keys' fronts, heavier and so a little smaller
NUDGE, CENTRE_NUDGE = {}, [0.0]      # only for the tests: a legend moved off its place, to see that they notice
# every yellow legend: (markup, the key under it, its ink's points)
SHIFT = []
# every key's own legend: (markup, key, the middle of its part of the key, its ink's points)
PRIMARY = []


def D(*values):
    return tuple(v * G_ for v in values) if len(values) > 1 else values[0] * G_


# the glass opening, the recess round it, in drawing units
GLASS = (71, 115, 388, 132)           # the opening in the recess
GLASS_RADIUS = 6                         # the opening's four corners; the page's canvas is clipped to the same
DISPLAY = GLASS                          # the page draws the whole opening, and the frame's shadow on it
RECESS = (60, 103, 409, 154)


# ---- the case -----------------------------------------------------------------------------------------------

# The outer outline of the case in the drawing: its left and right edges by height (the case is widest in the middle).
EDGE = ((0, 21, 509), (4, 15, 515), (8, 11, 519), (12, 10, 520), (20, 9, 521), (60, 8, 522), (100, 6, 524), (200, 4, 526),
        (285, 2, 528), (300, 1, 529), (400, 0, 530), (600, 0, 530), (800, 3, 527), (950, 7, 523), (1000, 9, 520),
        (1010, 11, 519), (1015, 15, 515), (1019, 21, 509))


def edges(y):
    """the left and right edge of the case at height y (drawing units), between the measured points"""
    pts = [(at, left + CUT, right - CUT) for at, left, right in EDGE]
    if y <= pts[0][0]:
        return pts[0][1], pts[0][2]
    for (ya, la, ra), (yb, lb, rb) in zip(pts, pts[1:]):
        if ya <= y <= yb:
            t = (y - ya) / (yb - ya)
            return la + (lb - la) * t, ra + (rb - ra) * t
    return pts[-1][1], pts[-1][2]


def silhouette(left=0, right=0, top=0, bottom=0):
    """a closed outline of the case, moved in by the given amounts (drawing units), in the face's units"""
    # the edges run straight between the measured heights, so those (and the two ends) are all the outline needs
    ends = [y for y in [i * 3 for i in range(340)] + [1019] if top <= y <= 1019 - bottom]
    ys = sorted({ends[0], ends[-1]} | {y for y, _, _ in EDGE if ends[0] < y < ends[-1]})
    pts = [(edges(y)[0] + left, y) for y in ys] + [(edges(y)[1] - right, y) for y in reversed(ys)]
    return [('M' if i == 0 else 'L', x * G_, y * G_) for i, (x, y) in enumerate(pts)]


# The landscape's own side: one even curve from corner to corner, as far in at its ends as the upright one, and widest in
# the middle (drawing units, in the landscape's own places; the right side is the mirror).
WIDE_TOP, WIDE_FOOT, WIDE_ACROSS = 20, 525, 1002


def wide_side(y, inset=0):
    return CUT + 9 * ((y - 272) / 252) ** 2 + inset


def wide_silhouette(inset):
    """silhouette() for the landscape: its side is one curve, and round corners join it without a kink"""
    end, foot = CUT + 21, 544 - inset
    x = lambda y: wide_side(y, inset)
    corner = lambda y, to: ('C', end - .55 * (end - x(y)), to, x(y) + (x(y + 1) - x(y - 1)) / 2 * (to - y) * .55, y + (to - y) * .55, x(y), y)
    top = [('M', end, inset), corner(WIDE_TOP, inset)]
    low = G.backwards([('M', end, foot), corner(WIDE_FOOT, foot)])
    return at_scale(G.mirrored_outline(top + [G.bow(WIDE_TOP, WIDE_FOOT, x)] + low[1:], WIDE_ACROSS))


def at_scale(commands):
    return [(c, *[n * G_ for n in v]) for c, *v in commands]


def ramp(f, x, w, stops, steps=3):
    """A vertical run of tone through the (y, colour) stops, smooth: many short gradients along an eased curve."""
    for (ya, ca), (yb, cb) in zip(stops, stops[1:]):
        n = max(1, round((yb - ya) / steps))
        for i in range(n):
            t0, t1 = i / n, (i + 1) / n
            e0, e1 = t0 * t0 * (3 - 2 * t0), t1 * t1 * (3 - 2 * t1)
            f.shade(x, (ya + (yb - ya) * t0) * G_, w * G_, (yb - ya) * (t1 - t0) * G_ + .6,
                    T.mix(ca, cb, e0), T.mix(ca, cb, e1))


PLATE_TONES = [(12, '#413d38'), (120, '#3b3733'), (262, '#37332f'), (283, '#35312d'), (287, '#2f2b28'),
               (300, '#252220'), (312, '#1c1a18'), (316, '#1a1816'), (322, '#211f1d'), (336, '#272422'),
               (356, '#2a2724'), (700, '#2a2724'), (1006, '#232120')]
# the landscape's plate is the keyboard's all over; its upper part, with the screen, is a panel on it: plateau()
FLAT_TONES = [(12, '#35312e'), (30, '#2a2724'), (700, '#2a2724'), (1006, '#232120')]


def case(f, stepped=True, wide=False):
    """The case is the plate's own near-black charcoal all round, lit from the upper left: a gentle fall of tone down
    each part, a soft metallic sheen across it, the sides turning away, and a gradual rise where the upper part meets
    the keyboard. Only the two side strips are bright."""
    sliced = f.place
    if wide:
        f.place = None
    for color, inset in (('#1d1b19', 0), ('#2d2a27', .8), ('#413d38', 1.6), ('#272421', 2.6), (PLATE, 4)):     # (the third is the lit edge)
        f.path(color, wide_silhouette(inset) if wide else silhouette(inset, inset, inset, inset))
    f.place = sliced
    px, pw = 24 + CUT, 482 - 2 * CUT
    # The plate is a warm dark brown-grey. The upper part (the nameplate and the screen) stands raised above the
    # keyboard, lit from above: its top is the lightest, a bright line runs along the edge where it turns down, the
    # slope down to the keyboard faces away from the light and falls into shade, and the keyboard lies lower and
    # darker, with a soft shadow the step casts on it.
    ramp(f, px, pw, PLATE_TONES if stepped else FLAT_TONES, steps=2)
    if stepped:
        f.shade(*D(px, 281.5, pw, 2.5), '#6b655e00', '#7d766d')       # the bright line where the plateau's top turns down
        f.shade(*D(px, 284, pw, 2.5), '#7d766d', '#6b655e00')
    # the plate curves away at the sides: darker towards the edges
    f.across(*D(px, 12, 70, 994), '#00000070', '#00000000')
    f.across(*D(px + pw - 70, 12, 70, 994), '#00000000', '#00000070')
    # a soft sheen across the plate: broad faint light bands, warm, left to right
    for y0, y1 in ((12, 280), (330, 1006)):
        for cx, half, a in ((150, 130, 12), (370, 100, 7)):
            f.across(*D(cx - half, y0, half, y1 - y0), '#fff0dc00', '#fff0dc%02x' % a)
            f.across(*D(cx, y0, half, y1 - y0), '#fff0dc%02x' % a, '#fff0dc00')
    # the bright rim along the top of the upper part
    f.shade(*D(30 + CUT, 12.5, 470 - 2 * CUT, 1.6), '#6a655f', '#4a4540', D(1))


def plateau(f, right, bottom):
    """The landscape's raised part, with the screen on it: from the plate's upper left corner to `right` and `bottom`
    (drawing units), in the upright plateau's tones, with the bright line along the edges where it turns down."""
    x, y = 24 + CUT, 12
    soft(f, *D(x, y + 20, right - x, bottom - y - 20), D(10), 16, .6)
    f.shade(*D(x, y, right - x, bottom - y), '#7d766d', '#7d766d', D(10))
    f.shade(*D(x, y, right - x - 1.6, bottom - y - 1.6), '#413d38', '#35312d', D(9))
    f.across(*D(x, y + 1, 70, bottom - y - 12), '#00000060', '#00000000')
    f.across(*D(120, y + 2, 130, bottom - y - 5), '#fff0dc00', '#fff0dc0c')
    f.across(*D(250, y + 2, 130, bottom - y - 5), '#fff0dc0c', '#fff0dc00')


def trim(f, wide=False):
    """The silver line runs down the left and the right side only (what looks like trim at the top and the
    foot of the photograph is reflection): between the drawing's second and third lines."""
    if wide:                             # each of the four lines is one curve, beside the case's
        near, far = [('M', wide_side(12, 11.5), 12), G.bow(12, 531, lambda y: wide_side(y, 11.5))], G.bow(531, 12, lambda y: wide_side(y, 18.5))
        left = near + [('L', wide_side(531, 18.5), 531), far]
        for line in left, [(c, *[WIDE_ACROSS - n if i % 2 == 0 else n for i, n in enumerate(v)]) for c, *v in left]:
            f.path('#e2dfdc', at_scale(line))
        return
    ys = [12] + [y for y, _, _ in EDGE if 12 < y < 1006] + [1006]             # from the faceplate's top to its foot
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
    f.shade(x, y, w, h, '#74695f', '#4a423c', D(14))
    f.shade(*D(64, 107, 401, 146), '#37332f', '#46403b', D(GLASS_RADIUS + 4))
    gx, gy, gw, gh = D(*GLASS)
    f.fill(gx, gy, gw, gh, PAPER, D(GLASS_RADIUS))


def titles(f, badge=(0, 0)):
    f.text(D(70.5), D(56), 30.4, '#f4f1ea', 'HP 35s', 'medium', 'left')
    f.text(D(70.5), D(81), 32.2, '#f4f1ea', 'Scientific Calculator', 'medium', 'left')
    ex, ey, ew, eh = D(382 + badge[0], 42 + badge[1], 77, 77 * 98 / 155)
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

    def plain(self, piece):
        """the letters of a piece that the font's own text prints, or None for a drawn one"""
        return piece[1] if not piece[0] and piece[1] not in '+\u2212' else None

    def draw(self, cx, cy, markup, shrink_to=None):
        """as the 10bII+'s, but each run of plain letters is one text, so the face can be edited by hand"""
        self.serif = markup.startswith('~')            # (its letters named as variables are italic serif ones)
        markup = markup[1:] if self.serif else markup
        total = self.width(markup)
        k = min(1, shrink_to / total) if shrink_to else 1
        if k < 1:
            self.size *= k
            total = self.width(markup)
        x = cx - total / 2
        self.bar = None
        run, left, wide = '', x, 0
        for p in list(self.pieces(markup)) + [None]:
            letters = p and self.plain(p)
            if letters:
                if not run:
                    left, wide = x, 0
                run += letters
                wide += self.piece_width(p)
                x += self.piece_width(p)
                continue
            if run:                                        # (by its middle: the engine's kerning then moves no edge)
                weight = {'Regular': 'regular', 'Bold': 'bold'}.get(self.weight, 'medium')
                self.f.text(left + wide / 2, cy, self.size, self.color, run, weight, 'center')
                run = ''
            if p:
                w = self.piece_width(p)
                self.one(p, x, w, cy)
                x += w
        if self.bar:
            self.f.fill(self.bar[0] - 1, self.bar[1] - self.bar[2] / 2, x - self.bar[0] + 1.5, self.bar[2], self.color,
                        self.bar[2] / 2)
        if k < 1:
            self.size /= k

    def one(self, piece, x, w, cy):
        braced, p = piece
        if braced and p in ('ix', 'iy') and self.weight == 'Regular':     # the italic letters of the regular legends
            T.draw_glyph(self.f, p[1], x, cy + .35 * self.size, self.size, self.color, False)
            return
        if not braced and self.weight == 'Regular' and p not in '+\u2212':
            self.f.text(x, cy, self.size, self.color, p, 'regular', 'left')
            return
        if braced and p == 'S' and not self.serif:        # the capital sigma: serifs turn inward only, none above or below
            s = self.size
            lw, l, r, t, b = s * .095, x + s * .04, x + s * .56, cy - s * .35, cy + s * .35
            f, color = self.f, self.color
            f.line(r - lw * .4, t + lw / 2, l, t + lw / 2, lw, color)
            f.line(l, t + lw / 2, x + s * .32, cy, lw, color)
            f.line(x + s * .32, cy, l, b - lw / 2, lw, color)
            f.line(l, b - lw / 2, r - lw * .4, b - lw / 2, lw, color)
            f.rect(r - lw * .8, t, lw * .8, s * .7 * .17 + lw / 2, 0, 'fill ' + color)
            f.rect(r - lw * .8, b - s * .7 * .17 - lw / 2, lw * .8, s * .7 * .17 + lw / 2, 0, 'fill ' + color)
            return
        if braced and p == 'dn' and self.color == WHITE:   # R-down: the block arrow of the legends, turned, as tall as R
            s = self.size * .7 / .84
            shaft, head, spread = .2 * s, .36 * s, .43 * s
            mid, top, tip = x + w / 2, cy - self.size * .35, cy + self.size * .35
            base = tip - head
            self.f.polygon(self.color, (mid - shaft / 2, top), (mid - shaft / 2, base), (mid - spread / 2, base), (mid, tip),
                           (mid + spread / 2, base), (mid + shaft / 2, base), (mid + shaft / 2, top))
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
            G.block_arrow(f, color, tail, tip, cy, head, shaft, spread)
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


def say(f, cx, cy, size, color, markup, bg, bold=False, fit=None, align='center', weight=None, tall=1.0):
    if tall != 1:
        f.tall, f.yscale = (cy, tall), tall
    run = Keycaps(f, size, color, bg, weight or ('Bold' if bold else 'Medium'))
    width = run.width(markup[1:] if markup.startswith('~') else markup)
    if fit and width > fit:
        size, width = size * fit / width, fit
        run.size = size
    left = cx - width / 2 if align == 'center' else cx if align == 'left' else cx - width
    LEGENDS.append((markup, left, left + width, cy, size))
    run.draw(left + width / 2, cy, markup)
    if tall != 1:
        f.tall = f.yscale = None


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


# The keys are the 30b's and 20b's (their palette and proportions, resized to the 35s's key sizes): a well, a cap with a
# light line along its top and a dark and a light line down its sides, and a front on the lower part.
WELL = ('#1c1a1a', '#2c2a2a', '#161414')
CAP = dict(up=dict(cap='#3f3d3e', high='#5e5c5d', left='#1c1a1b', right='#555354', front='#232122'),
           down=dict(cap='#3b393a', high='#585657', left='#1b191a', right='#4d4b4c', front='#272526'))


def draw_key(f, key):
    x, y, w, h = key_box(key)
    u = h / 72
    code = key['code']
    travel = 3 * u
    f.rect(x - 4 * u, y - 4 * u, w + 8 * u, h + 8 * u, 10 * u, 'gradient %s %s' % WELL[:2], ' stroke %s %s' % (WELL[2], 1.5 * u))
    band = .42 * h
    cx = x + w / 2
    shift = key['primary'] in ('yellow', 'blue')
    size = 23 if w < 80 else 35 if key['primary'] in tuple('0123456789C+-*/.') + ('{S}+',) else 24
    if key['primary'] in ('i', '{yx}', '{1x}', '{sq}{ix}', '{ix}{ta}{iy}'):
        size *= 1.2                                          # 1/x, y^x, the root, i and x<>y, a fifth bigger
    if key['primary'] == '{S}+':
        size *= .9
    small = (16.5 if w < 80 else 18) * FRONT
    pad = D(6.5)
    for state in (0, 1):
        c = CAP['down' if state else 'up']
        f.when = 'when key %d %d ' % (code, state)
        f.fill(x, y, w, h + state * travel, c['cap'], 7 * u)
        f.fill(x + u, y + 2 * u, w - 2 * u, 2.5 * u, c['high'], 1.5 * u)
        f.fill(x + u, y + 3 * u, 1.53 * u, h - 6 * u, c['left'], .7 * u)
        f.fill(x + w - 2.53 * u, y + 3 * u, 1.53 * u, h - 6 * u, c['right'], .7 * u)
        f.fill(x + u, y + h - band, w - 2 * u, band + state * travel, c['front'], 4 * u)
        front_y = y + D(38.7) + state * .75 * u
        f.yscale = 1.095 if state else None                  # the front's type stretches with it
        f.ycentre = front_y
        if key['red']:
            blue_run = Keycaps(f, small, BLUE, c['front'], 'Medium')
            red_run = Keycaps(f, small, RED, c['front'], 'Medium')
            wb, wr = blue_run.width(key['blue']), red_run.width(key['red'])
            room = w - 2 * pad - .45 * small               # what the two may take, with a gap between them
            k = min(1, room / (wb + wr))
            say(f, x + pad, front_y, small * k, BLUE, key['blue'], c['front'], align='left', weight='Medium')
            say(f, x + w - pad, front_y, small * k, RED, key['red'], c['front'], align='right', weight='Medium')
        elif key['blue']:
            say(f, cx, front_y, small, BLUE, key['blue'], c['front'], fit=w - 2 * pad, weight='Medium')
        f.yscale = f.ycentre = None
        if shift:
            colour = ('#eab94e', '#d49c36') if key['primary'] == 'yellow' else ('#62c8ee', '#3eaad8')
            ax, ay, aw, ah = x + D(2.5), y + D(4), w - D(5), D(24)
            f.shade(ax, ay, aw, ah, *colour, radius=D(3))
            f.ycentre = None
            shift_arrow(f, cx, y + D(17.75), key['primary'], D(20.5))
        else:
            middle = y + (h - band) / 2
            centred(f, key, state, middle, lambda cy: primary(f, cx, cy, size, key['primary'], c['cap'],
                    46.5 if key['primary'] == 'EQN' else w - 8 * u))     # EQN is narrower in the photograph
    f.when = ''
    return 'key %d %s cover %s travel %s' % (
        code, f.box(x, y, w, h), f.box(x - 12 * u, y - 24 * u, w + 24 * u, h + 38 * u), f.n(-travel))


def centred(f, key, state, middle, draw):
    """draw(cy) with the middle of its ink at `middle`"""
    lines, legends = len(f.lines), len(LEGENDS)
    f.record = []
    draw(middle)
    ys = [y for _, y in f.record]
    shift = middle - (min(ys) + max(ys)) / 2 + CENTRE_NUDGE[0]
    del f.lines[lines:], LEGENDS[legends:]
    f.record = []
    draw(middle + shift)
    if not state:
        PRIMARY.append((key['primary'], key['code'], middle, f.record))
    f.record = None


def primary(f, cx, cy, size, value, bg, fit):
    if value == '.':
        f.ellipse(cx, cy, .12 * size, .12 * size, WHITE)          # the point is a dot at the centre of the cap, not on a text baseline
    elif value in ('/', '*', '-', '+'):
        G.legend(f, cx, cy, size * 1.05, WHITE, value, bg)
    elif value == '{<-}':
        G.legend(f, cx, cy, size * 1.7, WHITE, '<-', bg, head=.6)
    elif value == '{ix}{ta}{iy}':
        run = Keycaps(f, size, WHITE, bg, 'Bold')
        x = cx - run.width(value) / 2
        LEGENDS.append((value, x, x + run.width(value), cy, size))
        for piece in ((True, 'ix'), (True, 'ta'), (True, 'iy')):
            w = run.piece_width(piece)
            run.one(piece, x, w, cy)
            x += w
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
        size = TOP_BIG if big else TOP_SIZE
        base = y - TOP_BASE + NUDGE.get(key['yellow'], 0)
        f.record = []
        say(f, x + w / 2, base - size * .35 * TOP_TALL, size, YELLOW, key['yellow'], PLATE, fit=w + D(8),
            weight=TOP_WEIGHT, tall=TOP_TALL)
        SHIFT.append((key['yellow'], key['code'], f.record))
        f.record = None


# ---- the arrow keys ------------------------------------------------------------------------------------------

def rounded(points):
    """a polygon from (x, y, radius) corners, each corner turned by a short curve"""
    out = []
    for n, (x, y, r) in enumerate(points):
        ends = []
        for ox, oy, _ in (points[n - 1], points[(n + 1) % len(points)]):
            length = ((ox - x) ** 2 + (oy - y) ** 2) ** .5
            k = min(r, length / 2) / length
            ends.append((x + (ox - x) * k, y + (oy - y) * k))
        (ax, ay), (bx, by) = ends
        for i in range(7):
            t = i / 6
            out.append(((1 - t) ** 2 * ax + 2 * t * (1 - t) * x + t * t * bx,
                        (1 - t) ** 2 * ay + 2 * t * (1 - t) * y + t * t * by))
    return out


def clip(points, axis, limit, keep):
    """the part of a convex polygon on one side of a level or upright line (keep: 1 above the limit, -1 below)"""
    out = []
    for n, b in enumerate(points):
        a = points[n - 1]
        ina, inb = (a[axis] - limit) * keep >= 0, (b[axis] - limit) * keep >= 0
        if ina != inb:
            t = (limit - a[axis]) / (b[axis] - a[axis])
            out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
        if inb:
            out.append(b)
    return out


def metal(f, points, stops, tone):
    """a face of brushed metal: tones falling from top to bottom through the stops, in level strips, with a fine
    speckle"""
    def col(c):
        return '#%02x%02x%02x' % tuple(min(255, round(int(c[i:i + 2], 16) * tone)) for i in (1, 3, 5))

    def fill(part, colour):
        if len(part) > 2:
            f.path(col(colour) + ' texture sheen 7 1 35 signed 150',
                   [('M' if i == 0 else 'L', x, y) for i, (x, y) in enumerate(part)])

    fill(points, stops[len(stops) // 2])                     # under the strips, so no seam shows between them
    top, bottom = min(y for _, y in points), max(y for _, y in points)
    count = 18
    for i in range(count):
        t = (i + .5) / count * (len(stops) - 1)
        k = min(int(t), len(stops) - 2)
        band = clip(clip(points, 1, top + (bottom - top) * i / count, 1), 1,
                    min(bottom, top + (bottom - top) * (i + 1) / count + .5), -1)
        fill(band, T.mix(stops[k], stops[k + 1], t - k))


def arrow_keys(f):
    """The four metallic keys, each one continuous outline: a flat face and a sloped one that meet along a
    straight seam, as the dimension drawing shows them; the tones are the photograph's (lit from the upper left).
    Pressed, they dip a little and darken. Drawing units; D turns them into the face's."""
    # code: (the outline's corners and their radii, the seam (axis, at, the side the slope is on), chevron centre,
    #        way, the flat face's tones, the sloped face's tones, key box)
    shapes = {
        39: ([(388, 344, 5), (444, 344, 5), (444, 373, 1.5), (426, 388, 3), (406, 388, 3), (388, 373, 1.5)],
             (1, 373, 1), (416, 357.5), 'up', ('#a79d99', '#958c87', '#8c837e'), ('#837a75', '#79706b'),
             (383, 339, 66, 54)),
        42: ([(406, 430, 3), (426, 430, 3), (444, 445, 1.5), (444, 474, 5), (388, 474, 5), (388, 445, 1.5)],
             (1, 445, -1), (416, 459), 'down', ('#9b918c', '#8a817c', '#817873'), ('#f0ecea', '#c9c3bf'),
             (383, 425, 66, 54)),
        40: ([(351, 381, 5), (380, 381, 1.5), (396, 397, 3), (396, 421, 3), (380, 437, 1.5), (351, 437, 5)],
             (0, 380, 1), (366, 409), 'left', ('#a9a09b', '#978e89', '#a39a95'), ('#b6aeaa', '#9d948f'),
             (346, 376, 54, 66)),
        41: ([(435, 397, 3), (451, 381, 1.5), (480, 381, 5), (480, 437, 5), (451, 437, 1.5), (435, 421, 3)],
             (0, 451, -1), (466, 409), 'right', ('#9d948f', '#8a827d', '#7f7772'), ('#cbc3be', '#aca39e'),
             (431, 376, 54, 66)),
    }
    out = []
    for code, (corners, (axis, at, side), (cx, cy), way, flat, slope, key) in shapes.items():
        x, y, w, h = D(*key)
        cx, cy = D(cx, cy)
        outline = rounded([(px * G_, py * G_, r * G_) for px, py, r in corners])
        xs, ys = [p[0] for p in outline], [p[1] for p in outline]
        mx, my = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
        kx, ky = 1 + 5 / (max(xs) - min(xs)), 1 + 5 / (max(ys) - min(ys))
        # a soft shadow and a dark rim round the whole key, so it stands out of the plate
        soft(f, min(xs), min(ys) + 2, max(xs) - min(xs), max(ys) - min(ys), 12, 6, .5, steps=5)
        f.path('#131315', [('M' if i == 0 else 'L', mx + (px - mx) * kx, my + (py - my) * ky)
                           for i, (px, py) in enumerate(outline)])
        for state in (0, 1):
            # the whole key is stored for both states, so that pressed it moves (by the default travel less the
            # 1.8 units added here) and darkens
            f.when = 'when key %d %d ' % (code, state)
            d = 1.8 * state
            tone = .84 if state else 1
            body = [(px, py + d) for px, py in outline]
            seam = at * G_ + (d if axis else 0)
            metal(f, body, flat, tone)
            metal(f, clip(body, axis, seam, side), slope, tone)
            # the edges that catch the light: along the seam and the key's top
            on = clip(clip(body, axis, seam - .7, 1), axis, seam + .7, -1)
            xs, ys = [p[0] for p in on], [p[1] for p in on]
            if axis:
                f.fill(min(xs) + .6, seam - .6, max(xs) - min(xs) - 1.2, 1.2, '#ffffff55', .5)
            else:
                f.fill(seam - .6, min(ys) + .6, 1.2, max(ys) - min(ys) - 1.2, '#ffffff55', .5)
            top = min(p[1] for p in body)
            line = clip(body, 1, top + 1.2, -1)
            f.fill(min(p[0] for p in line) + 1, top + .5, max(p[0] for p in line) - min(p[0] for p in line) - 2, 1.1,
                   '#ffffff60', .5)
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


class Keycaps(Run):
    """The legend line with x, y and e as Eric Rechlin's keycaps have them."""
    BEARING = .05                                   # beside one of them, in units of the type size
    # token: its parts as (letter or figure, size, raise), in units of the type size
    PARTS = {'ix': (('x', 1, 0),), 'iy': (('y', 1, 0),), 'ie': (('e', 1, 0),), 'sx': (('x', .82, .3),),
             'ex': (('e', 1, 0), ('x', .8, .36)), 'yx': (('y', 1, 0), ('x', .8, .36)), 'x2': (('x', 1, 0), ('2', .7, .36)),
             '1x': (('1/', 1, 0), ('x', 1, 0)), 'xb': (('x', 1, 0),), 'yb': (('y', 1, 0),),
             'pi': (('pi', .86, 0),), 's': (('sigma', 1, 0),)}

    def part_width(self, what, size):
        if what in GLYPHS:
            return (GLYPHS[what][0] * .7 + 2 * self.BEARING) * size
        return G.advance(what, self.weight) * size

    def piece_width(self, piece):
        braced, p = piece
        if self.serif and not braced and p not in 'xy':     # printed upright, in our font
            return G.advance(p, self.weight) * self.size
        if braced and p in self.PARTS:
            return sum(self.part_width(what, k * self.size) for what, k, _ in self.PARTS[p])
        return super().piece_width(piece)

    # the two roots, measured in the photograph: the type size they were measured at, their width, the root sign's points
    # (x, height above the base line) and their letters (name, left, width, height of the base line), in its pixels
    ROOTS = {'{sq}{ix}': (27.6, 27.5, ((0, 3.8), (2, 4.4), (5.5, 0), (9.5, 20.5), (27.5, 20.5)), (('x', 12, 13, 2),)),
             '{ix}{sq}{iy}': (21, 29.5, ((9, 2.4), (10.4, 3), (13, 0), (16.3, 14.5), (29.5, 14.5)),
                              (('x', 0, 11, 6.2), ('y', 15.5, 11.5, -1.5)))}

    def width(self, markup):
        if markup in self.ROOTS:
            size, wide = self.ROOTS[markup][:2]
            return wide * self.size / size
        return super().width(markup)

    def draw(self, cx, cy, markup, shrink_to=None):
        if markup not in self.ROOTS:
            return super().draw(cx, cy, markup, shrink_to)
        size, wide, sign, letters = self.ROOTS[markup]
        k = self.size / size
        if shrink_to:
            k = min(k, shrink_to / wide)
        x, base = cx - wide * k / 2, cy + self.size * .35
        for (name, left, width, up) in letters:
            eric(self.f, name, x + left * k, base - up * k, width * k / (GLYPHS[name][0] * .7), self.color,
                 BOLDER if self.weight == 'Bold' else 0)
        points = [(x + px * k, base - up * k) for px, up in sign]
        lw = 2.5 * k
        for (a, b), thick in zip(zip(points, points[1:]), (lw, lw * 1.5, lw, lw)):
            self.f.line(*a, *b, thick, self.color)

    def keycap(self, p, x, cy):
        f, size = self.f, self.size
        for what, k, up in self.PARTS[p]:
            s, y = size * k, cy - up * size
            if what in GLYPHS:
                base = y + s * .35
                eric(f, what, x + self.BEARING * s, base, s, self.color, BOLDER if self.weight == 'Bold' else 0)
            else:
                f.text(x, y, s, self.color, what, self.weight.lower(), 'left')
            x += self.part_width(what, s)
        if p in ('xb', 'yb'):
            w = self.part_width(p[0], size)
            f.line(x - w * .8, cy - .34 * size, x - w * .15, cy - .34 * size, size * .065, self.color)

    def plain(self, piece):
        if self.serif and not piece[0] and piece[1] in 'xy':
            return None
        return super().plain(piece)

    def one(self, piece, x, w, cy):
        if piece[0] and piece[1] in self.PARTS:
            return self.keycap(piece[1], x, cy)
        return super().one(piece, x, w, cy)

    def italic(self, p, braced, x, w, cy):
        if braced and p in self.PARTS:
            return self.keycap(p, x, cy)
        if not braced and p in ('x', 'y'):
            return self.keycap('i' + p, x, cy)
        if not braced:                              # (other letters and the comma stand upright, as printed)
            return self.f.text(x, cy, self.size, self.color, p, self.weight.lower(), 'left')
        return super().italic(p, braced, x, w, cy)


BOLDER = .042        # how much a bold legend's letter is thickened on every side, in units of the capitals' height


def thicker(contour, by):
    """a contour with every point moved `by` out of the ink (outlines run clockwise, holes the other way round)"""
    points = [(v[i], v[i + 1]) for _, *v in contour for i in range(0, len(v), 2)]
    ring = points[:-1] if points[-1] == points[0] else points
    moved = []
    for n, (x, y) in enumerate(ring):
        normals = []
        for step in (-1, 1):
            m = n
            for _ in ring:                                  # the nearest point that is elsewhere
                m = (m + step) % len(ring)
                if ring[m] != (x, y):
                    break
            tx, ty = (x - ring[m][0], y - ring[m][1]) if step < 0 else (ring[m][0] - x, ring[m][1] - y)
            length = (tx * tx + ty * ty) ** .5 or 1
            normals.append((-ty / length, tx / length))
        nx, ny = normals[0][0] + normals[1][0], normals[0][1] + normals[1][1]
        length = (nx * nx + ny * ny) ** .5 or 1
        nx, ny = nx / length, ny / length
        reach = by / max(.6, nx * normals[0][0] + ny * normals[0][1])
        moved.append((x + nx * reach, y + ny * reach))
    moved = iter(moved + moved[:len(points) - len(ring)])
    return [(c, *[value for _ in range(len(v) // 2) for value in next(moved)]) for c, *v in contour]


def eric(f, name, x, base, size, color, bolder=0):
    """one of Eric Rechlin's keycap letters, its ink starting at x, for text of the type size `size`"""
    k = size * .7
    contours = [thicker(c, bolder) if bolder else c for c in GLYPHS[name][1]]
    f.path(color, [(c, *[x + v[i] * k if i % 2 == 0 else base - v[i] * k for i in range(len(v))])
                   for contour in contours for c, *v in contour])


# ---- the face ------------------------------------------------------------------------------------------------

class Narrowed(G.Face):
    """A face whose picture starts CUT drawing units in from the drawing's left edge: everything is placed by the
    drawing's own numbers and moves left as it is written."""

    record = None                                   # collects the drawn ink's points of a legend
    tall = None                                     # (y, factor): a legend stretched up and down about its middle

    def stretched(self, y):
        return self.tall[0] + (y - self.tall[0]) * self.tall[1] if self.tall else y

    def mark(self, *points):
        if self.record is not None:
            self.record += points

    def box(self, x, y, w, h):
        return super().box(x - CUT * G_, y, w, h)

    def rect(self, x, y, w, h, *rest, **named):
        if self.record is not None:
            top, bottom = self.stretched(y), self.stretched(y + h)
            self.mark((x, top), (x + w, top), (x, bottom), (x + w, bottom))
            y, h = top, bottom - top
        super().rect(x, y, w, h, *rest, **named)

    def ellipse(self, cx, cy, rx, ry, color):
        cy = self.stretched(cy)
        self.mark((cx - rx, cy), (cx + rx, cy), (cx, cy - ry), (cx, cy + ry))
        super().ellipse(cx, cy, rx, ry, color)

    def path(self, color, commands):
        out, last = [], None
        for c, *v in commands:
            points = [(v[i], self.stretched(v[i + 1])) for i in range(0, len(v), 2)]
            if self.record is not None:
                if c in ('Q', 'C'):
                    for step in range(1, 9):
                        t, row = step / 8, [last] + points
                        while len(row) > 1:
                            row = [((1 - t) * a[0] + t * b[0], (1 - t) * a[1] + t * b[1]) for a, b in zip(row, row[1:])]
                        self.mark(row[0])
                else:
                    self.mark(points[0])
            last = points[-1]
            out.append((c, *[n for px, py in points for n in (px - CUT * G_, py)]))
        super().path(color, out)

    def line(self, x1, y1, x2, y2, width, color):
        y1, y2 = self.stretched(y1), self.stretched(y2)
        length = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** .5 or 1
        ox, oy = -(y2 - y1) / length * width / 2, (x2 - x1) / length * width / 2
        self.mark((x1 + ox, y1 + oy), (x1 - ox, y1 - oy), (x2 + ox, y2 + oy), (x2 - ox, y2 - oy))
        super().line(x1 - CUT * G_, y1, x2 - CUT * G_, y2, width, color)

    def text(self, x, y, size, color, value, weight='medium', align='center'):
        y = self.stretched(y)
        if self.record is not None:
            self.mark(*ink.text_points(x, self._y(y), size, value, weight, align, self.yscale or 1.0))
        super().text(x - CUT * G_, y, size, color, value, weight, align)


# The two layouts, in drawing units: the size, the place of the case (its middle stretched; None: as it is drawn), how far
# the title, the badge (from the title), the screen and each row of keys move. The landscape has the three upper rows and
# the arrow keys under the screen, and the rows from ENTER down beside it. `compact`: the plate alone, without the case and
# the title: its size, its case, and how far the screen and each row then move. `panel`: plateau()'s edges.
# Compact's own plate waits off the face, `park` from its place.
LAYOUTS = {
    'tall': dict(
        size=None, case=None, title=(0, 0), badge=(0, 0), screen=(0, 0), rows=((0, 0),) * 8,
        compact=dict(size=(473, 857), park=(560, 0), case=(((0, -30), (60, 41), (450, 431), (513, 503)),
                                            ((12, -10), (262, 165), (287, 176), (356, 222), (1006, 880))),
                     screen=(-19, -95), rows=(-19, -134))),
    'wide': dict(
        size=(985, 545), case=(((60, 60), (450, 922)), ((40, 40), (960, 485))), panel=(501, 256),
        title=(0, -12), badge=(489, 3), screen=(0, -12),
        rows=((0, -56),) * 3 + ((473, -455), (473, -455), (473, -456), (473, -458), (473, -460)),
        compact=dict(size=(945, 437), park=(0, 600), case=(((0, -30), (60, 36), (450, 909), (513, 978)),
                                            ((12, -10), (40, 18), (960, 420), (1006, 466))),
                     panel=(477, 180), screen=(-24, -83), rows=(-24, -94))),
}


def face(layout='tall'):
    f = Narrowed(SCALE)
    L = LAYOUTS[layout]
    size = tuple(round(v * G_) for v in L['size']) if L['size'] else SIZE
    small = L['compact']
    move = lambda off: G.moved(*D(*off)) if layout != 'tall' else None
    slices = lambda case: G.sliced(*[[D(*knot) for knot in axis] for axis in case]) if case else None
    crop, actions = G.compact_view(D(*small['size']), SCALE, {
        'plate': D(-small['park'][0], -small['park'][1]), 'screen': D(*small['screen']), 'keys': D(*small['rows'])}, ('case', 'title'))
    del LEGENDS[:], SHIFT[:], PRIMARY[:]
    x, y, w, h = (v * SCALE for v in D(*DISPLAY))
    x, y = x + D(L['screen'][0]) * SCALE, y + D(L['screen'][1]) * SCALE
    w, h = 2 * round(w / 2), 2 * round(h / 2)
    head = ['face 1', '# HP 35s: our own drawing of the calculator.', '# Generated by tools/gen_face_35s.py: edit that, not this file.',
            'size %d %d' % (size[0] * SCALE, size[1] * SCALE), 'aspect free', crop, 'background #00000000']
    head += ['font %s "PrimeJost-%s.ttf"' % (name, style) for name, style in (('regular', 'Regular'), ('medium', 'Medium'), ('bold', 'Bold'))]
    f.group('screen', head)
    head += ['display %d %d %d %d %s %s' % (round(x - CUT * G_ * SCALE), round(y), w, h, PAPER, LCD_INK), 'matrix %d %d' % (w // 2, h // 2)]
    f.group('case')
    f.place = slices(L['case'])
    case(f, 'panel' not in L, layout == 'wide')
    if 'panel' in L:
        f.place = None
        plateau(f, *L['panel'])
    trim(f, layout == 'wide')
    f.group('plate')
    f.place = G.parked(slices(small['case']), D(*small['park']))
    case(f, 'panel' not in L)
    if 'panel' in small:
        f.place = G.moved(*D(small['park'][0] - 24, small['park'][1] - 8))
        plateau(f, small['panel'][0] + 24, small['panel'][1])
    f.group('title')
    f.place = move(L['title'])
    titles(f, L['badge'])
    f.group('screen')
    f.place = move(L['screen'])
    recess(f)
    f.group('keys')
    hot = ['compact-group keys']
    table = keys()
    for key in table:
        f.place = move(L['rows'][key['row']])
        top_label(f, key)
        hot.append(draw_key(f, key))
    f.place = move(L['rows'][0])
    hot += arrow_keys(f)
    cluster_labels(f)
    f.place = move(L['rows'][7])
    # ab/c, under the point key
    ab_c(f, 326, 1282, '#e2503f')
    return tenths(cool(G.joined('\n'.join(head + hot + f.lines + actions) + '\n')))


# The two-story "a" of Jost itself (the font's default "a"; the calculator's fonts carry the single-story one),
# from Jost[wght].ttf at weight 470, in its own units (1000 to the em, y up). SIL Open Font License 1.1.
TWO_STORY_A = (
    ('M', 129, 143), ('Q', 129, 165, 140, 181), ('Q', 151, 198, 173, 207), ('Q', 195, 215, 231, 215), ('Q', 271,
    215, 306, 205), ('Q', 342, 195, 374, 173), ('L', 374, 225), ('Q', 365, 235, 344, 249), ('Q', 323, 263, 289,
    274), ('Q', 256, 284, 208, 284), ('Q', 123, 284, 76, 244), ('Q', 28, 204, 28, 137), ('Q', 28, 90, 50, 57),
    ('Q', 73, 24, 109, 7), ('Q', 146, -10, 189, -10), ('Q', 228, -10, 267, 4), ('Q', 305, 19, 331, 48), ('Q',
    357, 78, 357, 122), ('L', 341, 182), ('Q', 341, 147, 324, 121), ('Q', 308, 95, 280, 81), ('Q', 253, 67, 219,
    67), ('Q', 193, 67, 173, 76), ('Q', 152, 84, 141, 102), ('Q', 129, 119, 129, 143), ('M', 102, 344), ('Q',
    112, 352, 132, 362), ('Q', 152, 373, 180, 381), ('Q', 208, 388, 241, 388), ('Q', 262, 388, 281, 384), ('Q',
    299, 380, 313, 371), ('Q', 326, 362, 333, 348), ('Q', 341, 333, 341, 311), ('L', 341, 0), ('L', 439, 0),
    ('L', 439, 328), ('Q', 439, 374, 415, 406), ('Q', 391, 437, 348, 454), ('Q', 306, 471, 250, 471), ('Q', 185,
    471, 137, 452), ('Q', 89, 434, 59, 415),
)


def ab_c(f, ox, oy, color):
    """The a b/c legend under the point key, placed as the photograph has it (units of the face, from its top
    left): a two-story a, the b standing higher, a long slash and a c."""
    lw = 3.1
    k = .0355                                              # the a is 17 units tall, as in the photograph
    f.path(color, [(c, *[ox + 4.1 + v[i] * k if i % 2 == 0 else oy + 24.7 - v[i] * k for i in range(len(v))])
                   for c, *v in TWO_STORY_A])
    f.text(ox + 20.3, oy + 13.1, 21.6, color, 'b', 'medium', 'left')
    f.line(ox + 40.0, oy + 9.6, ox + 31.0, oy + 26.2, lw, color)
    f.text(ox + 35.6, oy + 20.5, 21.6, color, 'c', 'medium', 'left')


def cool_colour(match):
    """Eric's colours: the brown-grey of the plate, the keys and the frame is neutral to a little cool; the glass
    and the coloured legends move a little the same way."""
    h = match.group(1)
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    if g > r and g > b:                      # the glass: greener and a little bluer
        r, g, b = r * .97, g, b * 1.03
    elif max(r, g, b) - min(r, g, b) < 40:
        r, g, b = r * .995, g, b * 1.01              # the warm greys stay warm
    elif b > r:
        r, g, b = r * .97, g, b * 1.03
    return '#%02x%02x%02x' % tuple(max(0, min(255, round(v))) for v in (r, g, b))


def cool(text):
    import re
    return re.sub(r'#([0-9a-fA-F]{6})(?![0-9a-fA-F])', cool_colour, text)


def tenths(text):
    """every coordinate to a tenth of a unit (the face is drawn 1412 units wide), outside the quoted legends"""
    import re
    parts = text.split('"')
    for i in range(0, len(parts), 2):
        parts[i] = re.sub(r'-?\d+\.\d+', lambda m: ('%.1f' % float(m[0])).replace('.0', ''), parts[i])
    return '"'.join(parts)


def condensed(f, cx, cy, size, color, text, squeeze):
    """a legend narrowed to `squeeze` of its width: a smaller type, stretched back up to the height"""
    width = G.advance(text, TOP_WEIGHT) * size * squeeze
    LEGENDS.append((text, cx - width / 2, cx + width / 2, cy, size))
    f.yscale = round(TOP_TALL / squeeze, 3)
    f.text(cx, cy, size * squeeze, color, text, TOP_WEIGHT.lower(), 'center')
    f.yscale = None


def cluster_labels(f):
    """the pad's four names: FLAGS and CONST fitted to the width the drawing gives them so none runs into a key
    beside it, MEM at CONST's size, and DISPLAY at that size too, condensed to fit; DISPLAY and CONST on one line"""
    for text, x, y, width in (('FLAGS', 415.5, 332.5, 45), ('CONST', 473, 368.5, 46)):
        say(f, D(x), D(y), TOP_SIZE, YELLOW, text, PLATE, fit=D(width), weight=TOP_WEIGHT, tall=TOP_TALL)
    size = LEGENDS[-1][4]                                  # CONST's
    say(f, D(415.5), D(418.5), size, YELLOW, 'MEM', PLATE, weight=TOP_WEIGHT, tall=TOP_TALL)
    condensed(f, D(359), D(368.5), size, YELLOW, 'DISPLAY', .92)


if __name__ == '__main__':
    for name, layout in (('35s', 'tall'), ('35s-wide', 'wide')):
        with open(os.path.join(sys.argv[1], name + '.face'), 'w', encoding='utf-8', newline='\n') as file:
            file.write(face(layout))
