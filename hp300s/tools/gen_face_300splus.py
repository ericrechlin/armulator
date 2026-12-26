#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Draw the HP 300s+ as scalable paths and Jost text for the Lite face engine."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from drawing_300s import G, LANDSCAPE, UPRIGHT, advance, comma, exchange, lettering, minus  # noqa: E402

# Reference photograph, with 5 pixels of margin at the left and 14 at the top removed.
WIDTH, HEIGHT = 246, 478
SCALE = UPRIGHT[0] / WIDTH
# Keep the LCD's aspect and the round emblem. Move the rows to the same
# fractions of the full case as in the photograph without stretching the caps.
ROW_SCALE = UPRIGHT[1] / (HEIGHT * SCALE)
GLASS = (25.6, 76.6, 1010/SCALE, 400/SCALE)
PAPER, INK = "#82a6ae", "#112542"
WHITE, BLUE, GOLD = "#f8f9fd", "#4ac5fb", "#e0ac63"
PLATE = "#242429"
# Type sizes in the photograph's units. Leave the height of long words alone.
FUNCTION, NUMBER, WORD, OPERATOR = 10.2, 18.25, 16.25, 15.5
SECONDARY = 8
# Codes 0..45 match the common 300s matrix in reading order. The four cursor
# keys follow these, in the order up, left, right, down.
ROWS = (
    (194, ("", "", "MODE", "ON")),
    (222, ("x^2", "root", "fraction", "S-D")),
    (250, ("x^box", "divideR", "dms", "ENG", "(", ")")),
    (278, ("x^-1", "hyp", "sin", "cos", "tan", "x10^x")),
    (306, ("Simp", "CALC", "M+", "logbase", "log", "ln")),
    (336.5, ("7", "8", "9", "DEL", "AC")),
    (371, ("4", "5", "6", "*", "/")),
    (405.5, ("1", "2", "3", "+", "-")),
    (440, ("0", ".", "RCL", "Ans", "=")),
)
SHIFT = (
    "SHIFT", "", "SET UP", "",
    "x^3", "cube", "mixed", "convert",
    "nth", "FACT", "<-", "<-", "%", ",",
    "x!", "Abs", "sin^-1", "cos^-1", "tan^-1", "pi",
    "(-)", "Around", "M-", "RanInt", "10^box", "e^box",
    "", "CONV", "CLR", "INS", "OFF",
    "GCD", "LCM", "Int", "nPr", "nCr",
    "[STAT]", "[VERIFY]", "IntG", "Pol", "Rec",
    "Rnd", "Ran#", "STO", "DRG>", "",
)
ALPHA = {1: "ALPHA", 4: "A", 5: "B", 6: "C", 7: "D", 8: "E", 9: "F",
         10: "X", 11: "Y", 19: "e", 20: ":", 21: "=", 22: "M"}


def case(f):
    # Narrow two-piece rim around a nearly black, lightly grained face.
    for x, y, radius, top, bottom in (
        (0, 0, 21, "#6b6970", "#55565e"), (.6, .5, 20, "#bcbcc0", "#b9b9bb"),
        (1.5, 1, 19, "#67676e", "#787a7f"), (3, 2.7, 17, "#0c0d10", "#111115"),
        (3.9, 3.8, 16, "#46454b", "#35343b"),
    ):
        f.shade(x, y, WIDTH-2*x, HEIGHT-2*y, top, bottom, radius)
    f.shade(4.5, 4.6, 237, 468.8, "#212126", "#29282e", 15.5, " texture grain 4 4 107")
    f.across(5, 6, 56, 466, "#63657019", "#63657000", 15)
    f.across(180, 6, 61, 466, "#10101500", "#08080c28", 15)
    f.shade(6, 6, 234, 16, "#adadb10e", "#adadb100", 12)
    f.shade(6, 454, 234, 19, "#16141900", "#1614195e", 13)



def header(f):
    # Recessed solar window and the four very dark solar cells.
    f.shade(30, 23.4, 117, 36.7, "#67636a", "#111014", 3.3)
    f.fill(30.8, 24.2, 115.4, 35.1, "#0a090c", 2.8)
    for col in range(4):
        f.shade(32.1+28.35*col, 26.2, 28, 31.9, "#201a1d", "#130f13", .5)
    f.shade(32.8, 25.2, 111.4, 1.5, "#46404666", "#46404600", .6)
    badge(f, 191.5, 42)
    title = "HP 300s+ Scientific Calculator"
    # The font has its plus on the line of the small letters. On the case it
    # is centred on the digits.
    size, before = 151 / advance(title), "HP 300s"
    f.text(24.6, 69.4, size, WHITE, before, "medium", "left")
    f.text(24.6 + size*advance(before), 69.4 - .0895*size, size, WHITE, "+", "medium", "left")
    f.text(24.6 + size*advance("HP 300s+ "), 69.4, size, WHITE, title[9:], "medium", "left")


def badge(f, x, y):
    # The round white emblem sits on the plate with no rectangular surround.
    f.ellipse(x, y, 15.1, 15.1, "#131317")
    f.ellipse(x, y, 14.25, 14.25, WHITE)
    def outline(ink, *points):
        f.polygon(ink, *((x+dx, y+dy) for dx, dy in points))
    outline(PLATE, (-4.1,-14.6), (-.6,-14.6), (-4,-5.1), (-.8,-5.1),
            (0,-4.7), (.4,-3.7), (-3,5.7), (-6.4,5.7), (-3.2,-3.1),
            (-4.8,-3.1), (-8,5.7), (-11.3,5.7))
    outline(PLATE, (-4,14.7), (3.2,-5.1), (9.8,-5.1), (10.7,-4.6), (11,-3.5),
            (8,4.7), (7.1,5.5), (6.1,5.8), (2.5,5.8), (-.6,14.7))
    outline(WHITE, (3.2,3.9), (5.7,-3.1), (7.4,-3.1), (4.9,3.9))


def window(f):
    f.shade(24.5, 75.2, 195.5, 80.6, "#899698", "#0a0b0f", 2.2)
    f.shade(25, 76, 194.5, 79, "#1c3137", "#0f1014", 2)
    f.fill(*GLASS, PAPER, 1.5)
    f.fill(26.4, 154.9, 191.6, .7, "#98959c", .35)


def legend(f, x, y, size, name, ink, bg, width=None):
    """A legend is centred between its neighbours, including its raised parts."""
    def text(dx, dy, label, scale=1):
        f.text(x+dx, y+dy, size*scale, ink, label)

    def square(dx, dy, w, h, hollow=False):
        f.fill(x+dx-w/2, y+dy-h/2, w, h, ink)
        if hollow:
            f.fill(x+dx-w/2+.55, y+dy-h/2+.55, w-1.1, h-1.1, bg)

    def variable(dx, dy, h):
        G.symbol(f, G.S.X, x+dx, y+dy, h, ink, bg)

    if not name:
        return
    if name == ".":
        f.ellipse(x, y, 1.75, 1.75, ink)
    elif name in ("+", "-", "*", "/", "=", "<-", "nPr", "nCr"):
        G.legend(f, x, y, size, ink, name, bg)
    elif name == "divideR":
        G.legend(f, x-3.6, y, size, ink, "/", bg)
        text(3.6, 0, "R")
    elif name == "dms":
        f.ellipse(x-6.4, y-.65, 1.7, 1.7, ink)
        f.ellipse(x-6.4, y-.65, .78, .78, bg)
        for dx in (-1.8, 2.9, 7.1):
            u = x + dx
            f.path(ink, [("M", u-.95, y+2.2), ("Q", u+.2, y+.7, u, y-.1),
                         ("Q", u-1.25, y-.2, u-1.25, y-1.25),
                         ("Q", u-1.2, y-2.5, u, y-2.5),
                         ("Q", u+1.45, y-2.5, u+1.35, y-.9),
                         ("Q", u+1.3, y+1.2, u-.3, y+2.7)])
    elif name in ("(", ")", "pi"):
        symbol = {"(": G.S.LPAREN, ")": G.S.RPAREN, "pi": G.S.PI}[name]
        G.symbol(f, symbol, x, y, size*(.64 if name == "pi" else .8), ink, bg)
    elif name in ("root", "cube", "nth"):
        k = .78 if name != "root" else 1
        G.symbol(f, G.SQRT_LONG, x+.5, y+.3, 7*k, ink, bg)
        square(.5+2.6*k, .3+1.25*k, 4.6*k, 4.3*k, name == "nth")
        if name == "cube":
            text(-3, -3.1, "3", .68)
        if name == "nth":
            square(-3, -1.3, 2.5, 2.2)
    elif name in ("fraction", "mixed"):
        k = 1 if name == "fraction" else .7
        if name == "mixed":
            square(-4.7, 0, 2.8, 2.6)
            x += 1.5
        square(0, 0, 9*k, .75)
        square(0, -2.6*k, 5.4*k, 3*k)
        square(0, 2.6*k, 5.4*k, 3*k, True)
    elif name == ",":
        comma(f, x, y+.5, 5, ink)
    elif name == "S-D":
        text(-6.8, 0, "S")
        text(7.5, 0, "D")
        exchange(f, x, y, 1, ink)
    elif name == "convert":
        text(-10.2, .2, "a", .86)
        for dx, numerator in ((-6.4, "b"), (6.4, "d")):
            text(dx, -1.55, numerator, .68)
            text(dx, 1.55, "c", .68)
            square(dx, 0, 3.3, .42)
        exchange(f, x, y, .82, ink)
    elif name == "e":
        G.symbol(f, G.S.E, x, y, size*.68, ink, bg)
    elif name in ("(-)", "M-"):
        minus(f, x, y, size, ink, name == "M-")
    elif name == "logbase":
        text(-4, -.5, "log")
        square(4.6, 2.3, 2.6, 2.6)
        square(9, 0, 4.2, 6.8, True)
    elif name == "x!":
        variable(-1, .5, size*.65)
        # Lean the mark with the x, from its dot upwards.
        def lean(dx, dy):
            return x+2.55+dx+(2.3-dy)*.21, y+dy
        f.polygon(ink, lean(-.55, -2.8), lean(.55, -2.8), lean(.38, .95), lean(-.38, .95))
        f.ellipse(*lean(0, 2.3), .55, .55, ink)
    elif "^" in name:
        base, exp = name.split("^")
        sup = .65*size
        bw = size*.75 if base == "x" else advance(base)*size
        ew = sup*.72 if exp in ("box", "x") else advance(exp)*sup
        if base == "x":
            variable(-ew/2-.45, .7, size*.65)
        elif base == "e":
            G.symbol(f, G.S.E, x-ew/2-.4, y+.6, size*.64, ink, bg)
        elif base == "x10":
            text(-ew/2-.4, .25, base)
        else:
            text(-ew/2-.4, 0, base)
        sx = bw/2+.4
        if exp == "box":
            square(sx, -size*.25, sup*.63, sup*.63)
        elif exp == "x":
            variable(sx, -size*.25, sup*.62)
        else:
            text(sx, -size*.26, exp, .65)
    elif name == "DRG>":
        text(-2, 0, "DRG")
        f.polygon(ink, (x+7.5,y-2.5), (x+10.5,y), (x+7.5,y+2.5))
    elif name.startswith("["):
        text(0, 0, name[1:-1])
        half = size*advance(name[1:-1])/2+5.2
        for side in (-1, 1):
            dx = side*half
            f.line(x+dx, y-2.6, x+dx, y+2.6, .6, ink)
            f.line(x+dx, y-2.6, x+dx-side*4.2, y-2.6, .6, ink)
    else:
        lettering(f, x, y, size, ink, name, width or f.key_width-2)


def key(f, code, cx, cy, name):
    large = code >= 26
    w, h = (30.2, 19.2) if large else (25.7, 14.4)
    x, y = cx-w/2, cy-h/2
    f.key_width, f.white = w, WHITE
    # All coloured printing is on the plate between rows.
    blue, gold = SHIFT[code], ALPHA.get(code)
    line_y = y-(5.9 if large else 5.6)
    # The narrow signs above x10^x stand at the two ends of the cap.
    left = 11 if blue == "pi" else 4 if gold else 0
    legend(f, cx-left, line_y, SECONDARY, blue, BLUE, PLATE, w-6 if gold else w)
    if gold:
        legend(f, cx+(11.5 if blue else 0), line_y, SECONDARY, gold, GOLD, PLATE)

    # A stationary socket and one flat moving cap, including its lettering.
    f.shade(x-1.1, y-1.1, w+2.2, h+2.6, "#101015", "#424146", 2.9)
    f.fill(x-.65, y-.65, w+1.3, h+1.8, "#0e0f12", 2.5)
    f.when = f"cap {code} "
    top, bottom = ("#3d3c42", "#343339") if large else ("#999ba2", "#82858e")
    f.shade(x, y, w, h, "#1c1d22" if large else "#64666c", "#0e0f12", 2.1)
    f.shade(x+.2, y+.1, w-.4, h-.95, top, bottom, 1.9)
    f.shade(x+1.2, y+.2, w-2.4, .65, "#ffffff42", "#ffffff00", .3)
    f.across(x+.25, y+1.2, .75, h-3.1, "#ffffff1f", "#ffffff00", .25)
    size = FUNCTION
    if large:
        size = NUMBER if name.isdigit() else WORD if len(name) > 1 else OPERATOR
    legend(f, cx, cy-.3, size, name, WHITE, top)
    f.when = ""
    return f"key {code} {f.box(x,y,w,h)} cover {f.box(x-3,y-10,w+6,h+21)} travel {f.n(.95)}"


def arrows(f, top):
    # Four separate rounded triangular keys face the open centre of the pad.
    # Each cap is 25.2 wide and 17.8 from its outer edge to its tip.
    half, depth = 12.6, 8.9
    for code, (dx, dy) in enumerate(((0,-1), (-1,0), (1,0), (0,1)), 46):
        cx, cy = 195+16*dx, top+16*dy

        def point(u, v):
            """u across the key, v outwards"""
            return (cx+dx*v-dy*u, cy+dy*v+dx*u)

        def petal(rim, fill):
            def at(u, v):
                return point(u*(half+rim), (1-2*v)*(depth+rim))
            f.path(fill, [("M", *at(0, 0)), ("Q", *at(.62, 0), *at(.88, .16)),
                          ("Q", *at(1.12, .3), *at(.88, .47)), ("L", *at(.28, .9)),
                          ("Q", *at(0, 1.1), *at(-.28, .9)), ("L", *at(-.88, .47)),
                          ("Q", *at(-1.12, .3), *at(-.88, .16)), ("Q", *at(-.62, 0), *at(0, 0))])

        petal(1.5, "#101014")
        f.when = f"cap {code} "
        petal(.55, "#19191d")
        petal(0, "#3c3b41")
        f.polygon(WHITE, point(0, 4.85), point(-4.35, -1.75), point(4.35, -1.75))
        f.when = ""
        w, h = (2*depth, 2*half) if dx else (2*half, 2*depth)
        yield (f"key {code} {f.box(cx-w/2,cy-h/2,w,h)} "
               f"cover {f.box(cx-w/2-3,cy-h/2-3,w+6,h+7)} travel {f.n(.95)}")


def face(wide=False):
    f = G.Face(SCALE)
    design = LANDSCAPE if wide else UPRIGHT
    width, height = (n / SCALE for n in design)
    pitch = 1 if wide else ROW_SCALE
    header_offset = 110 * (pitch - 1)
    compact = (436, 196) if wide else (220, 376 + 246 * (pitch - 1))
    move = {"plate": (-width, 0), "screen": (-13, -68-header_offset), "keys": (-13, -85-194*(pitch-1))}
    # Keep the four arrows and three rows under the LCD. The other
    # six rows use exactly the same caps and printing on the right.
    right = (38, 78, 123, 165, 207, 249)
    if wide:
        for i, y in enumerate((20, 48, 80, 113, 146, 179)):
            move[f"row{i}"] = (-13, y - right[i])
    crop, moves = G.compact_view(compact, SCALE, move, ["case"])
    head = ["face 1", "# HP 300s+", f"size {design[0]} {design[1]}",
            "aspect free", "background #00000000", crop]
    head += [f'font {style.lower()} "PrimeJost-{style}.ttf"' for style in ("Regular", "Medium", "Bold")]
    f.group("case")
    f.place = G.sliced(((27, 27), (WIDTH-27, width-27)), ((32, 32), (HEIGHT-32, height-32)))
    case(f)
    f.place = G.moved(0, header_offset)
    header(f)
    f.group("plate")
    f.place = None
    f.fill(width, 0, *compact, PLATE)
    f.group("screen")
    f.place = G.moved(0, header_offset)
    head.extend(["compact-group screen", f"display {f.box(*GLASS)} {PAPER} {INK}",
                 "matrix 505 200", "compact-group keys"])
    window(f)
    f.place = None
    f.group("keys")
    code = 0
    for j, (y, row) in enumerate(ROWS):
        if wide and j >= 3:
            f.place = G.moved(width-246, right[j-3] - y)
            f.group(f"row{j-3}", head)
            f.group(f"row{j-3}")
        for i, value in enumerate(row):
            x = 38+42.6*i if len(row) == 5 else 33.6+35.55*i
            head.append(key(f, code, x, y * pitch, value))
            code += 1
    if wide:
        f.place = None
        f.group("keys", head)
        f.group("keys")
    head.extend(arrows(f, 202 * pitch))
    return G.joined("\n".join(head + f.lines + moves) + "\n")


if __name__ == "__main__":
    dest = ROOT / "hp300s/faces"
    dest.mkdir(exist_ok=True)
    (dest / "300splus.face").write_text(face(), encoding="utf-8", newline="\n")
