#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Write the HP 10bII+'s face: our own drawing of the calculator, from the photograph's sizes and layout.

    python3 -B hp10bii/tools/gen_face_10b.py hp10bii/faces

Positions are in the pixels of the photograph of the calculator (568 by 1011), times SCALE. The keys are
numbered across the rows, 0 to 39 (code = row * 5 + column; ON is 35): page/keys.js and the core's
matrix go by the same numbers. Every legend is typed in our font (Jost, single-story a); the signs it lacks
are drawn here from shapes; the emblem is the Emu48+ 50g face's, moved and scaled only.

Two layouts, upright (10b.face) and landscape (10b-wide.face), each with a Compact view: the display and the keys
without the case and the title. 10b-rpn.face and 10b-rpn-wide.face are the same with RPN mode's legends.

The keys press as the Voyager faces' do (the cap slides up while its front grows), but have the photograph's
shape: a rounded cap in a black well, with the shifted legend printed on its lower part.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'hp30b', 'tools'))
import gen_face as G  # noqa: E402
S = G.S
import functools  # noqa: E402
G.advance = functools.lru_cache(None)(G.advance)

SCALE = 2
SIZE = (568, 1011)
# The glass the page paints (hp10bii/page/model.js: 1200 by 300 units, so four to one), in photo pixels: as wide
# as the photograph's recess, centred in it, so the digits and words fall where the photograph's do.
GLASS = (62, 117, 448, 112)
WINDOW = (61, 95, 450, 138)          # the recess the glass sits in

WHITE, ORANGE, LABEL = '#f1efef', '#e08c66', '#93a8b4'
PANEL, CASE = '#313133', '#414144'
RIM = '#181319'
CAP = dict(up=dict(cap='#47464c', high='#5d5c63', left='#2b2a2f', right='#57565c', front='#3b3a40'),
           down=dict(cap='#434247', high='#58575e', left='#29282c', right='#515056', front='#37363b'))
BLUE_KEY, ORANGE_KEY = ('#98c7d9', ''), ('#d3896a', '')
BOX_BLUE, BOX_INK = '#7ca5b9', '#1f2f39'
TRAVEL = 2.6                          # how far a key's cap slides up, in photo pixels
INK = '#222225'

COLUMNS = (96, 190, 284, 378, 472)
# Per row and column: the cap's centre and its height (the wells in the photograph are 6 taller).
CENTRES = (
    (326, 326, 326, 326, 326), (414.5,) * 5, (497.5,) * 5, (576.5,) * 5,
    (653, 661, 661, 661, 653), (742, 750, 750, 750, 740), (828, 838.5, 838.5, 838.5, 827), (914, 927.5, 927.5, 927.5, 914),
)
HEIGHTS = ((42,) * 5, (41,) * 5, (41,) * 5, (41,) * 5,
           (41, 56, 56, 56, 40), (41, 56, 56, 56, 40), (41, 56, 56, 56, 40), (41, 56, 56, 56, 40))
CAP_WIDTH = 66

# (on the key, the orange legend on it, the legend printed above it), left to right, row by row.
KEYS = (
    ('N', '×P/YR', 'AccInt'), ('I/YR', 'NOM%', 'YTM'), ('PV', 'EFF%', 'PRICE'), ('PMT', 'P/YR', 'CPN%'), ('FV', 'AMORT', 'CALL'),
    ('INPUT', 'DATE', 'D.MY/M.DY'), ('MU', '{D}DAYS', '360/Act'), ('CST', 'IRR/YR', 'Semi/Ann'), ('PRC', 'NPV', 'SetDate'), ('MAR', 'Beg/End', 'MatDate'),
    ('K', 'SWAP', 'UNITS'), ('%', '%CHG', 'SP'), ('CF{_j}', 'N{_j}', 'VC'), ('{S}+', '{S}−', 'FC'), ('<-', 'RND', 'PROFIT'),
    ('+/-', 'E', 'SL'), ('RCL', 'STO', 'SOYD'), ('{->}M', 'C STAT', 'DB'), ('RM', '(', '[HYP]'), ('M+', ')', '[INV]'),
    ('up', '', ''), ('7', '~{xb},{yb}', '~{S}x{^2}'), ('8', '~Sx,Sy', '~{S}y{^2}'), ('9', '~{s}{_x},{s}{_y}', '~{S}xy'), ('/', '~{1x}', 'SIN'),
    ('down', '', ''), ('4', '~{xh},r', '~n'), ('5', '~{yh},m', '~{S}x'), ('6', '~{xb}{_w},b', '~{S}y'), ('*', '~{yx}', 'COS'),
    ('C', 'C ALL', '[C MEM]'), ('1', '~{ex}', 'REGR'), ('2', 'LN', '~df,t{<>}P'), ('3', '~n!', '~Z{<>}P'), ('-', '~{sq}x', 'TAN'),
    ('ON', 'OFF', 'Alg/Chain'), ('0', '~{pi}', '~{_n}{=P}{_r}'), ('.', '~,/.', '~{_n}{=C}{_r}'), ('=', 'DISP', 'RAND'), ('+', '~{x2}', 'Rad/Deg'),
)
# What three keys show in RPN mode (blue shift on): the page swaps to the face written beside this one, 10b-rpn.face,
# which differs from 10b.face in these keys' printing and nowhere else.
RPN_KEYS = {10: ('LAST {ix}', '~x{ex<>}y', 'UNITS'), 18: ('R{dn}', '~{=1}{=0}{^x}', '[HYP]'), 19: ('M+', 'LOG', '[INV]')}
# Where the legend above each key sits (the photograph's rows are not all level), by row and column.
LABEL_Y = ((291,) * 5, (379,) * 5, (462,) * 5, (543, 543, 543, 541, 541),
           (614, 614, 614, 614, 615), (704, 704, 705, 704, 704), (793, 795, 795, 795, 791), (877, 885, 885, 882, 877.5))

# The two layouts: the size, where the case's outline goes (its middle stretched; None: as it is drawn), and how far each
# row of keys moves. The landscape has the silver top, the display and the three upper rows on the left as they are, and
# the other five rows beside them, a little further apart. `compact`: the display on a silver band and the keys on their
# panel, to the edges: its size, how high the band is, and how far the display, the three upper rows (`left`) and the five
# lower ones (`right`) then move. Compact's own background waits off the face, `park` from its place.
LAYOUTS = {
    'tall': dict(size=SIZE, case=None, rows=((0, 0),) * 8,
                 compact=dict(size=(495, 861), band=164, park=(740, 0), window=(-36, -82), left=(-36, -109), right=(-36, -109))),
    'wide': dict(size=(1081, 589), case=(((30, 30), (90, 90), (477, 990), (537, 1050)), ((30, 30), (930, 508))),
                 rows=((0, 0),) * 3 + tuple((513, -437 - 6 * (7 - row)) for row in range(3, 8)),
                 compact=dict(size=(1008, 484), band=200, park=(0, 700), window=(-36, -64), left=(-36, -47), right=(-36, -47))),
}
KEYS_BESIDE = 3                       # the first row that is beside the display in the landscape

# ---- the case's outline and the keys' panel --------------------------------------------------------------

# The right half of the case's outline from top to bottom (the left is its mirror about x = 283.5).
OUTLINE = ((566, 24), (565, 120), (564, 180), (563, 240), (562, 300), (561, 360), (560, 420), (558, 480), (556, 540),
           (554, 600), (553, 660), (550, 720), (548, 780), (546, 840), (544, 900), (542, 932), (541, 948), (539, 956),
           (536, 964), (531, 972), (516, 980), (481, 988), (440, 996), (374, 1004), (283.5, 1008))
PANEL_OUTLINE = ((536.5, 298), (537, 325), (536, 410), (535, 490), (533, 570), (531.5, 640), (528, 740), (524, 830),
                 (521, 910), (520.5, 940), (517, 953), (508, 960.5), (484, 965.5), (445, 973), (401, 980.5), (353, 986), (310, 988.7), (283.5, 989))


def smooth(points):
    """Cubic segments through the points (Catmull-Rom), after a first point already placed."""
    out = []
    padded = [points[0]] + list(points) + [points[-1]]
    for i in range(1, len(padded) - 2):
        p0, p1, p2, p3 = padded[i - 1], padded[i], padded[i + 1], padded[i + 2]
        out.append(('C', p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6,
                    p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6, p2[0], p2[1]))
    return out


# The landscape's own outlines, in its places: each side is one even curve, as far in at the foot as the upright one,
# the foot is one too, and a round corner joins them without a kink. x and its mirror add up to WIDE_ACROSS.
WIDE_ACROSS = 1080


def wide_edge(y):
    """the case's right edge at height y of the landscape"""
    t = max(0, (y - 24) / 484)
    return 1079 - 36 * t ** 2 + 12 * t ** 3


def wide_foot(x):
    return 586 - .92e-4 * (x - WIDE_ACROSS / 2) ** 2


def wide_panel_edge(y):
    return 1049.7 - 16.2 * max(0, (y - 34) / 479) ** 3


def wide_panel_foot(x):
    return 567 - 1.12e-4 * (x - WIDE_ACROSS / 2) ** 2


def slope(curve, at):
    return (curve(at + .01) - curve(at - .01)) / .02


def wide_right(edge, foot, y0, y1, x1, inset):
    """the right side from height y0 to y1 and round the corner to x1 on the foot, `inset` further in"""
    x, y = lambda v: edge(v) - inset, lambda v: foot(v) - inset
    x1 -= inset
    down, along = .55 * (y(x1) - y1), .55 * (x(y1) - x1)
    return [('M', x(y0), y0), G.bow(y0, y1, x),
            ('C', x(y1) + slope(edge, y1) * down, y1 + down, x1 + along, y(x1) + slope(foot, x1) * along, x1, y(x1))]


def wide_corner(at, axis):
    """round the case's corner: x at height `at` (axis 1), or the height at x (axis 0)"""
    _, _, corner = wide_right(wide_edge, wide_foot, 24, 520, 1015, 0)
    points = [(wide_edge(520), 520)] + [corner[i:i + 2] for i in (1, 3, 5)]
    low, high = 0, 1
    for _ in range(30):
        t = (low + high) / 2
        x, y = (sum(k * p[i] for k, p in zip(((1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3), points)) for i in (0, 1))
        if (y < at) if axis else (x > at):
            low = t
        else:
            high = t
    return x if axis else y


def wide_foot_curve(foot, inset):
    """the foot from the right corner to the left one"""
    return lambda x, y: ('Q', WIDE_ACROSS / 2, y - slope(foot, WIDE_ACROSS - x if x < WIDE_ACROSS / 2 else x) * abs(x - WIDE_ACROSS / 2), x, y)


def wide_outline(inset):
    return G.mirrored_outline(wide_right(wide_edge, wide_foot, 24, 520, 1015, inset), WIDE_ACROSS, wide_foot_curve(wide_foot, inset))


def mirror(points):
    return [(567 - x, y) for x, y in points]


def outline_path(right, top, corner):
    """A closed outline: the right half of the points down to the middle, its mirror back up, and the top."""
    left = mirror(right)[::-1]
    x0, y0 = right[0]
    commands = [('M', x0, top[1]), ('L', x0, y0)]
    commands += smooth(right)
    commands += smooth([right[-1]] + left[1:])
    commands += [('L', 567 - x0, top[1])]
    return commands


# ---- the signs and composed legends ----------------------------------------------------------------------

TOKEN = re.compile(r'\{[^}]*\}|.')



SERIF = {False: 'LiberationSerif-Italic.ttf', True: 'LiberationSerif-BoldItalic.ttf'}
SERIF_CAP, SERIF_X = 1341 / 2048, 940 / 2048
GLYPHS = os.path.join(HERE, 'data', 'serif-italic.json')
_glyphs = {}


def extract_glyphs(directory):
    """Write data/serif-italic.json: the outlines of the letters the legends use, from Liberation Serif Italic
    and Bold Italic (SIL Open Font License 1.1) found in `directory`:  python3 gen_face_10b.py --glyphs DIR"""
    from fontTools.pens.basePen import BasePen
    from fontTools.ttLib import TTFont
    wanted = set('\u03a3\u03c3\u03c0')
    for _, shifted, above in KEYS:
        wanted |= {c for text in (shifted, above) if text[:1] == '~' for c in re.sub(r'\{[^}]*\}', '', text[1:])}
        for text in (shifted, above):
            for token in re.findall(r'\{([_^])(.)\}|\{([xy])[bh]\}', text):
                wanted |= {c for c in token if c and c not in '_^'}
    wanted |= set('xynj')
    out = {}
    for bold, name in SERIF.items():
        font = TTFont(os.path.join(directory, name))
        cmap, glyph_set = font.getBestCmap(), font.getGlyphSet()
        for char in sorted(wanted):
            class Pen(BasePen):
                commands = None

                def _moveTo(self, p):
                    self.commands.append(['M', *p])

                def _lineTo(self, p):
                    self.commands.append(['L', *p])

                def _qCurveToOne(self, a, b):
                    self.commands.append(['Q', *a, *b])

                def _curveToOne(self, a, b, c):
                    self.commands.append(['C', *a, *b, *c])

                def _closePath(self):
                    pass
            pen = Pen(glyph_set)
            pen.commands = []
            glyph_set[cmap[ord(char)]].draw(pen)
            out['%d%s' % (bold, char)] = [pen.commands, font['hmtx'][cmap[ord(char)]][0]]
    with open(GLYPHS, 'w', encoding='utf-8', newline='\n') as file:
        json.dump(out, file, ensure_ascii=True, separators=(',', ':'), sort_keys=True)
        file.write('\n')


def glyph(char, bold):
    """The outline of one letter as path commands in font units (y up), and its advance."""
    if not _glyphs:
        with open(GLYPHS, encoding='utf-8') as file:
            _glyphs.update(json.load(file))
    commands, advance = _glyphs['%d%s' % (bold, char)]
    return [(c[0], *c[1:]) for c in commands], advance


def draw_glyph(f, char, x, baseline, size, color, bold, double=False):
    """One italic serif letter with its left origin at x. `double` is a weight between Italic and Bold
    Italic: the Italic twice, a hair apart."""
    if double:
        draw_glyph(f, char, x - .22, baseline, size, color, bold)
        x += .22
    commands, _ = glyph(char, bold)
    k = size / 2048
    out = []
    for c, *v in commands:
        out.append((c, *[x + v[i] * k if i % 2 == 0 else baseline - v[i] * k for i in range(len(v))]))
    if out:
        f.path(color, out)


def serif_advance(char, bold):
    return glyph(char, bold)[1] / 2048


# The exchange sign of the Voyagers' faces, between x and y: its outline above the baseline, where an x is EXCHANGE_X high.
# EXCHANGE_LEFT and the width leave the room that x and y have beside it there.
EXCHANGE_X, EXCHANGE_LEFT, EXCHANGE_WIDTH = 577, 25, 760
EXCHANGE = (
    ('M', 519, 397), ('Q', 557, 327, 557, 292), ('L', 408, 187), ('L', 408, 207), ('L', 559, 72), ('Q', 511, -19, 475, -19),
    ('Q', 114, 156, 54, 197), ('Q', 97, 234, 491, 397), ('L', 519, 397),
    ('M', 142, 732), ('L', 555, 528), ('L', 555, 486), ('L', 123, 303), ('Q', 76, 378, 76, 411), ('L', 208, 514), ('L', 83, 626),
    ('Q', 85, 668, 142, 732))


class Run:
    """A line of legend: pieces measured and drawn in turn, centred on a point. `size` is the type size."""

    def __init__(self, f, size, color, bg, weight='Medium', bold=False):
        self.f, self.size, self.color, self.bg, self.weight = f, size, color, bg, weight
        self.bold, self.serif, self.double = bold, False, False
        self.upright = None      # the size of an upright letter among the italic ones (else .935 of the size)

    def pieces(self, markup):
        for token in TOKEN.findall(markup):
            yield ('{', token[1:-1]) if token[0] == '{' else ('', token)

    def width(self, markup):
        if markup.startswith('~'):
            markup = markup[1:]
        return sum(self.piece_width(p) for p in self.pieces(markup))

    def piece_width(self, piece):
        braced, p = piece
        s = self.size
        if self.serif:
            glyphs = {'S': '\u03a3', 's': '\u03c3', 'pi': '\u03c0'}
            if not braced:
                return serif_advance(p, self.bold) * s
            if p in glyphs:
                return serif_advance(glyphs[p], self.bold) * s
            if p[0] in '_^':
                return serif_advance(p[1], self.bold) * s * .68
            if p == 'ex<>':
                return EXCHANGE_WIDTH * SERIF_X * s / EXCHANGE_X
            if p in ('xb', 'yb', 'xh', 'yh'):
                return serif_advance(p[0], self.bold) * s
        if not braced:
            return G.advance(p, self.weight) * s
        if p[0] == '=':       # a letter of our own font among the italic ones
            return G.advance(p[1], 'Medium') * (self.upright or s * .935)
        if p == 'ix':         # an italic x among the upright letters
            return serif_advance('x', True) * s
        if p == '_j':
            return serif_advance('j', True) * s * .8
        if p.startswith('_') or p.startswith('^'):
            return G.advance(p[1:], self.weight) * s * .66
        fixed = {'S': .62, 's': .6, 'D': .66, 'pi': .66, '->': .8, '<>': .9, 'sq': .78, 'xb': .56, 'yb': .56, 'xh': .56, 'yh': .56,
                 'ex': 1.0, 'yx': 1.0, 'x2': 1.0, '1x': 1.45, 'dn': .62}
        return fixed[p] * s if p in fixed else G.advance(p, self.weight) * s

    def draw(self, cx, cy, markup, shrink_to=None):
        self.serif = markup.startswith('~')
        if self.serif:
            markup = markup[1:]
        total = self.width(markup)
        k = min(1, shrink_to / total) if shrink_to else 1
        if k < 1:
            self.size *= k
            total = self.width(markup)
        x = cx - total / 2
        self.bar = None
        for p in self.pieces(markup):
            w = self.piece_width(p)
            self.one(p, x, w, cy)
            x += w
        if self.bar:
            self.f.fill(self.bar[0] - 1, self.bar[1] - self.bar[2] / 2, x - self.bar[0] + 1.5, self.bar[2], self.color, self.bar[2] / 2)
        if k < 1:
            self.size /= k

    def italic(self, p, braced, x, w, cy):
        f, s, color, bold = self.f, self.size, self.color, self.bold
        base = cy + SERIF_CAP * s / 2
        names = {'S': '\u03a3', 's': '\u03c3', 'pi': '\u03c0'}
        if not braced:
            draw_glyph(f, p, x, base, s, color, bold, self.double)
        elif p in names:
            draw_glyph(f, names[p], x, base, s, color, bold, self.double)
        elif p == 'ex<>':
            k = SERIF_X * s / EXCHANGE_X
            f.path(color, [(c, *[x + (EXCHANGE_LEFT + n) * k if i % 2 == 0 else base - n * k for i, n in enumerate(v)]) for c, *v in EXCHANGE])
        elif p[0] in '_^':
            small = s * .68
            draw_glyph(f, p[1], x, base + (s * .2 if p[0] == '_' else -s * .38), small, color, bold, self.double)
        else:                   # a letter with a bar or a hat over it
            draw_glyph(f, p[0], x, base, s, color, bold, self.double)
            lw, top = s * .065, base - (SERIF_X + .17) * s
            mid = x + w * .55
            if p[1] == 'b':
                f.line(mid - s * .2, top, mid + s * .2, top, lw, color)
            else:
                f.line(mid - s * .19, top + s * .09, mid, top - s * .03, lw, color)
                f.line(mid, top - s * .03, mid + s * .19, top + s * .09, lw, color)

    # one piece with its left edge at x, w wide, on the line whose capitals are centred at cy
    def one(self, piece, x, w, cy):
        braced, p = piece
        if braced and p[0] == '=':
            self.f.text(x, cy, self.upright or self.size * .935, self.color, p[1], 'medium', 'left')
            return
        if braced and p in ('ix', '_j') and not self.serif:    # an italic letter in a line of upright ones
            base = cy + .35 * self.size
            small = p == '_j'
            draw_glyph(self.f, p[-1], x, base + (self.size * .14 if small else 0), self.size * (.8 if small else 1),
                       self.color, True)
            return
        if self.serif and (not braced or p in ('S', 's', 'pi', 'ex<>', 'xb', 'yb', 'xh', 'yh') or p[0] in '_^'):
            return self.italic(p if not braced else p, braced, x, w, cy)
        if not braced:
            weight = 'Bold' if self.weight == 'Bold' else 'Medium'
            if p == '\u2212':   # the same for the minus: the font's lies low
                bar, thick = .461 * self.size, (.105 if weight == 'Bold' else .097) * self.size
                self.f.fill(x + (.065 + .526) / 2 * self.size - bar / 2, cy - thick / 2, bar, thick, self.color, thick * .15)
                return
            if p == '+':      # the font's + lies below the capitals' middle: drawn here, centred on it (as a Σ's sign is)
                s = self.size
                arm, thick = .51 * s, (.115 if weight == 'Bold' else .092) * s
                mid = x + (.065 + .574) / 2 * s
                self.f.fill(mid - arm / 2, cy - thick / 2, arm, thick, self.color, thick * .15)
                self.f.fill(mid - thick / 2, cy - arm / 2, thick, arm, self.color, thick * .15)
                return
            self.f.text(x, cy, self.size, self.color, p, weight.lower(), 'left')
            return
        f, s, color = self.f, self.size, self.color
        cap = s * .7
        mid = x + w / 2
        weight = 'bold' if self.weight == 'Bold' else 'medium'
        if p.startswith('_') or p.startswith('^'):
            f.text(x, cy + (cap * .33 if p[0] == '_' else -cap * .5), s * .66, color, p[1:], weight, 'left')
        elif p == 'S':          # sigma capital
            lw, l, r, t, b = s * .095, x + s * .04, x + s * .56, cy - cap / 2, cy + cap / 2
            f.line(r, t + lw / 2, l, t + lw / 2, lw, color)
            f.line(l, t + lw / 2, x + s * .32, cy, lw, color)
            f.line(x + s * .32, cy, l, b - lw / 2, lw, color)
            f.line(l, b - lw / 2, r, b - lw / 2, lw, color)
            f.line(r, t, r, t + cap * .17, lw * .8, color)
            f.line(r, b, r, b - cap * .17, lw * .8, color)
        elif p == 's':          # sigma small
            lw, ry = s * .09, cap * .3
            f.ellipse(mid - s * .04, cy + cap * .2, s * .21, ry, color)
            f.ellipse(mid - s * .04, cy + cap * .2, s * .21 - lw, ry - lw, self.bg)
            f.line(mid - s * .04, cy + cap * .2 - ry + lw / 2, x + w, cy - cap * .1 + lw / 2, lw, color)
        elif p == 'D':          # delta
            lw = s * .09
            a, b, c = (x + s * .04, cy + cap / 2), (x + w - s * .04, cy + cap / 2), (mid, cy - cap / 2)
            f.polygon(color, a, b, c)
            f.polygon(self.bg, (a[0] + lw * 1.7, b[1] - lw), (b[0] - lw * 1.7, b[1] - lw), (mid, c[1] + lw * 2.6))
        elif p == 'pi':
            G.symbol(f, S.PI, mid, cy + cap * .1, cap * .85, color, self.bg)
        elif p == '->':         # a right arrow
            lw = s * .09
            f.line(x + s * .04, cy, x + w - s * .2, cy, lw, color)
            f.polygon(color, (x + w - s * .02, cy), (x + w - s * .28, cy - cap * .26), (x + w - s * .28, cy + cap * .26))
        elif p == '<>':         # two opposite arrows
            lw, d = s * .08, cap * .2
            f.line(x + s * .04, cy - d, x + w - s * .14, cy - d, lw, color)
            f.polygon(color, (x + w - s * .02, cy - d), (x + w - s * .22, cy - d - cap * .17), (x + w - s * .22, cy - d + cap * .17))
            f.line(x + s * .14, cy + d, x + w - s * .04, cy + d, lw, color)
            f.polygon(color, (x + s * .02, cy + d), (x + s * .22, cy + d - cap * .17), (x + s * .22, cy + d + cap * .17))
        elif p == 'sq':
            G.symbol(f, S.SQRT, x + w / 2, cy + cap * .1, cap * 1.1, color, self.bg)
            # the radical's top bar goes on over what follows: from the end of its hook, at the height of its top stroke
            a, b, c, d = S.box_of(S.SQRT)
            k = cap * 1.1 / (d - b)
            left = x + w / 2 - (c - a) * k / 2
            top = cy + cap * .1 - cap * .55
            thick = (d - b) * k * .095
            self.bar = (left + (c - a) * k - thick * .4, top + thick * .62, thick)
        elif p == 'dn':         # a down arrow
            lw, top, bottom = s * .075, cy - cap * .5, cy + cap * .5
            f.line(x + w * .5, top, x + w * .5, bottom - cap * .22, lw, color)
            f.polygon(color, (x + w * .5, bottom), (x + w * .5 - cap * .26, bottom - cap * .34),
                      (x + w * .5 + cap * .26, bottom - cap * .34))
        elif p in ('xb', 'yb', 'xh', 'yh'):
            f.text(mid, cy, s, color, p[0], weight)
            lw, top = s * .075, cy - cap * .62
            if p[1] == 'b':
                f.line(mid - s * .22, top, mid + s * .22, top, lw, color)
            else:
                f.line(mid - s * .2, top + cap * .14, mid, top - cap * .06, lw, color)
                f.line(mid, top - cap * .06, mid + s * .2, top + cap * .14, lw, color)
        elif p == 'ex':
            G.symbol(f, S.E, x + s * .3, cy + cap * .12, cap * .82, color, self.bg)
            G.symbol(f, S.X, x + s * .76, cy - cap * .28, cap * .5, color, self.bg)
        elif p == 'yx':
            G.symbol(f, S.Y, x + s * .28, cy + cap * .1, cap * 1.0, color, self.bg)
            G.symbol(f, S.X, x + s * .76, cy - cap * .28, cap * .5, color, self.bg)
        elif p == 'x2':
            G.symbol(f, S.X, x + s * .3, cy + cap * .1, cap * .8, color, self.bg)
            G.symbol(f, S.TWO, x + s * .76, cy - cap * .28, cap * .5, color, self.bg)
        elif p == '1x':
            G.symbol(f, S.ONE, x + s * .22, cy, cap * .85, color, self.bg)
            G.symbol(f, S.SLASH, x + s * .68, cy, cap * 1.1, color, self.bg)
            G.symbol(f, S.X, x + s * 1.15, cy + cap * .05, cap * .8, color, self.bg)
        elif p == '−':
            f.fill(x + s * .06, cy - s * .045, w - s * .12, s * .09, color, s * .02)
        else:
            f.text(x, cy, s, color, p, weight, 'left')


# ---- the case ---------------------------------------------------------------------------------------------

def case(f, layout):
    L = LAYOUTS[layout]
    # the shell: a rounded block for the top corners, the outline from there down, and a lighter skin inside it
    # (the block is as wide as the outline is at its start, and the outline starts where the block's upper corners end,
    # before its lower ones begin: so the two meet without a step)
    f.place = G.sliced(*L['case']) if L['case'] else None
    f.fill(1, 1, 565, 30, '#303032', 15)
    sliced = f.place
    if sliced:
        f.place = None
        f.path('#303032', wide_top(wide_outline(0), 15.5))
        f.place = sliced
    else:
        f.path('#303032', outline_path(OUTLINE, (400, 15.5), (0, 0)))
    f.fill(2.6, 2.6, 561.8, 30, CASE, 13.5)
    inner = [(x - 1.6, y if y < 1000 else y - 1.6) for x, y in OUTLINE]
    if sliced:
        f.place = None
        f.path(CASE, wide_top(wide_outline(1.6), 17))
        f.place = sliced
        plastic(f, sliced)
        f.place = None                 # the strips' stepped ends are covered by the skin again, a ring with even edges
        ring = wide_outline(3.4)
        f.path(CASE, wide_outline(1.6) + G.backwards(ring[:-1]) + [('L', *ring[-2][-2:])])
    else:
        f.path(CASE, outline_path(inner, (400, 17), (0, 0)))
        plastic(f)
    f.place = None
    # the silver top, brushed
    f.shade(28, 2, 513, 252, '#bfbfc0', '#a1a1a3', 0, ' texture brushed 0 6 2 31')
    # its top edge curves back: a bright band along it, fading into the silver
    f.shade(28, 2, 513, 7, '#ffffff', '#ffffffd0', 3.5)
    f.shade(28, 6, 513, 28, '#ffffffd0', '#ffffff00', 0)
    f.fill(28, 252, 513, 2, '#6f6f72')
    # the keys' panel, with a darker edge
    inner = [(x - 1.2, y if y < 940 else y - 2.2) for x, y in PANEL_OUTLINE]
    if sliced:
        f.path('#252527', panel_beside())
        f.path(PANEL, panel_beside(1.2))
    else:
        f.path('#252527', panel(PANEL_OUTLINE, 275.8))
        f.path(PANEL, panel(inner, 278, inset=1.2))


def compact_plate(f, layout):
    """What Compact has instead of the case: a silver band behind the display and the keys' panel, a little beyond the
    view's edges on every side."""
    small = LAYOUTS[layout]['compact']
    (width, height), band = small['size'], small['band']
    split = width if layout == 'tall' else 509       # the landscape's band ends where the keys beside the display begin
    f.place = G.moved(*small['park'])
    f.fill(-3, -3, width + 6, height + 6, PANEL)
    f.shade(-3, -3, split + (6 if layout == 'tall' else 3), band + 3, '#c6c6c7', '#a1a1a3', 0, ' texture brushed 0 6 2 31')
    f.fill(-3, band, split + (6 if layout == 'tall' else 3), 2, '#1c1c1e')
    if layout == 'wide':
        f.fill(split, -3, 2, band + 5, '#1c1c1e')
    f.place = None


def name_and_emblem(f):
    title = ('HP 10bII+', 'Financial Calculator')
    for i, (text, y) in enumerate(zip(title, (36.5, 66))):
        f.text(58, y, 17.5 / .7 if i == 0 else 17 / .7, INK, text, 'regular', 'left')
    G.emblem(f, 429, 26, 82, 82 * 98 / 155, {
        '#121215': '#202022', '#535355': '#5c5c60', '#252527': '#101012', '#f3f0ed': '#f1f1f3',
        '#a6a5a7': '#b4b5bb', '#f5f3f1': '#f3f3f5', '#77777a': '#828288', '#262628': '#101012'})


def window(f):
    x, y, w, h = WINDOW
    f.shade(x - 3.2, y - 3.2, w + 6.4, h + 6.4, '#f3f3f4', '#cfcfd1', 9.5, ' texture sheen 1 1 61 signed 140')
    f.fill(x - 1.7, y - 1.7, w + 3.4, h + 3.4, '#303133', 7.8)
    f.fill(x, y, w, h, G.PAPER, 6.2)
    # the page's glass lies over the face from GLASS's top down, so the shadow is the band above it
    f.shade(x, y, w, GLASS[1] - y, '#0000007c', '#00000000', 5, ' texture sheen 1 1 62 signed 140')


def wide_top(outline, top):
    """the outline with its sides carried on straight up to `top`, inside the block with the round corners"""
    (_, x, y), (_, left, _) = outline[0], (None, *outline[-2][-2:])
    return [('M', x, top), ('L', x, y)] + outline[1:-1] + [('L', left, top), ('L', x, top)]


def edge_x(y):
    """The case's right edge at height y (the outline between its points)"""
    pts = [(566, 2)] + list(OUTLINE)
    for (xa, ya), (xb, yb) in zip(pts, pts[1:]):
        if ya <= y <= yb:
            return xa + (xb - xa) * (y - ya) / (yb - ya)
    return OUTLINE[-1][0]


def foot_y(x):
    """The case's lower edge at x, in the foot (right half of the outline, mirrored for the left)"""
    x = max(x, 567 - x)
    pts = [p for p in OUTLINE if p[1] >= 932][::-1]        # from the middle outwards
    for (xa, ya), (xb, yb) in zip(pts, pts[1:]):
        if xa <= x <= xb:
            return ya + (yb - ya) * (x - xa) / (xb - xa)
    return pts[-1][1]


def mix(a, b, t):
    """the colour between a and b (#rrggbb), t of the way to b"""
    return '#%02x%02x%02x' % tuple(round(int(a[k:k + 2], 16) * (1 - t) + int(b[k:k + 2], 16) * t) for k in (1, 3, 5))


def plastic(f, wide=None):
    """The case is a light-to-medium plastic: a fine grain over it, and a lighter rim where the plastic turns away
    at its edge, fading into the grain over ten pixels and dying away round the foot. Both are in thin strips that
    follow the outline (the keys' panel and the silver top are drawn over them). `wide`: the landscape's place."""
    at_edge, at_foot = edge_x, foot_y
    if wide:
        height = lambda y: wide(0, y)[1]
        at_edge = lambda y: (wide_edge(height(y)) if height(y) < 520 else wide_corner(height(y), 1)) - (WIDE_ACROSS - 567)

        def at_foot(x):
            x = wide(x, 0)[0]
            x = max(x, WIDE_ACROSS - x)
            return 1008 - 586 + (wide_foot(x) if x < 1015 else wide_corner(x, 0))
    rim, base, inset, step, ramp, fade, end = '#7a7a7f', '#46464a', 3.2, 8, 10, (890, 952), 952
    for y in range(6, end, step):
        reach = min if wide and height(y + step) > 520 else max
        right = reach(at_edge(y), at_edge(y + step)) - (inset - .8 * min(1, max(0, (height(y) - 24) / 60)) if wide else inset)
        left = 567 - right
        edge = mix(rim, base, min(1, max(0, (y - fade[0]) / (fade[1] - fade[0]))))
        top = max(y, 8)             # the first one stays inside the case's round corners
        high = y + step - top
        f.across(left, top, ramp, high, edge, base, 0, ' texture grain 9 5 21 7')
        f.across(right - ramp, top, ramp, high, base, edge, 0, ' texture grain 9 5 22 7')
        f.shade(left + ramp, top, right - left - 2 * ramp, high, base, base, 0, ' texture grain 9 5 23 7')
    # the foot: columns down to the lower edge
    x = 33
    while x < 534:
        w = 8
        bottom = min(at_foot(x), at_foot(x + w)) - (inset - .8 if wide else inset)
        if bottom - end > 2:
            f.shade(x, end, w, bottom - end, base, base, 0, ' texture grain 9 5 24 7')
        x += w


def panel(right, top, inset=0):
    left = mirror(right)[::-1]
    x0, y0 = right[0]
    start = (x0 - 14 - inset, top)
    commands = [('M', *start), ('C', x0 - 5 - inset, top, x0, y0 - 12, x0, y0)]
    commands += smooth(right)
    commands += smooth([right[-1]] + left[1:])
    commands += [('C', 567 - x0, y0 - 12, 567 - x0 + 5 + inset, top, 567 - x0 + 14 + inset, top), ('L', *start)]
    return commands


def panel_beside(inset=0):
    """The landscape's keys' panel, one piece: under the silver top on the left, and beside it up to the case's edge."""
    top, under, inside, r = 16 + inset, 275.8 + inset, 553 + inset, 12
    right = wide_right(wide_panel_edge, wide_panel_foot, top + 18, 520, 1000, inset)
    x0 = right[0][1]
    # the left side is the right one's mirror, from the foot up to where it turns in under the silver top
    low = under + 18
    left = wide_right(wide_panel_edge, wide_panel_foot, low, 520, 1000, inset)
    outline = G.mirrored_outline(left, WIDE_ACROSS, wide_foot_curve(wide_panel_foot, inset))
    x1, lean = WIDE_ACROSS - left[0][1], -slope(wide_panel_edge, low)
    return ([('M', x0 - 14, top), ('C', x0 - 5, top, x0, top + 6, *right[0][1:])] + right[1:] + outline[len(left):-1] +
            [('C', x1 - lean * 12, under + 6, x1 + 5, under, x1 + 14, under), ('L', inside - r, under),
             ('Q', inside, under, inside, under - r), ('L', inside, top + r), ('Q', inside, top, inside + r, top),
             ('L', x0 - 14, top)])


BOX_RIGHT = [125]


def side(row):
    """the Compact group of a row of keys"""
    return 'left' if row < KEYS_BESIDE else 'right'


def decoration(f, layout):
    rows = LAYOUTS[layout]['rows']

    def at(row):
        """what follows belongs to this row and moves with it"""
        f.group(side(row))
        f.place = G.moved(*rows[row]) if any(rows[row]) else None
    # Eric's round 1: the blue legends are 25% larger, their tops where they were: the extra goes down.
    big = 1.25
    for code, (_, _, above) in enumerate(KEYS):
        if not above:
            continue
        row, column = divmod(code, 5)
        at(row)
        cx, cy = COLUMNS[column] - (0 if column else -1 * (row > 3)), LABEL_Y[row][column]
        if above[0] == '[':
            text = above[1:-1]
            # the box is as it was (at most a tenth more); the text in it is larger, lighter, and nearer its edges
            w = (Run(f, 12.5, BOX_INK, BOX_BLUE, 'Bold').width(text) + 12) * 1.08
            f.fill(cx - w / 2, cy - 8.5 - .6, w, 17 * 1.07, BOX_BLUE, 4)
            Run(f, 15.5, BOX_INK, BOX_BLUE, 'Medium').draw(cx, cy, text, w - 5)
            if code == 30:            # the line to the bracket enters the middle of the box's right side
                BOX_RIGHT[0] = cx + w / 2
        elif above[0] == '~':
            # over 2 to 9 the legends are as they were before the round-1 enlargement
            size = 19 if code in (21, 22, 23, 26, 27, 28, 32, 33) else 19 * big
            run = Run(f, size, LABEL, PANEL, bold=True)
            if '{=' in above:         # nPr, nCr: their P and C are the size of the RAND beside them, a little higher
                run.upright = 14 * big
                cy -= 5.2
            run.draw(cx, cy + SERIF_CAP * (size - 19) / 2, above, 96)
        else:
            size = 14 * big
            Run(f, size, LABEL, PANEL).draw(cx, cy + .7 * (size - 14) / 2, above, 96)
    # the brackets over the middle keys, with their names
    line = '#7f98a6'
    for row, x0, x1, y, text, tx in ((2, 58, 508, 447, 'BREAKEVEN', 284), (3, 58, 320, 529, 'DEPRECIATION', 190)):
        at(row)
        run = Run(f, 13, LABEL, PANEL)
        half = run.width(text) / 2 + 5
        f.line(x0, y, tx - half, y, 1.4, line)
        f.line(tx + half, y, x1, y, 1.4, line)
        f.line(x0, y, x0, y + 8, 1.4, line)
        f.line(x1, y, x1, y + 8, 1.4, line)
        run.draw(tx, y, text)
    # the line down the left of the digit keys, with the names of its four ranges
    # each branch meets the middle of its key's left side (the 7's, the 4's, the 1's and the 0's)
    right, down = zip(*rows)
    ends = [CENTRES[row][1] + down[row] for row in (4, 5, 6, 7)]
    f.group('right')
    f.place = G.moved(right[4], 0) if right[4] else None
    f.line(150, ends[0] - 3, 150, ends[3], 1.4, line)
    f.line(150, ends[0] - 3, 158, ends[0] - 3, 1.4, line)
    for y in ends[1:]:
        f.line(150, y, 158, y, 1.4, line)
    box = LABEL_Y[6][0] + down[6]
    f.line(BOX_RIGHT[0] - .5, box, 150, box, 1.4, line)
    for row, letters, y0 in ((4, 'BOND', 639), (5, 'BRK', 726), (6, 'TVM', 820), (7, 'CFLO', 893)):
        at(row)
        for i, c in enumerate(letters):
            f.text(141, y0 + i * 12.5, 11, LABEL, c)
    f.place = None


# ---- the keys ----------------------------------------------------------------------------------------------

def cap_box(code):
    row, column = divmod(code, 5)
    h = HEIGHTS[row][column]
    cx = COLUMNS[column] + (1 if column == 0 and row > 3 else 0)
    return cx - CAP_WIDTH / 2, CENTRES[row][column] - h / 2, CAP_WIDTH, h


GRID = (21, 22, 23, 26, 27, 28, 31, 32, 33, 36, 37, 38)     # the digits, the point and the equals sign


def curved_cap(x, y, w, h, rt, rb, sag):
    """The outline of a number-grid key: a small radius at the top corners, and a bottom edge that curves
    down in the middle (`sag` lower there than at its ends), its corners running smoothly into it."""
    yb = y + h - sag                                  # where the curved edge meets the corners
    cx = x + w / 2
    t = rb / (w / 2 - rb)
    corner_y = yb - t * 2 * sag                       # the tangent of the edge, back to the side
    pts = [('M', x + rt, y), ('L', x + w - rt, y)]
    pts += [('Q', x + w, y, x + w, y + rt)] if rt else []
    pts += [('L', x + w, corner_y - rb), ('Q', x + w, corner_y, x + w - rb, yb),
            ('Q', cx, y + h + sag, x + rb, yb), ('Q', x, corner_y, x, corner_y - rb)]
    pts += [('L', x, y + rt), ('Q', x, y, x + rt, y)] if rt else [('L', x, y)]
    return pts


def draw_key(f, code, rpn=False):
    x, y, w, h = cap_box(code)
    primary, shifted, _ = (RPN_KEYS.get(code) if rpn else None) or KEYS[code]
    radius = 13 if h < 50 else 15
    ring = 3.2
    grid = code in GRID
    if grid:
        f.path(RIM, curved_cap(x - ring, y - ring, w + 2 * ring, h + 2 * ring + 1.2, 5 + ring, 7 + ring, 3.5 + ring * .5))
    else:
        f.fill(x - ring, y - ring, w + 2 * ring, h + 2 * ring + 1.2, RIM, radius + ring)
    shift = primary in ('up', 'down')
    for state in (0, 1):
        c = CAP['down' if state else 'up']
        f.when = 'when key %d %d ' % (code, state)
        grow = state * TRAVEL
        H = h + grow
        if grid:
            f.path(c['cap'], curved_cap(x, y, w, H, 5, 7, 3.5))
            f.shade(x + 1.2, y + 1.1, w - 2.4, H * .5, c['high'], c['cap'], 3.8, ' texture sheen 1 1 %d signed 140' % (code + 7))
        else:
            f.fill(x, y, w, H, c['cap'], radius)
            f.shade(x + 1.2, y + 1.1, w - 2.4, H * .5, c['high'], c['cap'], radius - 1.2, ' texture sheen 1 1 %d signed 140' % (code + 7))
        if shift:
            tint, deep = BLUE_KEY if primary == 'up' else ORANGE_KEY
            x0, x1, y0, y1, r = x + 1.8, x + w - 1.8, y + 1.8, y + h * .55, radius - 3
            f.path(tint, [('M', x0, y1), ('L', x0, y0 + r), ('C', x0, y0 + r * .45, x0 + r * .45, y0, x0 + r, y0),
                          ('L', x1 - r, y0), ('C', x1 - r * .45, y0, x1, y0 + r * .45, x1, y0 + r), ('L', x1, y1)])
            f.fill(x0, y1, x1 - x0, 1.2, '#1a1a1d')
            arrow(f, x + w / 2, y + h * .3 + 1, primary)
            continue
        if grid:
            f.path(c['front'], curved_cap(x + 1.2, y + H * .56, w - 2.4, H * .44 - 1.2 - 1.2, 0, 6, 3.3))
        else:
            f.fill(x + 1.2, y + H * .56, w - 2.4, H * .44 - 1.2, c['front'], radius - 2)
            f.fill(x + 1.2, y + H * .56, w - 2.4, 6, c['front'])
        cx = x + w / 2
        legend_primary(f, cx, y + h * (.34 if shifted else .5), primary, c['cap'], w, h, 1.2 if grid else 1)
        if shifted:
            f.yscale = 1.095 if state else None
            f.ycentre = y + h * (.75 if shifted[0] == '~' else .76) + state * .8       # what is printed stretches about its middle
            if shifted[0] == '~':
                # the statistics keys' legends are a little lighter and smaller than the others
                light = code in (21, 22, 23, 26, 27, 28)
                more = 1.2 if grid and code not in (22, 31, 33) else 1     # the grid's orange legends, but not Sx,Sy, e^x, n!
                run = Run(f, (15.3 if light else 17) * more, ORANGE, c['front'], bold=not light)
                run.double = light
                if shifted == '~,/.':
                    point_key_legend(f, cx, y + h * .75 + state * .8 - 941.5, ORANGE)
                else:
                    if shifted == '~{=1}{=0}{^x}':     # 10^x: its 10 is the size of the LOG on the key beside it
                        run.size = run.upright = 12 * (1.2 if grid else 1)
                    run.draw(cx, y + h * .75 + state * .8, shifted, w - 6)
            else:
                Run(f, 12 * (1.2 if grid else 1), ORANGE, c['front']).draw(cx, y + h * .76 + state * .8, shifted, w - 8)
            f.yscale = f.ycentre = None
    f.when = ''
    pad = 4
    return 'key %d %s cover %s travel %s' % (
        code, f.box(x - pad, y - pad, w + 2 * pad, h + 2 * pad),
        f.box(x - 10, y - 10, w + 20, h + 22), f.n(-TRAVEL))


def point_key_legend(f, cx, dy, color):
    """The comma, the slash and the point under the point key, drawn where the photograph has them: measured on
    it, in photo pixels from the key's middle (284) and from the line of the other legends of the row."""
    f.ellipse(cx - 9.4, 943.4 + dy, 1.75, 1.95, color)                          # the comma's head
    f.polygon(color, (cx - 8.1, 944.2 + dy), (cx - 10.6, 949.2 + dy), (cx - 11.4, 948.7 + dy), (cx - 9.9, 944.6 + dy))   # its tail
    f.line(cx - 4.8, 949.6 + dy, cx + 3.3, 936.2 + dy, 2.0, color)                # the slash
    f.ellipse(cx + 8, 943.4 + dy, 1.6, 1.6, color)                              # the point


def arithmetic(f, x, y, size, value):
    """The four operators, halfway between the face's thin strokes and bold ones, and 5% larger."""
    cap, thick = size * .7 * 1.05, 1.3
    if value == '/':
        f.fill(x - cap * .5, y - cap * .09 * thick, cap, cap * .18 * thick, WHITE, cap * .03)
        for dy in (-.36, .36):
            f.ellipse(x, y + cap * dy, cap * .11 * thick, cap * .11 * thick, WHITE)
    elif value == '*':
        for way in (1, -1):
            f.line(x - cap * .36, y - cap * .36 * way, x + cap * .36, y + cap * .36 * way, cap * .19 * thick, WHITE)
    elif value == '-':
        f.fill(x - cap * .5, y - cap * .1 * thick, cap, cap * .2 * thick, WHITE, cap * .04)
    else:
        f.fill(x - cap * .5, y - cap * .1 * thick, cap, cap * .2 * thick, WHITE, cap * .04)
        f.fill(x - cap * .1 * thick, y - cap * .5, cap * .2 * thick, cap, WHITE, cap * .04)


def legend_primary(f, cx, cy, value, bg, width, height, more=1):
    size = (20 if height < 50 else 21) * more
    if value.startswith('LAST'):
        size *= .84        # the longest legend: smaller, to sit on the cap as the others do
    if value == '<-':
        G.legend(f, cx, cy, size * 1.7, WHITE, value, bg, head=.5)      # its barbs reach out half as far as the 30b's
    elif value in ('+', '-', '/', '*'):
        arithmetic(f, cx, cy, size * .95, value)
    elif value in ('=', '.', '+/-'):
        G.legend(f, cx, cy, size * .95, WHITE, value, bg)
    elif '{' in value:
        Run(f, size, WHITE, bg, 'Medium').draw(cx, cy, value, width - 8)
    else:
        w = G.advance(value, 'Medium') * size
        # the photograph's weight lies between our Medium and Bold: Medium, twice, a hair apart
        for dx in (-.2, .2):
            f.text(cx + dx, cy, size * min(1, (width - 8) / w), WHITE, value, 'medium')


# The two shift keys' arrows, traced from the photograph: each is a shaft, a stem and the two arms of a chevron, all
# strokes of one width with round ends, in photo pixels (the key's middle is at x 97, the arrows' reference line at
# y 645.8 for the first and 734.8 for the second).
SHIFT_ARROW_WIDTH = 2.1
SHIFT_ARROWS = {
    'up': (645.8, [((85.9, 652.8), (101.7, 652.8), (101.7, 643.0)), ((96.6, 648.1), (101.7, 643.0), (106.8, 648.1))]),
    'down': (734.8, [((85.9, 731.3), (101.9, 731.3), (101.9, 740.6)), ((96.7, 735.3), (101.9, 740.6), (107.2, 735.7))]),
}


def arrow(f, cx, cy, kind):
    """The shift keys' signs, dark on the colour: a shaft turning into a stem, with a chevron head."""
    ink = '#243845' if kind == 'up' else '#4a2c20'
    centre, strokes = SHIFT_ARROWS[kind]
    for points in strokes:
        moved = [(x - 97 + cx, y - centre + cy) for x, y in points]
        for (x0, y0), (x1, y1) in zip(moved, moved[1:]):
            f.line(x0, y0, x1, y1, SHIFT_ARROW_WIDTH, ink)


def face(rpn=False, layout='tall'):
    L = LAYOUTS[layout]
    small = L['compact']
    f = G.Face(SCALE)
    crop, actions = G.compact_view(small['size'], SCALE, {
        'plate': tuple(-v for v in small['park']), 'screen': small['window'], 'left': small['left'], 'right': small['right']},
        ('case', 'title'))
    head = ['face 1', '# HP 10bII+: our own drawing of the calculator%s.' % (', with the legends it shows in RPN mode' if rpn else ''),
            '# Generated by tools/gen_face_10b.py: edit that, not this file.',
            'size %d %d' % (L['size'][0] * SCALE, L['size'][1] * SCALE), 'aspect free', crop, 'background #00000000']
    head += ['font %s "PrimeJost-%s.ttf"' % (name, style)
             for name, style in (('regular', 'Regular'), ('medium', 'Medium'), ('bold', 'Bold'))]
    x, y, w, h = (v * SCALE for v in GLASS)
    w, h = 2 * round(w / 2), 2 * round(h / 2)
    f.group('screen', head)
    head += ['display %d %d %d %d %s %s' % (round(x), round(y), w, h, G.PAPER, G.LCD_INK), 'matrix %d %d' % (w // 2, h // 2)]
    f.group('case')
    case(f, layout)
    f.group('plate')
    compact_plate(f, layout)
    f.group('title')
    name_and_emblem(f)
    f.group('screen')
    window(f)
    decoration(f, layout)
    hot = []
    for code in range(40):
        row = code // 5
        f.group(side(row))
        f.group(side(row), hot)
        f.place = G.moved(*L['rows'][row]) if any(L['rows'][row]) else None
        hot.append(draw_key(f, code, rpn))
    return G.joined('\n'.join(head + hot + f.lines + actions) + '\n')


if __name__ == '__main__':
    if sys.argv[1] == '--glyphs':
        extract_glyphs(sys.argv[2])
        sys.exit()
    for name, rpn in (('10b', False), ('10b-rpn', True)):
        for end, layout in (('', 'tall'), ('-wide', 'wide')):
            with open(os.path.join(sys.argv[1], name + end + '.face'), 'w', encoding='utf-8', newline='\n') as file:
                file.write(face(rpn, layout))
