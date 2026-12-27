#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Draw the HP 17bII+ in face format. The output goes to the build folder."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "hp30b/tools"))
import gen_face as G  # noqa: E402

# Half photo units, straightened about the centre of the keyboard. The screen
# and the key wells are measured independently, including the two key pitches.
SIZE = (704, 1308)
WINDOW = (70, 158, 564, 166)
ROWS = (
    (458, ("menu",) * 6),
    (569, ("STO", "RCL", "%", "DSP", "PRT", "EXIT")),
    (680, ("INPUT", "+/-", "(", ")", "<-")),
    (791, ("up", "7", "8", "9", "/")),
    (909, ("down", "4", "5", "6", "*")),
    (1027, ("shift", "1", "2", "3", "-")),
    (1145, ("CLR", "0", ".", "=", "+")),
)
FRONTS = {7: "RND", 8: "MATH", 9: "MODES", 10: "PRINTER", 11: "MAIN",
          12: "CLR DATA", 13: "E", 14: "R down", 15: "x<>y", 21: "1/x",
          26: "y^x", 31: "sqrt", 32: "OFF", 33: "MEM", 34: "SHOW", 35: "LAST", 36: "x^2"}


def keys():
    code = 0
    for row, (top, labels) in enumerate(ROWS):
        for slot, label in enumerate(labels):
            if row < 3:
                w, h = 74, 62
                cx = 102 + 100 * slot
                if row == 2:
                    if slot == 0:
                        w += 100
                        cx += 50
                    else:
                        cx += 100
            else:
                w, h = 94, 70
                cx = 112 + 120 * slot
            yield code, (cx - w / 2, top, w, h), label, FRONTS.get(code, "")
            code += 1


PALETTE = G.MODELS["30b"]
BRUSH = " texture brushed 90 9 1 17 phase shared"


# The sides are slightly curved, as measured on the photograph with its tilt of
# 0.27 degrees removed: widest at half height and 10 units further in at each
# end, a parabola to within half a unit. The metal runs beside them, 22.5 units
# in above the step and 26.8 below it. The ends and the step are straight.
BOW = 10
RAIL = (22.5, 26.8)
FOLD = (378, 410)               # where the metal's sides turn in below the step
CORNER = 34
# The rails' light, as (how far in from the outline, the paint from there on).
LIGHT = (((3, "#424041"), (5, "#ffffff1c"), (8, "#0000001a"), (11, "#0000001a"), (14, "#0000001a"), (18, "#0000001f")),
         ((3, "#131214"), (9, "#ffffff05"), (16, "#ffffff05")))
METAL = (17, 20)                # from the top and from the bottom of the case
# The landscape is a case of its own: the display and the two upper rows on the
# left, the other five on the right, on one sheet of metal without the step.
# Keys and rows keep their sizes and distances, and the lowest rows of both
# sides are level. Each row is moved to (how far right, the height of its top).
WIDE = (1330, 720)
WIDE_ROWS = ((0, 443), (0, 554), (626, 88), (626, 199), (626, 317), (626, 435), (626, 553))
WIDE_HEAD = 20                  # how much lower the title and the display are
# Its Compact view: the size, and how far the display, the left and the right
# rows move. The display begins level with the first row of the right side.
WIDE_COMPACT = (1237, 620)
WIDE_MOVES = ((-41, -137), (-41, -60), (-52, -60))


def case(f):
    """The metal is a straight sheet, a little too wide. The curved black shell
    over it trims its sides, and the outline is cut out of everything last."""
    top_edge, bottom_edge = METAL[0], SIZE[1] - METAL[1]
    left, across = 22, SIZE[0] - 44
    # Opaque under all the edges, so that only the outline is translucent.
    f.fill(0, 0, *SIZE, "#1d1d1f")
    # A single brushed sheet folds under at the ends. The step casts a
    # short shadow above the soft keys. These stops follow the photograph.
    bands = [(top_edge, "#393c40"), (37, "#555b61"), (49, "#e9e9ea"), (100, "#e0e2e3"),
             (225, "#dcdedf"), (358, "#d3d7db"), (372, "#888d94"), (382, "#d9dbde"),
             (399, "#e5e6e8"), (402, "#797d83"), (419, "#afb3b9"), (480, "#c7cbd1"),
             (665, "#b6bbc1"), (870, "#9b9fa8"), (1060, "#868b95"), (1230, "#838893"),
             (1261, "#686c77"), (1274, "#d2d5db"), (bottom_edge, "#c3c6cd")]
    # Let the next band cover the antialiased lower edge at fractional zoom.
    for (top, color), (bottom, under) in zip(bands, bands[1:]):
        f.shade(left, top, across, min(bottom_edge, bottom + 3) - top, color, under, clauses=BRUSH)
    f.across(left, 18, 262, 1256, "#ffffff36", "#ffffff00")
    f.across(420, 18, 262, 1256, "#10141a00", "#10141a19")
    f.shade(left, 398, across, 2, "#f9fbfc80", "#ffffffca")
    f.shade(left, 400, across, 11, "#08090b4f", "#08090b00")
    shell(f, *SIZE)


def wide_case(f):
    """The landscape's sheet of metal: the photograph's colors from the top to
    the bottom without the step, and its light and shade at the two sides."""
    width, height = WIDE
    top_edge, bottom_edge = METAL[0], height - METAL[1]
    left, across = 22, width - 44
    f.fill(0, 0, width, height, "#1d1d1f")
    bands = [(top_edge, "#393c40"), (37, "#555b61"), (49, "#e9e9ea"), (100, "#e0e2e3"),
             (190, "#d9dbde"), (300, "#cbcfd4"), (420, "#b6bbc1"), (530, "#9b9fa8"), (610, "#868b95"),
             (height - 78, "#838893"), (height - 47, "#686c77"), (height - 34, "#d2d5db"), (bottom_edge, "#c3c6cd")]
    for (top, color), (bottom, under) in zip(bands, bands[1:]):
        f.shade(left, top, across, min(bottom_edge, bottom + 3) - top, color, under, clauses=BRUSH)
    f.across(left, 18, 262, height - 52, "#ffffff36", "#ffffff00")
    f.across(width - left - 262, 18, 262, height - 52, "#10141a00", "#10141a19")
    shell(f, width, height)


def side(height, inset, metal=False):
    """How far in a line beside the outline is at y: `inset` from the outline
    or, with `metal`, from the edge of the metal."""
    # The landscape's sides have the same shape, smaller, and no bend at the
    # step: at that height it would only be a jitter in the edge.
    bow, (above, below) = BOW * height / SIZE[1], RAIL if height == SIZE[1] else (24, 24)

    def x(y):
        t = min(1, max(0, (y - FOLD[0]) / (FOLD[1] - FOLD[0])))
        rail = above + (below - above) * t * t * (3 - 2 * t) if metal else 0
        return bow * (2 * y / height - 1) ** 2 + rail + inset
    return x


def down(x, top, bottom, metal=False):
    """The line x(y) from top to bottom, without its first point."""
    stops = [top, *(FOLD if metal else ()), bottom]
    return [G.bow(a, b, x) for a, b in zip(stops, stops[1:])]


def rounded(x, top, bottom, radius):
    """The line x(y) from top to bottom with its two ends rounded inwards."""
    a, b, k = top + radius, bottom - radius, .4477 * radius
    return [("M", x(top) + radius, top), ("C", x(top) + k, top, x(top + k), top + k, x(a), a), *down(x, a, b),
            ("C", x(bottom - k), bottom - k, x(bottom) + k, bottom, x(bottom) + radius, bottom)]


def shell(f, width, height):
    top, bottom, grain = METAL[0], height - METAL[1], " texture grain 9 4 57"
    edge = side(height, 0, metal=True)
    wing = min(edge(top + 51), edge(bottom - 48)) - 1

    def draw(mirror, color, commands):
        f.path(color, [(c, *[width - n if mirror and i % 2 == 0 else n for i, n in enumerate(v)]) for c, *v in commands])

    for mirror in (False, True):
        # The metal turns away from the light along its sides. The strips all
        # begin under the shell, so each has only its inner edge.
        for step in range(8):
            inner = side(height, 16 * (step + .5) / 8, metal=True)
            draw(mirror, "#1315180e", [("M", 21, top), ("L", inner(top), top), *down(inner, top, bottom, True), ("L", 21, bottom)])
        # Its corners curl under the black rails.
        for y, way in ((top, 1), (bottom, -1)):
            draw(mirror, "#18171a", [("M", edge(y) - 2, y), ("L", edge(y) + 18, y),
                                     ("Q", edge(y), y, edge(y + 18 * way), y + 18 * way), ("L", edge(y) - 2, y + 18 * way)])
        draw(mirror, "#1d1d1f", [("M", 0, 0), ("L", edge(0), 0), *down(edge, 0, height, True), ("L", 0, height)])
        for y, h, light, dark in ((top, 51, "#32302f", "#1d1d1f"), (bottom - 48, 48, "#1d1d1f", "#3c393b")):
            f.shade(width - wing if mirror else 0, y, wing, h, light, dark)
    f.shade(0, 0, width, top, "#3c3938", "#32302f", clauses=grain)
    f.shade(0, bottom, width, METAL[1], "#3c393b", "#454143", clauses=grain)
    # The rails beside the metal: each is one grained shape, with the light
    # along it in plain translucent strips.
    hem = G.backwards([("M", edge(top) - 1, top), *down(side(height, -1, metal=True), top, bottom, True)])
    for mirror, tones in enumerate(LIGHT):
        for inset, paint in tones:
            clause = " texture grain 10 4 53" if inset == 3 else ""
            draw(mirror, paint + clause, [*rounded(side(height, inset), top, bottom, 31 - inset), ("L", *hem[0][1:]), *hem[1:]])
    # What is outside the outline is taken away again: there the page shows.
    outline = rounded(side(height, 0), 0, height, CORNER)
    for mirror in (False, True):
        draw(mirror, "letterbox", [("M", -2, -2), ("L", outline[0][1], -2), ("L", *outline[0][1:]),
                                   *outline[1:], ("L", outline[0][1], height + 2), ("L", -2, height + 2)])


def title(f):
    # The font has its plus on the line of the small letters. On the case it
    # is centred on the capitals beside it.
    for x, y, label in ((70, 75, "HP 17bII"), (70 + 34 * G.advance("HP 17bII"), 75 - .0895 * 34, "+"),
                        (70, 112, "Financial Calculator")):
        f.text(x, y, 34, "#2e2b2b", label, "medium", "left")
    # The 35s emblem and its silver finish, beside the two lines. The dark
    # fold of the metal ends just above it.
    G.emblem(f, 532, 57, 104, 104 * 98 / 155, {
        "#121215": "#202022", "#535355": "#5c5c60", "#252527": "#101012", "#f3f0ed": "#f1f1f3",
        "#a6a5a7": "#b4b5bb", "#f5f3f1": "#f3f3f5", "#77777a": "#828288", "#262628": "#101012"})


def window(f):
    f.fill(52, 141, 600, 202, "#fcfcfe80", 26)
    f.fill(53, 141, 598, 200, "#101012", 25)
    f.shade(55, 143, 594, 196, "#4b4a4e", "#262628", 23, " texture grain 6 4 85")
    f.shade(63, 150, 578, 182, "#151416", "#454447", 15)
    f.fill(67, 155, 570, 172, "#131516", 11)
    f.fill(*WINDOW, "#b9c4ac", 8)


def label(f, cx, cy, size, value, color, bg):
    if value == "menu":
        for dx in (-12, 12):
            f.line(cx + dx, cy + 5, cx, cy - 5, 3.6, color)
    elif value in ("(", ")"):
        # This and the signs below: sizes, strokes and gaps as on the photograph.
        way = 1 if value == "(" else -1
        f.path(color, [(c, *[cx + way * n if i % 2 == 0 else cy + n for i, n in enumerate(v)]) for c, *v in (
            ("M", -.4, -10), ("Q", -5.2, 0, -.4, 10), ("L", 2.8, 10), ("Q", -1.2, 0, 2.8, -10), ("L", -.4, -10))])
    elif value == "+/-":
        # The plus, the slash and the minus stand on one middle line.
        f.fill(cx - 22.2, cy - 1.75, 16, 3.5, color, .5)
        f.fill(cx - 15.95, cy - 7.9, 3.5, 15.8, color, .5)
        f.polygon(color, (cx + 1.8, cy - 9.9), (cx + 5.3, cy - 9.9), (cx - 1.6, cy + 9.9), (cx - 5.1, cy + 9.9))
        f.fill(cx + 6.2, cy - 1.75, 16, 3.5, color, .5)
    elif value == "<-":
        G.block_arrow(f, color, cx + 16.3, cx - 16.3, cy, 13, 7, 16.4)
    elif value in ("up", "down"):
        G.triangle(f, cx, cy + (value == "down"), 32, 14.8, color, value)
    elif value == "/":
        f.fill(cx - 13.9, cy - 2.1, 27.8, 4.2, color, .6)
        for dy in (-8.4, 8.4):
            f.ellipse(cx, cy + dy, 2.8, 2.8, color)
    elif value == "-":
        f.fill(cx - 13.3, cy - 2.3, 26.6, 4.6, color, .7)
    elif value == "=":
        for dy in (-4.2, 4.2):
            f.fill(cx - 12.9, cy + dy - 2.4, 25.8, 4.8, color, .7)
    elif value == "+":
        f.fill(cx - 11.9, cy - 2, 23.8, 4, color, .7)
        f.fill(cx - 2, cy - 11.9, 4, 23.8, color, .7)
    elif value == "*":
        f.polygon(color, *((cx + dx, cy + dy) for dx, dy in (
            (-2.8, 0), (-9.6, -7.4), (-6.7, -10.3), (0, -3), (6.7, -10.3), (9.6, -7.4),
            (2.8, 0), (9.6, 7.4), (6.7, 10.3), (0, 3), (-6.7, 10.3), (-9.6, 7.4))))
    elif value == "x^2":
        G.symbol(f, G.S.X, cx - 3.9, cy + 1, 10.4, color, bg)
        f.text(cx + 8.8, cy - 4.3, 10.4, color, "2", "bold")
    elif value == "1/x":
        f.text(cx - 13, cy, 15.7, color, "1", "bold")
        f.polygon(color, (cx + .1, cy - 7.6), (cx + 2.5, cy - 7.6), (cx - 4.9, cy + 7.6), (cx - 7.3, cy + 7.6))
        G.symbol(f, G.S.X, cx + 8.8, cy + .6, 11.2, color, bg)
    elif value == "sqrt":
        G.symbol(f, G.SQRT_LONG, cx, cy, size * .84, color, bg)
        G.symbol(f, G.S.X, cx + 6, cy + 2, size * .48, color, bg)
    elif value == "R down":
        f.text(cx - 6, cy, size, color, "R", "medium")
        f.fill(cx + 4, cy - 6, 4, 9, color)
        G.triangle(f, cx + 6, cy + 4, 10, 6, color, "down")
    elif value == ".":
        G.symbol(f, G.S.DOT, cx, cy, 9.6, color, bg)
    elif value == "x<>y":
        G.symbol(f, G.S.X, cx - 17, cy, 11, color, bg)
        G.symbol(f, G.S.Y, cx + 17, cy + 1, 14, color, bg)
        # The upper > and lower < on the blue front have no shafts.
        for dy, sign in [(-3.4, 1), (3.4, -1)]:
            outline = [(-5, -3.3), (5, -.85), (5, .85), (-5, 3.3), (-5, 1.45), (.6, 0), (-5, -1.45)]
            f.polygon(color, *((cx+sign*dx, cy+dy+row) for dx, row in outline))
    else:
        G.legend(f, cx, cy, size, color, value, bg)


def draw_key(f, code, box, primary, front):
    # The 30b's well, edge heights and stroke sizes, with two different
    # key heights here and a double-width INPUT.
    x, y, w, h = box
    u, cx = h / 72, x + w / 2
    travel, band = 3 * u, h * PALETTE["front"]
    f.key_width, f.white = w, PALETTE["white"]
    top, bottom, edge = PALETTE["keys"]["well"]
    f.rect(x - 4*u, y - 4*u, w + 8*u, h + 8*u, 10*u, f"gradient {top} {bottom}",
           f" stroke {edge} {1.5 * u}")
    for state, name in enumerate(("up", "down")):
        c = PALETTE["keys"][name]
        f.when = f"when key {code} {state} "
        f.fill(x, y, w, h + state * travel, c["cap"], 7*u)
        f.fill(x + u, y + 2*u, w - 2*u, 2.5*u, c["high"], 1.5*u)
        f.fill(x + u, y + 3*u, 1.53*u, h - 6*u, c["left"], .7*u)
        f.fill(x + w - 2.53*u, y + 3*u, 1.53*u, h - 6*u, c["right"], .7*u)
        f.fill(x + u, y + h - band, w - 2*u, band + state * travel, c["front"], 4*u)
        front_y = y + h - band / 2 + state * .75 * u
        f.yscale, f.ycentre = (1.095 if state else None), front_y
        if primary == "shift":
            # Leave a narrow black rim around the blue bar on the front of the key.
            f.shade(x + w * .07, front_y - h * .125, w * .86, h * .25, *PALETTE["bar"], radius=3*u)
        elif front:
            label(f, cx, front_y, 18.5, front, PALETTE["blue"], c["front"])
        f.yscale = f.ycentre = None
        if primary != "shift":
            size = 35 if primary.isdigit() else (30 if h > 62 else 25)
            label(f, cx, y + .31*h, size, primary, f.white, c["cap"])
    f.when = ""
    return f"key {code} {f.box(*box)} cover {f.box(x-14, y-21, w+28, h+38)} travel {f.n(-travel)}"


def face(wide=False):
    f = G.Face(2)
    width, height = WIDE if wide else SIZE
    head = ["face 1", "# HP 17bII+. Generated by gen_face_17b.py", "size %d %d" % (width * f.scale, height * f.scale),
            "aspect free", "background #00000000"]
    # Compact removes the frame and the empty space above the keyboard.
    # The rows of keys keep their distances there.
    compact = WIDE_COMPACT if wide else (616, 233 + ROWS[-1][0] - ROWS[0][0] + 118)
    park = 1400 if wide else 800
    moves = {"screen": WIDE_MOVES[0] if wide else (-44, -129), "compact-plate": (-park, 0)}
    rows = []
    for i, (top, _) in enumerate(ROWS):
        x, y = WIDE_ROWS[i] if wide else (0, top)
        rows.append(G.moved(x, y - top) if wide else None)
        moves[f"row{i}"] = WIDE_MOVES[1 + bool(x)] if wide else (-44, 233 - ROWS[0][0])
    crop, actions = G.compact_view(compact, f.scale, moves, ("case", "title"))
    head += [crop] + [f'font {weight.lower()} "PrimeJost-{weight}.ttf"' for weight in ("Regular", "Medium", "Bold")]
    f.group("screen", head)
    display = (WINDOW[0], WINDOW[1] + (WIDE_HEAD if wide else 0), *WINDOW[2:])
    head += [f"display {f.box(*display)} #b9c4ac #141a12", "matrix %d %d" % WINDOW[2:]]
    if wide:
        # The page rounds this rectangle to whole pixels before it fits the display into it, by its height first: one
        # pixel less there was up to three across. With two units more above and below, the width decides at every size.
        x, y, w, h = display
        head.append("# screen " + f.box(x, y - 2, w, h + 4))
    f.group("case")
    (wide_case if wide else case)(f)
    f.group("compact-plate")
    f.shade(park, 0, *compact, "#dfe1e4", "#838893", clauses=BRUSH)
    f.place = G.moved(0, WIDE_HEAD) if wide else None
    f.group("title")
    title(f)
    f.group("screen")
    window(f)
    for code, box, primary, front in keys():
        row = next(i for i, (top, _) in enumerate(ROWS) if top == box[1])
        group = f"row{row}"
        f.place = rows[row]
        f.group(group, head)
        f.group(group)
        head.append(draw_key(f, code, box, primary, front))
        if code in (32, 35):
            f.text(box[0] + box[2] / 2, 1236, 24, "#202023", "ON" if code == 32 else "ENTER")
    return G.joined("\n".join(head + f.lines + actions) + "\n")


if __name__ == "__main__":
    sys.stdout.write(face())
