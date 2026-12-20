# SPDX-License-Identifier: GPL-2.0-or-later
"""Jost (the variable font Jost[wght].ttf) instanced at a weight, with the shapes the calculator's
lettering has: the single-story a, a u without a spur, a 1 with a level flag, and flat tips where
Jost's run out to points (A M N V W v w and the left of the 4), and shorter tails on 6 and 9."""
import io
from functools import lru_cache

from fontTools.pens.areaPen import AreaPen
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.recordingPen import RecordingPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

SOURCE = None          # set by the caller: path of Jost[wght].ttf


@lru_cache(maxsize=None)
def instance(weight):
    font = TTFont(SOURCE, recalcTimestamp=False)      # the same bytes on every run
    font = instancer.instantiateVariableFont(font, {'wght': weight})
    for table in font['cmap'].tables:
        if table.isUnicode() and ord('a') in table.cmap:
            table.cmap[ord('a')] = 'a.alt'       # the single-story a
    plain_u(font)
    calculator_shapes(font)
    buf = io.BytesIO()
    font.save(buf)
    return TTFont(io.BytesIO(buf.getvalue()), recalcTimestamp=False)


def plain_u(font):
    """make the u a plain bowl between two stems, as the calculator prints it: Jost's own curved
    left half and its mirror image, so the strokes and the advance stay as they were"""
    pen = RecordingPen()
    font.getGlyphSet()['u'].draw(pen)
    ops = pen.value
    assert [op for op, _ in ops] == ['moveTo', 'lineTo', 'lineTo', 'lineTo', 'qCurveTo', 'qCurveTo',
                                     'lineTo', 'lineTo', 'lineTo', 'lineTo', 'lineTo', 'qCurveTo',
                                     'qCurveTo', 'closePath'], 'Jost\'s u has another shape'
    p0, p1, p2, p3 = (ops[i][1][0] for i in range(4))
    c1, c2, low = ops[4][1]                       # the outside of the bowl
    bottom = ops[11][1][-1]                       # the inside's lowest point
    d1, d2, _ = ops[12][1]
    left, right = p2[0], ops[7][1][0][0]
    middle = (left + right) / 2

    def over(q):
        return (left + right - q[0], q[1])
    c2 = (c2[0] + middle - low[0], c2[1])
    d1 = (d1[0] + middle - bottom[0], d1[1])
    out = TTGlyphPen(None)
    out.moveTo(p0)
    out.lineTo(p1)
    out.lineTo(p2)
    out.lineTo(p3)
    out.qCurveTo(c1, c2, (middle, low[1]))
    out.qCurveTo(over(c2), over(c1), over(p3))
    out.lineTo(over(p2))
    out.lineTo(over(p1))
    out.lineTo(over(p0))
    out.qCurveTo(over(d2), over(d1), (middle, bottom[1]))
    out.qCurveTo(d1, d2, p0)
    out.closePath()
    glyph = out.glyph()
    glyph.coordinates.toInt()
    font['glyf']['u'] = glyph
    glyph.recalcBounds(font['glyf'])
    font['hmtx']['u'] = (font['hmtx']['u'][0], glyph.xMin)


def outline(font, ch):
    """the glyph's name and its contours' points; these glyphs are all straight lines"""
    name = font.getBestCmap()[ord(ch)]
    pen = RecordingPen()
    font.getGlyphSet()[name].draw(pen)
    contours = []
    for op, args in pen.value:
        assert op in ('moveTo', 'lineTo', 'closePath'), 'Jost\'s %s has another shape' % ch
        if op == 'moveTo':
            contours.append([args[0]])
        elif op == 'lineTo':
            contours[-1].append(args[0])
    return name, contours


def redraw(font, name, contours):
    """put new contours in a glyph, at the same advance"""
    pen = TTGlyphPen(None)
    for points in contours:
        pen.moveTo(points[0])
        for p in points[1:]:
            pen.lineTo(p)
        pen.closePath()
    glyph = pen.glyph()
    glyph.coordinates.toInt()
    font['glyf'][name] = glyph
    glyph.recalcBounds(font['glyf'])
    font['hmtx'][name] = (font['hmtx'][name][0], glyph.xMin)


def shorter_tail(font, ch, share):
    """bring the free end of the 6's or the 9's tail in by a share of the glyph's width. The tail's
    outer edge is a straight line from the bowl to the end; its point next to the bowl stays on it."""
    name = font.getBestCmap()[ord(ch)]
    pen = RecordingPen()
    font.getGlyphSet()[name].draw(pen)
    ops = [(op, list(args)) for op, args in pen.value]
    points = [p for _, args in ops for p in args]
    d = share * (max(x for x, _ in points) - min(x for x, _ in points))
    end = 700 if ch == '6' else 0
    ends = [(i, j) for i, (_, args) in enumerate(ops) for j, p in enumerate(args) if abs(p[1] - end) <= 4]
    assert len(ends) == 2, 'Jost\'s %s has another shape' % ch
    # both outlines start at the outer corner of the end and run to the bowl
    start = [i for i, (op, _) in enumerate(ops) if op == 'moveTo'][1]     # after the hole
    assert [op for op, _ in ops[start + 1:start + 3]] == ['lineTo', 'qCurveTo']
    edge, bend = ops[start + 1][1], ops[start + 2][1][0]
    for i, j in ends:
        x, y = ops[i][1][j]
        ops[i][1][j] = (x - d if ch == '6' else x + d, y)
    tip, knee_y = ops[start][1][0], edge[0][1]
    edge[0] = (bend[0] + (knee_y - bend[1]) * (tip[0] - bend[0]) / (tip[1] - bend[1]), knee_y)
    pen = TTGlyphPen(None)
    for op, args in ops:
        getattr(pen, op)(*args)
    glyph = pen.glyph()
    glyph.coordinates.toInt()
    font['glyf'][name] = glyph
    glyph.recalcBounds(font['glyf'])
    font['hmtx'][name] = (font['hmtx'][name][0], glyph.xMin)


def calculator_shapes(font):
    cap, small = 700, 460

    shorter_tail(font, '6', 0.12)
    shorter_tail(font, '9', 0.12)

    def at_height(contours, y):
        return sorted(p[0] for c in contours for p in c if p[1] == y)

    # 1: the stem and a level flag with a square end
    name, contours = outline(font, '1')
    x0, x1 = at_height(contours, 0)
    reach = min(x1 - x0, 100)                     # the flag's length and its thickness
    redraw(font, name, [[(x0 - reach, cap - reach), (x0, cap - reach), (x0, 0), (x1, 0), (x1, cap),
                         (x0 - reach, cap)]])

    # 4: the left corner cut upright
    name, contours = outline(font, '4')
    points = contours[0]
    left, low = min(points)
    bar = min(y for x, y in points if x == max(p[0] for p in points) and y > low) - low
    redraw(font, name, [points + [(left, low + 0.65 * bar)]])

    # V and v: two strokes of horizontal width 'stroke', cut level at the bottom
    for ch, high in (('V', cap), ('v', small)):
        name, contours = outline(font, ch)
        x0, x1, _, x3 = at_height(contours, high)
        stroke, middle = x1 - x0, (x0 + x3) / 2
        flat = 0.75 * stroke
        slope = (middle - flat / 2 - x0) / high
        inner = high - (middle - x0 - stroke) / slope
        redraw(font, name, [[(x0, high), (middle - flat / 2, 0), (middle + flat / 2, 0), (x3, high),
                             (x3 - stroke, high), (middle, inner), (x0 + stroke, high)]])

    # A: the same upside down, with its bar
    name, contours = outline(font, 'A')
    bar_low, bar_high = sorted({p[1] for p in contours[0]})
    x0, x1, _, x3 = at_height(contours, 0)
    stroke, middle = x1 - x0, (x0 + x3) / 2
    flat = 0.75 * stroke
    slope = (middle - flat / 2 - x0) / cap

    def inside(y):
        return x0 + stroke + y * slope
    apex = (middle - x0 - stroke) / slope
    redraw(font, name, [
        [(inside(bar_low), bar_low), (2 * middle - inside(bar_low), bar_low),
         (2 * middle - inside(bar_high), bar_high), (inside(bar_high), bar_high)],
        [(middle, apex), (x3 - stroke, 0), (x3, 0), (middle + flat / 2, cap),
         (middle - flat / 2, cap), (x0, 0), (x0 + stroke, 0)]])

    # W and w: four strokes, flat at both bottoms and in the middle
    for ch, high in (('W', cap), ('w', small)):
        name, contours = outline(font, ch)
        x0, x1, _, x5 = at_height(contours, high)
        stroke, middle = x1 - x0, (x0 + x5) / 2
        flat = 0.75 * stroke
        slope = (middle - x0 - 1.5 * flat + stroke) / (2 * high)
        tip = x0 + high * slope + flat / 2        # the middle of the left bottom
        low = (x0 + 2 * stroke + high * slope - tip - flat / 2) / (2 * slope)
        bend = x0 + stroke + (high - low) * slope
        under = (middle - tip - flat / 2) / slope

        def over(x):
            return 2 * middle - x
        redraw(font, name, [[
            (over(bend), low), (middle + flat / 2, high), (middle - flat / 2, high), (bend, low),
            (x0 + stroke, high), (x0, high), (tip - flat / 2, 0), (tip + flat / 2, 0),
            (middle, under), (over(tip + flat / 2), 0), (over(tip - flat / 2), 0), (x5, high),
            (x5 - stroke, high)]])

    # M: level tips, and the middle down to the baseline
    name, contours = outline(font, 'M')
    p = contours[0]
    xa, xb, _, far = at_height(contours, 0)
    middle = (xa + far) / 2
    top, peak = p[7]                              # the left tip, and under the left diagonal
    under_x, under_y = p[0]
    outer = xa + (top - xa) * cap / peak
    lean = (under_x - xb) / under_y               # of the leg's inside

    def upper(y):
        return top + (peak - y) * (p[6][0] - top) / (peak - p[6][1])

    def lower(y):
        return under_x + (under_y - y) * (p[1][0] - under_x) / (under_y - p[1][1])
    stroke = upper(300) - lower(300)
    flat = 0.7 * (xb - xa)
    slope = (middle - flat / 2 + stroke - outer - flat) / cap
    apex = (stroke - flat / 2) / slope
    meet = (middle - flat / 2 - xb) / (lean + slope)
    join = (xb + lean * meet, meet)

    def over(q):
        return (2 * middle - q[0], q[1])
    redraw(font, name, [[
        join, (middle - flat / 2, 0), (middle + flat / 2, 0), over(join), over((xb, 0)),
        over((xa, 0)), over((outer, cap)), over((outer + flat, cap)), (middle, apex),
        (outer + flat, cap), (outer, cap), (xa, 0), (xb, 0)]])

    # N: the top left and bottom right corners level, as wide as the stems
    name, contours = outline(font, 'N')
    p = contours[0]
    left, inner_left, inner_right, right = sorted({q[0] for q in p})
    corner, high_y = p[2]
    rise = (p[1][0] - corner) / (high_y - p[1][1])        # the diagonal's, across per unit down
    stroke = (corner + high_y * rise) - (p[5][0] + p[5][1] * rise)
    flat = inner_left - left
    slope = (right - left - 2 * flat + stroke) / cap
    redraw(font, name, [[
        (inner_right, cap), (inner_right, (right - flat + stroke - inner_right) / slope),
        (left + flat, cap), (left, cap), (left, 0), (inner_left, 0),
        (inner_left, (right - flat - inner_left) / slope), (right - flat, 0), (right, 0), (right, cap)]])


def extent(weight, text):
    """(x0, y0, x1, y1, area) of the text's ink in font units, pen origin at 0, no kerning."""
    font = instance(weight)
    glyphs, cmap, hmtx = font.getGlyphSet(), font.getBestCmap(), font['hmtx']
    x = area = 0
    box = [1e9, 1e9, -1e9, -1e9]
    for ch in text:
        name = cmap[ord(ch)]
        pen = BoundsPen(glyphs)
        glyphs[name].draw(pen)
        if pen.bounds:
            a, b, c, d = pen.bounds
            box = [min(box[0], x + a), min(box[1], b), max(box[2], x + c), max(box[3], d)]
            ap = AreaPen(glyphs)
            glyphs[name].draw(ap)
            area += abs(ap.value)
        x += hmtx[name][0]
    return (*box, area)
