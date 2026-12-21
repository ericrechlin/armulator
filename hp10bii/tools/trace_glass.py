#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Trace the outlines of the 10bII+'s glass from a picture of it with every segment lit.

    python3 -I hp10bii/tools/trace_glass.py PICTURE.png hp10bii/page/glass.js [--evidence DIR]

PICTURE.png is the 1400 by 373 picture of the glass with all of its segments on (HP's virtual calculator
has one; it is not part of this repository). Every dark piece of it is one segment, comma, letter or
mark. The tool finds each piece's outline at sub-pixel precision (the level half way between ink and
paper in the picture's grey values), reduces it to a polygon that stays within TOLERANCE picture pixels
of the outline, and writes the polygons as paths in the picture's own pixel units. No pixel of the
picture is kept: the result is vector data, which the page fills where the firmware lights a segment.

--evidence DIR also draws our polygons over the picture at four times its size (difference, outlines)
and prints how far our outlines are from the picture's: the largest distance, in picture pixels, between
an outline of ours and the nearest outline of the picture's, and the other way round, for each digit
cell, each comma and each indicator.

Needs numpy, scipy, Pillow and contourpy.
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from contourpy import contour_generator
from scipy import ndimage

TOLERANCE = .3          # picture pixels
CELL_X0, PITCH = 88.0, 109.45   # the first digit cell's left edge, and the distance from one cell to the next
INK_LIMIT = 88          # grey values below it are ink when finding the pieces

# words and marks, by the box (x from, x to, y from, y to) that holds their pieces: the glass's own names
# for what the firmware lights, COM line and bit (hp10bii/data/indicators.tsv)
WORDS = {
    "3,7": [(24, 472, 8, 116), (89, 260, 7, 44)],            # AMORT: its frame and its title
    "3,4": [(49, 123, 67, 102)], "3,11": [(149, 244, 67, 102)], "3,10": [(273, 346, 67, 102)], "3,8": [(373, 452, 67, 102)],
    "3,13": [(490, 667, 8, 116), (519, 640, 7, 44)],         # CFLO
    "3,16": [(522, 575, 67, 102)], "3,14": [(606, 637, 67, 102)],
    "stat-frame": [(685, 852, 8, 116), (716, 822, 7, 44)],   # the frame of X and Y with its title
    "3,19": [(721, 754, 67, 102)], "3,24": [(788, 817, 67, 102)],
    "3,27": [(870, 1391, 8, 116), (930, 1082, 7, 44)],       # ERROR
    "3,25": [(896, 987, 67, 102)], "3,33": [(1010, 1108, 67, 102)], "3,31": [(1126, 1224, 67, 102)], "3,30": [(1244, 1365, 67, 102)],
    "battery": [(1278, 1370, 24, 56)],
    "0,0": [(43, 93, 322, 362)], "0,1": [(141, 191, 322, 362)],
    "0,5": [(242, 316, 328, 363)], "0,9": [(368, 459, 328, 363)], "0,12": [(499, 578, 328, 363)], "0,15": [(642, 747, 328, 363)],
    "0,18": [(799, 866, 328, 363)], "0,22": [(917, 1006, 328, 363)], "0,26": [(1062, 1177, 328, 363)], "0,29": [(1234, 1365, 328, 363)],
}


def pieces(picture):
    """Every dark piece of the picture: its label image, its grey-value field and its bounding box."""
    grey = np.asarray(picture.convert("L"), dtype=float)
    paper = np.median(grey[grey > 100])
    ink = np.clip((paper - grey) / paper, 0, 1)         # 0 paper, 1 ink
    labels, count = ndimage.label(grey < INK_LIMIT)
    boxes = ndimage.find_objects(labels)
    return grey, ink, labels, [(i + 1, boxes[i]) for i in range(count)]


def outline(ink, labels, number):
    """The closed outlines of one piece, in picture pixels, as lists of (x, y)."""
    field = np.where((labels == number) | (labels == 0), ink, 0.0)
    field = np.pad(field, 1)
    lines = contour_generator(z=field).lines(.5)
    loops = []
    for line in lines:
        points = np.asarray(line) - 1 + .5                # contourpy's grid starts at the padded corner; pixel centres are half way
        points = points[:-1] if np.allclose(points[0], points[-1]) else points
        x, y = points[:, 0], points[:, 1]
        if abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))) / 2 < 3:   # a speck where a grey value is exactly half
            continue
        loops.append(simplify(points))
    return loops


def simplify(points):
    """Douglas-Peucker on a closed outline: split it at its two far corners, simplify both halves."""
    n = len(points)
    if n < 4:
        return points
    far = int(np.argmax(np.hypot(*(points - points[0]).T)))
    first = dp(points[:far + 1])
    second = dp(np.vstack([points[far:], points[:1]]))
    return np.vstack([first[:-1], second[:-1]])


def dp(points):
    if len(points) < 3:
        return points
    a, b = points[0], points[-1]
    d = b - a
    length = np.hypot(*d)
    if length == 0:
        distance = np.hypot(*(points - a).T)
    else:
        distance = np.abs(d[0] * (points[:, 1] - a[1]) - d[1] * (points[:, 0] - a[0])) / length
    i = int(np.argmax(distance))
    if distance[i] <= TOLERANCE:
        return np.vstack([a, b])
    left, right = dp(points[:i + 1]), dp(points[i:])
    return np.vstack([left[:-1], right])


def path(loops):
    """SVG path data for outlines, to be filled with the even-odd rule."""
    def number(v):
        text = f"{v:.2f}".rstrip("0").rstrip(".")
        return text if text != "-0" else "0"
    parts = []
    for loop in loops:
        parts.append("M" + "L".join(f"{number(x)} {number(y)}" for x, y in loop) + "Z")
    return "".join(parts)


def classify(boxes):
    """Name each piece: the sign, a digit cell's segments, its point and comma tail, or a word's piece."""
    named = {"sign": [], "cells": [dict() for _ in range(12)], "words": {key: [] for key in WORDS}}
    leftover = []
    for number, (ys, xs) in boxes:
        x0, x1, y0, y1 = xs.start, xs.stop, ys.start, ys.stop
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        if y0 > 120 and y1 < 316 and x1 - x0 > 50 and x1 < 80 and 205 < y0 < 215:
            named["sign"].append(number)
            continue
        cell = int((cx - CELL_X0 + 12) // PITCH)
        if 120 < cy < 316 and 0 <= cell < 12 and x0 > 80:
            left = cx < CELL_X0 + cell * PITCH + 40
            wide, tall = x1 - x0 > 50, y1 - y0 > 60
            if wide:
                name = "a" if cy < 160 else "g" if cy < 230 else "d"
            elif tall:
                name = ("f" if left else "b") if cy < 215 else ("e" if left else "c")
            else:
                name = "dp" if y0 < 280 else "comma"
            if name in named["cells"][cell]:
                raise SystemExit(f"two pieces for {name} of cell {cell + 1}: {(x0, y0, x1, y1)}")
            named["cells"][cell][name] = number
            continue
        holders = [(bx1 - bx0) * (by1 - by0) for key, boxes_ in WORDS.items() for bx0, bx1, by0, by1 in boxes_
                   if bx0 <= x0 and x1 <= bx1 and by0 <= y0 and y1 <= by1]
        found = [key for key, boxes_ in WORDS.items() for bx0, bx1, by0, by1 in boxes_
                 if bx0 <= x0 and x1 <= bx1 and by0 <= y0 and y1 <= by1 and (bx1 - bx0) * (by1 - by0) == min(holders, default=0)]
        if found:
            named["words"][found[0]].append(number)       # the smallest window that holds it: letters before the frame round them
        else:
            leftover.append((x0, y0, x1, y1))
    if leftover or len(named["sign"]) != 1 or any(len(c) != 9 for c in named["cells"]):
        raise SystemExit(f"pieces left over or missing: {leftover}, sign {named['sign']}, cells {[sorted(c) for c in named['cells']]}")
    return named


def pole(ink, labels, number, box):
    """A point well inside a piece (the pixel farthest from its edge), for the page's tests."""
    ys, xs = box
    inside = labels[ys, xs] == number
    distance = ndimage.distance_transform_edt(np.pad(inside, 1))[1:-1, 1:-1]
    y, x = np.unravel_index(int(np.argmax(distance)), distance.shape)
    return [round(xs.start + x + .5, 1), round(ys.start + y + .5, 1)]


def build(picture):
    grey, ink, labels, boxes = pieces(picture)
    by_number = dict(boxes)
    named = classify(boxes)
    each = lambda numbers: [(number, outline(ink, labels, number)) for number in numbers]
    data = {"size": list(picture.size), "sign": None, "cells": [], "words": {}}
    pieces_out = []                                        # (group, name, loops) for the evidence
    (number,) = named["sign"]
    loops = outline(ink, labels, number)
    data["sign"] = {"d": path(loops), "at": pole(ink, labels, number, by_number[number])}
    pieces_out.append(("sign", "sign", loops))
    for n, cell in enumerate(named["cells"], 1):
        item = {}
        for name, number in cell.items():
            loops = outline(ink, labels, number)
            item[name] = {"d": path(loops), "at": pole(ink, labels, number, by_number[number])}
            pieces_out.append((f"cell {n}", name, loops))
        data["cells"].append(item)
    for key, numbers in named["words"].items():
        loops = []
        for number, one in each(numbers):
            loops += one
        data["words"][key] = {"d": path(loops)}
        pieces_out.append((f"indicator {key}", key, loops))
    return data, pieces_out, ink


def piece_mask(loops, scale, margin=2):
    """Coverage of one piece's outlines (even-odd) at `scale` times the picture: the mask and its top left corner, in big pixels."""
    points = np.vstack(loops) * scale
    x0, y0 = int(points[:, 0].min()) - margin, int(points[:, 1].min()) - margin
    width, height = int(points[:, 0].max()) + margin - x0 + 1, int(points[:, 1].max()) + margin - y0 + 1
    mask = np.zeros((height, width), dtype=bool)
    for loop in loops:
        one = Image.new("1", (width, height), 0)
        ImageDraw.Draw(one).polygon([(x * scale - x0, y * scale - y0) for x, y in loop], fill=1)
        mask ^= np.asarray(one, dtype=bool)
    return mask, x0, y0


def evidence(pieces_out, ink, picture, directory):
    scale = 4
    width, height = picture.size
    ours = np.zeros((height * scale, width * scale), dtype=bool)
    masks = []
    for group, name, loops in pieces_out:
        if not loops:
            raise SystemExit(f"no outline for {group} {name}")
        mask, x0, y0 = piece_mask(loops, scale)
        masks.append((mask, x0, y0))
        ours[y0:y0 + mask.shape[0], x0:x0 + mask.shape[1]] |= mask
    # the picture's ink at the same scale: bilinear, half way is the edge
    big = np.asarray(Image.fromarray((ink * 255).astype(np.uint8)).resize((width * scale, height * scale), Image.BILINEAR)) > 127
    out = np.full(big.shape + (3,), 255, dtype=np.uint8)
    out[big & ours] = (60, 60, 60)
    out[big & ~ours] = (220, 40, 40)                       # ink the picture has and we lack
    out[~big & ours] = (40, 90, 230)                       # ink we have and the picture lacks
    directory.mkdir(parents=True, exist_ok=True)
    Image.fromarray(out).save(directory / "difference.png")
    edge = lambda m: m ^ ndimage.binary_erosion(m)
    picture_edge = edge(big)
    to_picture = ndimage.distance_transform_edt(~picture_edge)
    to_ours = ndimage.distance_transform_edt(~edge(ours))
    report = {}
    for (group, name, loops), (mask, x0, y0) in zip(pieces_out, masks):
        e = edge(mask)
        window = (slice(y0, y0 + mask.shape[0]), slice(x0, x0 + mask.shape[1]))
        d1 = to_picture[window][e].max() / scale                  # every point of our outline to the picture's nearest outline
        inside = ndimage.binary_dilation(mask, iterations=2 * scale)   # the picture's outline within reach of this piece, to ours
        d2 = to_ours[window][picture_edge[window] & inside].max() / scale
        previous = report.get(group, (0, 0))
        report[group] = (max(previous[0], d1), max(previous[1], d2))
    worst = 0
    for key, (d1, d2) in report.items():
        worst = max(worst, d1, d2)
        print(f"  {key:<22} ours to picture {d1:5.2f} px   picture to ours {d2:5.2f} px", flush=True)
    print(f"largest deviation: {worst:.2f} picture pixels (the picture's own pixel is 1)", flush=True)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("picture", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--evidence", type=Path)
    arguments = parser.parse_args()
    picture = Image.open(arguments.picture)
    if picture.size != (1400, 373):
        sys.exit(f"{arguments.picture} is not the 1400 by 373 picture of the glass")
    data, pieces_out, ink = build(picture)
    text = json.dumps(data, separators=(",", ":"))
    arguments.output.write_text(
        "// Generated by tools/trace_glass.py from a picture of the glass: outlines only, in the picture's own\n"
        "// pixel units (1400 by 373). Edit the tool, not this file.\n"
        f"const GLASS = {text};\n", encoding="utf-8", newline="\n")
    print(f"{arguments.output}: {len(text):,} bytes, {sum(len(l) for _, _, loops in pieces_out for l in loops):,} points")
    if arguments.evidence:
        evidence(pieces_out, ink, picture, arguments.evidence)


if __name__ == "__main__":
    main()
