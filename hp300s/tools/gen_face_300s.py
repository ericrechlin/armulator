#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Draw the HP SmartCalc 300s plate in units of the 428 by 862 case in
the reference photograph. The face contains only paths, text and fills."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from drawing_300s import G, LANDSCAPE, UPRIGHT, advance, comma, exchange, lettering, minus  # noqa: E402

SCALE = 3
WIDTH, HEIGHT = (n // SCALE for n in UPRIGHT)
INK, PAPER = "#1c2750", "#a4bc99"
WHITE, GOLD, AMBER = "#d9e4ee", "#d7b850", "#c5863b"
FUNCTION, NUMBER, WORD, OPERATOR = 15, 24.75, 18.75, 24
SECONDARY, FRONT = 12.75, 9.25
BADGE = {
    "#121215": "#202022", "#535355": "#5c5c60", "#252527": "#101012", "#f3f0ed": "#f1f1f3",
    "#a6a5a7": "#b4b5bb", "#f5f3f1": "#f3f3f5", "#77777a": "#828288", "#262628": "#101012",
}

# In the same order as the electrical connections in page/keys.js.
ROWS = (
    ("SHIFT", "ALPHA", "MODE", "ON"),
    ("x^2", "root", "frac", "S-D"),
    ("x^box", "(-)", "dms", "ENG", "(", ")"),
    ("x^3", "HYP", "SIN", "COS", "TAN", "x10^x"),
    ("x^-1", "M+", "ABS", "logbase", "LOG", "LN"),
    ("7", "8", "9", "DEL", "AC"),
    ("4", "5", "6", "*", "/"),
    ("1", "2", "3", "+", "-"),
    ("0", ".", "RCL", "ANS", "="),
)
SHIFT = {
    2: "SET UP", 5: "cube", 6: "mixed", 7: "convert", 8: "nth", 10: "<-", 11: "<-", 12: "%", 13: ",",
    16: "SIN^-1", 17: "COS^-1", 18: "TAN^-1", 19: "pi", 20: "X!", 21: "M-", 24: "10^box", 25: "e^box",
    28: "CLR", 29: "INS", 30: "OFF", 34: "nPr", 35: "nCr", 36: "[STAT]", 39: "POL", 40: "REC",
    41: "RND", 42: "RAN#", 43: "STO", 44: "DRG>",
}
ALPHA = {7: "Y", 9: "A", 10: "B", 13: "X", 14: ":", 15: "C", 16: "D", 19: "e", 21: "M"}


def housing(f, h):
    # Moulded shell and a narrow seam around the blue insert.
    def layer(x, y, inset, top, bottom, rt, rb):
        G.two_radii(f, x, y, WIDTH - 2*x, h-y-inset, top, bottom, rt, rb)
    layer(0, 0, 0, "#83919c", "#586978", 37, 48)
    layer(1, 1, 1.4, "#c9d0d3", "#8597a7", 36, 47)
    layer(3, 2.4, 4, "#d4d9da", "#bac4ca", 35, 45)
    G.across_two_radii(f, 5, 4, 418, h-11, "#acbcc4", "#8594a0", 33, 43)
    layer(10, 9, 7, "#0c2437", "#25658f", 29, 41)
    layer(11, 10, 8, "#4c8bd2", "#73b9ed", 28, 40)
    layer(12, 11, 10, "#071d4f", "#1483c3", 28, 39)
    layer(13, 12, 14, "#003996", "#003280", 27, 38)
    # Soft glossy reflections. Keep them under the windows and legends.
    f.across(14, 13, 400, h-29, "#00144173", "#00307428", 29)
    f.shade(31, 33, 366, h-67, "#1864c437", "#00379500", 13)
    f.shade(34, 35, 360, h-65, "#002f8288", "#00349522", 11)
    for i in range(16):
        f.path("#146fff03", [
            ("M", 412, 112+i*18), ("C", 336+i*2, h*.5, 67+i*9, h*.77, 44+i*7, h-30-i),
            ("L", 380, h-30-i), ("Q", 410, h-30-i, 412, h-75)])
    f.shade(15, h-135, 398, 117, "#00155000", "#001c5370", 29)
    f.across(18, 26, 44, h-60, "#1361c72a", "#1c6dce00", 21)
    f.shade(28, h-42, 372, 22, "#08397a00", "#0b4892ee", 9)
    f.path("#aedfffcd", [("M", 19, h-31), ("Q", 25, h-25, 54, h-25),
                          ("L", 375, h-25), ("Q", 401, h-25, 409, h-32),
                          ("Q", 405, h-21, 374, h-21), ("L", 54, h-21),
                          ("Q", 23, h-21, 19, h-31)])
    f.shade(33, h-20, 362, 8, "#1b5fa2", "#75b7ed", 4)


def header(f):
    f.shade(61, 43, 195, 64, "#0e73b9", "#12558f", 7)
    f.shade(62, 44, 193, 61, "#022453", "#000008", 6)
    f.fill(64, 49, 189, 55, "#000204", 4)
    f.shade(67, 42, 184, 3, "#94c1e6aa", "#136dd477", 1.5)
    f.shade(64, 49, 189, 4, "#000203", "#070d11", 2)
    # Light on the edge of the shallow recess round the badge, tapering
    # into the corners. The plate itself has the same blue on both sides.
    f.path("#5f82b8", [("M", 305, 51.3), ("Q", 307.5, 47.2, 315, 47.2), ("L", 357.5, 47.2),
                       ("Q", 365.5, 47.2, 368, 52.3), ("Q", 364, 49.5, 357.5, 49.5),
                       ("L", 315, 49.5), ("Q", 309, 49.5, 305, 51.3)])
    f.path("#788fb4", [("M", 303.7, 86), ("Q", 304.2, 91.5, 310.5, 91.5), ("L", 360, 91.5),
                       ("Q", 366, 91.5, 366.7, 86), ("Q", 367.6, 92.9, 360, 92.9),
                       ("L", 310.5, 92.9), ("Q", 303, 92.9, 303.7, 86)])
    G.emblem(f, 305, 53, 60, 60*98/155, BADGE)
    title = "HP SmartCalc 300s Scientific Calculator"
    f.text(53, 116.5, 257/advance(title), WHITE, title, "medium", "left")


def variable(f, x, y, height, color):
    """The SmartCalc has a capital X with four flat serifs and a lighter rising stroke."""
    outline = [(-3.7, -4.1), (-5, -4.3), (-5, -5), (-.7, -5), (-.7, -4.3), (-2.1, -4.1), (.25, -.8),
               (3, -4.1), (1.7, -4.3), (1.7, -5), (5.5, -5), (5.5, -4.3),
               (4.25, -4.1), (.8, 0)]
    outline += [(-a, -b) for a, b in outline]
    f.polygon(color, *((x + a*height/10, y + b*height/10) for a, b in outline))


def legend(f, x, y, size, value, color, bg):
    def text(cx, cy, h, string):
        f.text(cx, cy, h, color, string)

    def box(cx, cy, w, h, solid=False):
        f.fill(cx-w/2, cy-h/2, w, h, color)
        if not solid:
            f.fill(cx-w/2+1, cy-h/2+1, w-2, h-2, bg)

    if value in ("+", "-", "*", "/", "=", ".", "<-", "nPr", "nCr"):
        G.legend(f, x, y-4 if value == "." else y, size, color, value, bg)
    elif value in ("root", "cube", "nth"):
        x += 1 if value != "root" else 0
        for a, b in zip([(-8, 0), (-5, 4), (-2, -5)], [(-5, 4), (-2, -5), (7, -5)]):
            f.line(x+a[0], y+a[1], x+b[0], y+b[1], 1.5, color)
        box(x+3, y+1.6, 7.5, 6, value != "nth")
        if value == "cube":
            text(x-7, y-4, 8, "3")
        if value == "nth":
            box(x-7, y-4, 5, 4, True)
    elif value in ("frac", "mixed"):
        if value == "mixed":
            box(x-7.5, y, 5, 4, True)
            x += 4
        box(x, y, 15, 1.45, True)
        for sign in (-1, 1):
            box(x, y+4.6*sign, 9, 4.5, sign < 0 and value == "frac")
    elif value == "S-D":
        text(x-10, y, size, "S")
        text(x+11, y, size, "D")
        exchange(f, x, y, 1.3, color)
    elif value == "convert":
        for dx, ch in [(-17, "a"), (-11, "b"), (10, "d")]:
            text(x+dx, y if ch == "a" else y-3, 9, ch)
            if ch != "a":
                text(x+dx, y+4, 9, "c")
                box(x+dx, y, 6, .8, True)
        exchange(f, x, y, 1.22, color)
    elif value == ",":
        comma(f, x, y+.8, 5.75, color)
    elif value == "M-":
        minus(f, x, y, size, color, True, .59)
    elif value == "(-)":
        # Between the long stroke of M− and the hyphen of the font.
        for side, shape in ((-1, "("), (1, ")")):
            lettering(f, x+side*5.4, y, size, color, shape, .84*size*advance(shape))
        f.fill(x-3.2, y-.35, 6.4, 1.5, color)
    elif value == "X!":
        variable(f, x-2.2, y, size*.69, color)
        text(x+5.4, y, size, "!")
    elif value == "e":
        G.symbol(f, G.S.E, x, y, size*.64, color, bg)
    elif "^" in value:
        base, exponent = value.split("^")
        small = .68*size
        extent = .76*size if base == "x" else advance(base)*size
        w = 6 if exponent == "box" else advance(exponent)*small
        cx = x-w/2-1
        if base == "x":
            variable(f, cx, y+.6, size*.69, color)
        elif base == "e":
            G.symbol(f, G.S.E, cx, y+1, size*.61, color, bg)
        else:
            text(cx, y+.5, size, base)
        if exponent == "box":
            box(x+extent/2+1, y-3, 5, 5, True)
        elif exponent == "x":
            variable(f, x+extent/2+1, y-3.4, small*.65, color)
        else:
            text(x+extent/2+1, y-.26*size, small, exponent)
    elif value == "logbase":
        lettering(f, x-6, y, size, color, "LOG", 22)
        box(x+8, y+3, 5, 5, True)
        box(x+15, y, 6.5, 10)
    elif value == "pi":
        f.line(x-4, y-3, x+4, y-3, 1.15, color)
        for dx in (-2, 2):
            f.line(x+dx, y-3, x+dx-.7, y+4, 1.2, color)
    elif value == "dms":
        f.ellipse(x-8, y-2, 2.2, 2.2, color)
        f.ellipse(x-8, y-2, 1, 1, bg)
        for dx in (-2, 3.6, 9.2):
            G.symbol(f, G.S.COMMA, x+dx, y-.3, 7.3, color, bg)
    elif value.startswith("["):
        text(x, y, size, value[1:-1])
        # Low half brackets on the foot of the letters, clear of the S and T.
        for d in (-1, 1):
            f.polygon(color, *((x+.2+d*u, y+v) for u, v in (
                (16.6, -1.85), (19.8, -1.85), (19.8, 4.45), (18.7, 4.45), (18.7, -.75), (16.6, -.75))))
    elif value == "DRG>":
        text(x-5.2, y, size, "DRG")
        f.polygon(color, (x+10.2, y-4), (x+16.2, y), (x+10.2, y+4))
    else:
        width = {"SHIFT": 31, "ALPHA": 38, "MODE": 36}.get(value, f.key_width-4)
        if (size == SECONDARY or size == FUNCTION) and value not in ("ALPHA", "MODE"):
            width = min(width, .84 * size * advance(value))
        lettering(f, x, y, size, color, value, width)


def key(f, index, cx, cy, w, h, value):
    """A 20b-style bevel. As the key rocks up the front grows at its foot."""
    x, y = cx-w/2, cy-h/2
    f.key_width, f.white = w, WHITE
    travel = h*.045
    f.shade(x-2, y-2, w+4, h+4, "#01061a", "#1d5080", 6)
    f.fill(x-1.5, y-1.5, w+3, h+3, "#04060d", 5)
    if index in SHIFT:
        # The stacked signs need more height than the single line of type.
        offset = 8.6 if index in (5, 6, 7, 8) else 7.3
        legend(f, cx, y-offset, SECONDARY, SHIFT[index], GOLD, "#002e77")
    for pressed in (0, 1):
        f.when = f"when key {index} {pressed} "
        # The two planes meet in a straight line. Put it on a whole pixel
        # of the drawing, 34.5% of the cap above its foot as in the photograph.
        band = round((y+h*.655)*SCALE)/SCALE
        front = y+h-band
        lower = front+pressed*travel
        f.shade(x, y, w, h+pressed*travel, "#353942", "#090a0e", 4)
        f.shade(x+.65, y+.45, w-1.3, h-front+5, "#1d2026", "#14161a", 3.6)
        f.shade(x+2, y+.6, w-4, 1.5, "#525966", "#282b31", .7)
        f.fill(x+w-1.4, y+2.5, .75, h-5, "#54545a99", .4)
        edge, foot = "#303237", "#2c2e34" if pressed else "#292b30"
        f.shade(x+.6, band, w-1.2, lower-.6, edge, foot, 2.4)
        f.shade(x+.6, band, w-1.2, 4, edge, G._mix(edge, foot, 4/(lower-.6)))
        f.shade(x+2, y+h+pressed*travel-1.8, w-4, 1, "#292a2d00", "#b7c8d680", .5)
        if index in ALPHA:
            f.yscale = 1.1 if pressed else None
            f.ycentre = y+h*.855+pressed*travel/2
            legend(f, cx, f.ycentre-.55, FRONT, ALPHA[index], AMBER, edge)
            f.yscale = f.ycentre = None
        size = FUNCTION
        if index >= 26:
            size = NUMBER if value.isdigit() else WORD if len(value) > 1 else OPERATOR
        legend(f, cx, y+h*.38, size, value, {0:GOLD, 1:AMBER}.get(index, WHITE), "#191b22")
    f.when = ""
    return f"key {index} {f.box(x,y,w,h)} cover {f.box(x-5,y-12,w+10,h+21)} travel {f.n(-travel)}"


def pad(f):
    x, y = 338, 343
    f.shade(x-48, y-48, 96, 96, "#06132c", "#15427d", 13)
    f.shade(x-47, y-47, 94, 94, "#080c12", "#121217", 12)
    f.shade(x-45, y-45, 90, 90, "#edeff0", "#aeb2ba", 11)
    f.across(x-44, y-44, 88, 87, "#b2b6bf", "#e3e3e3", 10)
    f.shade(x-43, y-43, 86, 84, "#e0e0df", "#c2c4c6", 9)
    f.fill(x-20, y-20, 40, 40, "#8f9199", 4)
    f.shade(x-19, y-19, 38, 38, "#242933", "#414450", 3)
    f.shade(x-18, y-18, 36, 29, "#ffffff", "#d9dadd", 3)
    f.shade(x-17, y+10, 34, 6, "#90939b", "#33353d", 2)
    for code, (dx, dy) in enumerate(((0,-1), (-1,0), (1,0), (0,1)), start=46):
        u, v = x+34*dx, y+34*dy
        for state in (0, 1):
            f.when = f"when key {code} {state} "
            for size, color in ((7.7, "#343742"), (6, "#70747a" if state else "#f6f6f6")):
                f.polygon(color, (u+dx*size, v+dy*size),
                          (u-(dy+dx*.7)*size, v+(dx-dy*.7)*size),
                          (u+(dy-dx*.7)*size, v-(dx+dy*.7)*size))
        f.when = ""
        w, h = (32, 36) if dx else (84, 28)
        yield f"key {code} {f.box(x+dx*29-w/2,y+dy*31-h/2,w,h)} cover {f.box(u-12,v-12,24,24)} travel 0"


def face(wide=False):
    f = G.Face(SCALE)
    width, height = (n // SCALE for n in (LANDSCAPE if wide else UPRIGHT))
    compact = (720, 340) if wide else (366, 682)
    move = {"plate": (-width, 0), "screen": (-31, -111), "keys": (-31, -129)}
    # The pad and the first three rows stay by the LCD. Only the row
    # origins change on the right, so each key has one set of legends.
    right = (75, 141, 215, 285, 355, 425)
    if wide:
        for i, y in enumerate((36, 89, 146, 201, 256, 311)):
            move[f"row{i}"] = (-41, y - right[i])
    crop, moves = G.compact_view(compact, SCALE, move, ["case"])
    head = ["face 1", "# HP SmartCalc 300s", f"size {width*SCALE} {height*SCALE}",
            "aspect free", "background #00000000", crop]
    head += [f'font {style.lower()} "PrimeJost-{style}.ttf"' for style in ("Regular", "Medium", "Bold")]
    head.extend(["compact-group screen", f"display {f.box(55,130,320,128)} {PAPER} {INK}",
                 "matrix 480 192", "compact-group keys"])
    f.group("case")
    if wide:
        f.place = G.sliced(((48, 48), (WIDTH-48, width-48)), ((60, 60), (HEIGHT-66, height-66)))
    housing(f, HEIGHT)
    f.place = None
    header(f)
    f.group("plate")
    f.fill(width, 0, *compact, "#00276c")
    f.group("screen")
    f.shade(53, 127, 324, 134, "#08183c", "#1976bc", 7)
    f.shade(54, 128, 322, 131, "#071429", "#252f39", 6)
    f.fill(55, 130, 320, 128, PAPER, 5)
    f.group("keys")
    ys = (322, 375, 428, 481, 534, 594, 652, 709, 767)
    for i, row in enumerate(ROWS):
        if wide and i >= 3:
            f.place = G.moved(364, right[i-3] - ys[i])
            f.group(f"row{i-3}", head)
            f.group(f"row{i-3}")
        number = len(row) == 5
        for j, primary in enumerate(row):
            x = 71+71*j if number else 68.5+58.65*j
            w, h = (56, 40) if number else (46, 31)
            head.append(key(f, sum(map(len, ROWS[:i]))+j, x, ys[i], w, h, primary))
    if wide:
        f.place = None
        f.group("keys", head)
        f.group("keys")
    head.extend(pad(f))
    return G.joined("\n".join(head + f.lines + moves) + "\n")


if __name__ == "__main__":
    dest = HERE.parent / "faces"
    dest.mkdir(exist_ok=True)
    (dest / "300s.face").write_text(face(), encoding="utf-8", newline="\n")
