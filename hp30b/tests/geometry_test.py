#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The 30b's and the 20b's faces share one geometry: the same case, the same display, the same keys.

    python3 hp30b/tests/geometry_test.py [--overlay OUT.png]

Reads faces/30b.face and faces/20b.face (and 30b-overlay.face, and the three in landscape) and checks that, apart from colours,
textures and shading, the outlines are identical: the case's outer, inner and front shapes, the window's
rectangles, the display, and for every key its hit box, its cover, its press travel and its cap; and that
the files are what tools/gen_face.py writes. With --overlay
it draws both faces' outlines in two colours, one over the other, to a PNG (needs Pillow).
"""
import argparse
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FACES = HERE.parent / "faces"
sys.path.insert(0, str(HERE.parent / "tools"))
import gen_face as G  # noqa: E402


def read(name):
    return (FACES / name).read_text(encoding="utf-8").splitlines()


def box(words):
    """x y w h and the radius (0 for none) of a rect's words, as numbers"""
    radius = float(words[words.index("radius") + 1]) if "radius" in words[:8] else 0
    return tuple(map(float, words[:4])) + (radius,)


def outlines(lines):
    """The geometry of a face: its size, display, keys' boxes, key caps (state 0) and the plain rects."""
    out = dict(size=None, display=None, keys={}, caps={}, rects=set())
    for line in lines:
        words = line.split()
        if not words:
            continue
        if words[0] == "size":
            out["size"] = tuple(words[1:3])
        elif words[0] == "display":
            out["display"] = tuple(words[1:5])
        elif words[0] == "key":
            out["keys"][words[1]] = tuple(words[2:])
        elif words[:2] == ["when", "key"] and words[3] == "0" and words[4] == "rect" and words[2] not in out["caps"]:
            out["caps"][words[2]] = box(words[5:])            # x y w h radius: the cap
        elif words[0] == "rect":
            out["rects"].add(box(words[1:]))
    return out


def check(names, cases=True):
    faces = {name: outlines(read(name)) for name in names}
    first = faces[names[0]]
    problems = []
    scale = G.SCALE
    for name, face in faces.items():
        if face["size"] != first["size"]:
            problems.append("%s: size %s, not %s" % (name, face["size"], first["size"]))
        if face["display"] != first["display"]:
            problems.append("%s: display %s, not %s" % (name, face["display"], first["display"]))
        if face["keys"] != first["keys"]:
            problems.append("%s: key boxes differ from %s's" % (name, names[0]))
        if face["caps"] != first["caps"]:
            problems.append("%s: key caps differ from %s's" % (name, names[0]))
        for sheet in ("outer", "inner", "front") if cases else ():      # the landscape's case is stretched
            x, y, w, h, top, bottom = G.CASE[sheet]
            # a sheet is one or two rects whose union is the shape: its left, right, top and bottom edges
            rects = [r for r in face["rects"] if abs(r[0] - x * scale) < .02 and abs(r[2] - w * scale) < .02]
            tops = min((r[1] for r in rects), default=None)
            bottoms = max((r[1] + r[3] for r in rects), default=None)
            if tops is None or abs(tops - y * scale) > .02 or abs(bottoms - (y + h) * scale) > .02:
                problems.append("%s: the case's %s sheet is not %s" % (name, sheet, (x, y, w, h)))
            radii = {r[4] for r in rects}
            if not {top * scale, bottom * scale} <= radii:
                problems.append("%s: the case's %s sheet has radii %s, not %s" % (name, sheet, sorted(radii), (top, bottom)))
    return faces, problems


def reflection(name):
    """The 20b's reflection ends with the plate it lies on, at the side, and above the foot of the shade that dims it:
    past either, a line of it shows."""
    problems, front, sheets = [], None, []
    for line in read(name):
        words = line.split()
        if words[:1] == ["rect"] and words[-3:] == ["gradient", "#111215", "#121316"]:
            front, sheets = tuple(map(float, words[1:5])), []
        elif words[:1] == ["path"] and words[1].startswith("#8a8ca4"):
            sheets.append((float(words[3]), float(words[-1])))
        elif words[-3:] == ["gradient", "#12131600", "#121316ff"]:
            side, foot = max(x for x, _ in sheets), max(y for _, y in sheets)
            if side > front[0] + front[2] + .01:
                problems.append("%s: the reflection ends at x %s, the plate at %s" % (name, side, front[0] + front[2]))
            if float(words[2]) + float(words[4]) < foot + .5:
                problems.append("%s: the reflection ends at y %s, its shade at %s" % (name, foot, float(words[2]) + float(words[4])))
            sheets = []
    return problems


def overlay(faces, path):
    """Both faces' outlines on one picture, each as a fraction of its own size: the 30b's thick and red, the 20b's
    thin and blue (the overlay's, thin and green). Where they match, only the thin line shows, on the thick one."""
    from PIL import Image, ImageDraw
    width = 700
    first = next(iter(faces.values()))
    height = round(width * float(first["size"][1]) / float(first["size"][0]))
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    for (name, face), colour, line in zip(faces.items(), ((230, 30, 30), (30, 90, 230), (20, 160, 60)), (5, 1, 1)):
        fx, fy = width / float(face["size"][0]), height / float(face["size"][1])
        shapes = [r for r in face["rects"] if r[2] > 400 and r[3] > 40]       # the case's sheets and the window's
        shapes += list(face["caps"].values())
        shapes += [box(c[:4]) for c in face["keys"].values()] + [box(c[5:9]) for c in face["keys"].values()]
        shapes.append(box(face["display"][:4]))
        for x, y, w, h, radius in shapes:
            draw.rounded_rectangle((x * fx, y * fy, (x + w) * fx, (y + h) * fy), radius=radius * fx, outline=colour, width=line)
    image.save(path)


def main():
    global FACES
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--overlay", type=Path)
    parser.add_argument("--faces", type=Path, default=FACES, help="another folder of faces (to see what they did before)")
    arguments = parser.parse_args()
    FACES = arguments.faces
    faces, problems = check(["30b.face", "20b.face", "30b-overlay.face"])
    problems += check(["30b-wide.face", "20b-wide.face", "30b-overlay-wide.face"], cases=False)[1]
    problems += reflection("20b.face") + reflection("20b-wide.face")
    for name, model, stickers in (("30b", "30b", False), ("30b-overlay", "30b", True), ("20b", "20b", False)):
        for end, layout in (("", "tall"), ("-wide", "wide")):
            if (FACES / f"{name}{end}.face").read_text(encoding="utf-8") != G.face(model, stickers, layout):
                problems.append(f"{name}{end}.face is not the generator's output")
    for problem in problems:
        print("FAIL", problem)
    if arguments.overlay:
        overlay(faces, arguments.overlay)
    if problems:
        sys.exit(1)
    print("the 30b's, the 30b overlay's and the 20b's faces have the same case, display and keys")


if __name__ == "__main__":
    main()
