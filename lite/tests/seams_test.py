#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""No sign on a faceplate shows the pieces it is made of.

    python3 lite/tests/seams_test.py [--faces FILE.face ...] [--shots DIR]

Two pieces of one color that only touch leave a line between them: the pixels along it are covered in part by the
one and in part by the other, and what is under them shows through. This takes the small shapes that touch others of
their color out of every face, with the keys up and down, draws them alone, white on black, at five sizes from a phone's
to a large window's, and looks for pixels that lie inside a sign and are not white. What lies inside is read from the
same drawing at several times the size: a pixel of it that is more than half covered counts, also on a line between two
pieces, and the sign's edge has to be further away than its neighbors. Needs a C compiler.
"""
import argparse
import collections
import concurrent.futures
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
WIDTHS = (300, 390, 540, 760, 1100)      # of the upright face; a landscape one is as much wider as it is
SMALL = .16                              # of the face's width: a sign's pieces are no larger
LARGEST = 8000                           # a drawing's longer side: the painter goes little further
FULL = 242                               # of 255: a pixel inside a sign has at least this much of its color
failed = []


def numbers(words):
    return [float(word) for word in words]


class Piece:
    """One shape of a face: its line without the key's state, its color, and the box round it."""

    def __init__(self, line, state):
        words = line.split()
        self.kind, self.state, self.more, self.words = words[0], state, [], words
        if self.kind == "path":
            self.color, self.at = words[1], 1
            self.points = self.read(words[2:])
        elif self.kind == "line":
            self.color, self.at = words[6], 6
            x0, y0, x1, y1, width = numbers(words[1:6])
            pad = width / 2
            self.points = [(min(x0, x1) - pad, min(y0, y1) - pad), (max(x0, x1) + pad, max(y0, y1) + pad)]
        else:
            self.at = words.index("fill") + 1 if "fill" in words else 0
            self.color = words[self.at] if self.at and "gradient" not in words else ""
            x, y, w, h = numbers(words[1:5])
            self.points = [(x, y), (x + w, y + h)]
        if "texture" in words:
            self.color = ""

    @staticmethod
    def read(words):
        words = words[words.index("M"):] if "M" in words else words
        values = [float(word) for word in words if word not in "MLQC"]
        return list(zip(values[::2], values[1::2]))

    def add(self, line):
        self.more.append(line)
        self.points += self.read(line.split()[1:])

    def box(self):
        xs, ys = zip(*self.points)
        return min(xs), min(ys), max(xs), max(ys)

    def lines(self):
        words = list(self.words)
        words[self.at] = "#ffffff"
        return [" ".join(words), *self.more]


def touches(a, b, room=1.):
    return a[0] <= b[2] + room and b[0] <= a[2] + room and a[1] <= b[3] + room and b[1] <= a[3] + room


def signs(face, state):
    """The signs of several pieces that a face shows with its keys up (0) or down (1): lists of pieces."""
    pieces, last = [], None
    width = 0
    text = face.read_text(encoding="utf-8").splitlines()
    middles = collections.Counter(line.split(" uniform ")[1].split(" M ")[0] for line in text if " uniform " in line)
    for line in text:
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        if words[0] == "size":
            width = min(numbers(words[1:3]))
        own = 0
        if words[:2] == ["when", "key"]:
            own, line, words = int(words[3]), line.split(None, 4)[4], words[4:]
            if own != state:
                last = None
                continue
        if words[0] == "cap":               # part of a key that moves: it is looked at where it rests
            if state:
                last = None
                continue
            line, words = line.split(None, 2)[2], words[2:]
        if words[0] == "path+":
            if last:
                last.add(line)
        elif words[0] in ("path", "line", "rect", "ellipse"):
            if " uniform " in line and middles[line.split(" uniform ")[1].split(" M ")[0]] > 60:
                last = None             # one of the many shaded slices of a round pad, no sign
                continue
            last = Piece(line, own)
            pieces.append(last)
        else:
            last = None
    pieces = [piece for piece in pieces if max(piece.box()[2] - piece.box()[0], piece.box()[3] - piece.box()[1]) < SMALL * width]
    groups = []                         # of places in pieces
    for at, piece in enumerate(pieces):
        if len(piece.color) != 7:
            continue

        def belongs(other):
            """the two touch, and nothing of another color lies between them that touches both, as in a shaded rim"""
            return pieces[other].color == piece.color and touches(piece.box(), pieces[other].box()) and not any(
                between.color != piece.color and touches(between.box(), piece.box()) and touches(between.box(), pieces[other].box())
                for between in pieces[other + 1:at])
        near = [group for group in groups if any(belongs(other) for other in group)]
        groups = [group for group in groups if group not in near] + [sum(near, []) + [at]]
    return [[pieces[at] for at in group] for group in groups if len(group) > 1]


def around(group):
    boxes = [piece.box() for piece in group]
    return min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)


def sheets(groups):
    """The signs in as few drawings as keep each apart from the others."""
    out = []
    for group in groups:
        for sheet in out:
            if not any(touches(around(group), around(other), 12) for other in sheet):
                sheet.append(group)
                break
        else:
            out.append([group])
    return out


def draw(renderer, face, width, height, work):
    """the drawing's brightness: height x width"""
    out = work / "out.pam"
    subprocess.run([renderer, face, str(width), str(height), out], check=True)
    head, _, rest = out.read_bytes().partition(b"ENDHDR\n")
    return np.frombuffer(rest, np.uint8).reshape(height, width, 4)[:, :, 0]


def well_inside(picture, times):
    """which pixels of the drawing at 1/times of this size lie inside a shape, away from its edge"""
    solid = picture > 127
    for axis in (0, 1):
        solid = solid & np.roll(solid, 1, axis) & np.roll(solid, -1, axis)
    height, width = picture.shape
    return solid.reshape(height // times, times, width // times, times).all(axis=(1, 3))


def look(renderer, face, work, shots):
    found = {}
    text = face.read_text(encoding="utf-8").splitlines()
    across, down = numbers(next(line for line in text if line.startswith("size ")).split()[1:3])
    head = ["face 1", f"size {across:g} {down:g}", "aspect free", "display 0 0 100 40 #000000 #000000", "matrix 100 40",
            *(f'font {name} "PrimeJost-Regular.ttf"' for name in ("regular", "medium", "bold")),
            f"key 0 {across / 2:g} 0 {across / 8:g} 40", f"rect 0 0 {across:g} {down:g} fill #000000"]
    count = 0
    for state in (0, 1):
        for sheet in sheets(signs(face, state)):
            count += len(sheet)
            alone = work / "alone.face"
            alone.write_text("\n".join([*head, *(line for group in sheet for piece in group for line in piece.lines())]) + "\n")
            for wide in WIDTHS:
                width = round(wide * max(1, across / down))
                height = round(width * down / across)
                picture = draw(renderer, alone, width, height, work)
                times = min(4, LARGEST // max(width, height))
                seams = well_inside(draw(renderer, alone, width * times, height * times, work), times) & (picture < FULL)
                for group in sheet if seams.any() else ():
                    x0, y0, x1, y1 = (int(v * width / across) for v in around(group))
                    part = np.s_[max(0, y0 - 1):y1 + 2, max(0, x0 - 1):x1 + 2]
                    if not seams[part].any():
                        continue
                    name = " + ".join(piece.kind for piece in group) + f" {group[0].color} at {around(group)[0]:.0f} {around(group)[1]:.0f}, key {'down' if state else 'up'}"
                    found.setdefault(name, []).append((wide, int(seams[part].sum()), picture[part][seams[part]].min() / 255))
                    if shots:
                        shots.mkdir(parents=True, exist_ok=True)
                        cut = Image.fromarray(picture[max(0, y0 - 3):y1 + 4, max(0, x0 - 3):x1 + 4])
                        cut.resize((cut.width * 8, cut.height * 8), 0).save(shots / f"{face.stem}-{x0}-{y0}-{state}-{wide}.png")
    lines = [f"{'FAIL' if found else 'ok  '}  {face.name}: {count} signs of several pieces, each without a line between them"]
    for name, places in sorted(found.items()):
        lines.append(f"        {name}: " + "; ".join(f"{wide} px wide: {pixels} pixels, down to {least:.2f}" for wide, pixels, least in places))
    return not found, "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--faces", nargs="*", type=Path)
    parser.add_argument("--shots", type=Path)
    arguments = parser.parse_args()
    compiler = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
    if not compiler:
        print("NOT TESTED: there is no C compiler")
        sys.exit(77)
    faces = arguments.faces or sorted(ROOT.glob("*/faces/*.face"))
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        subprocess.run([compiler, "-O2", "-DNP_FACE_EMBED", "-DNP_LITE_CORE", "-I", ROOT / "lite/face", "-o", work / "render",
                        ROOT / "prime/faces/tools/render.c", ROOT / "lite/face/face.c", ROOT / "lite/face/face_raster.c",
                        "-lm", "-lpthread"], check=True)
        def one(face):
            own = work / face.stem
            own.mkdir()
            fonts = face.parent if (face.parent / "PrimeJost-Regular.ttf").exists() else ROOT / "hp30b/faces"
            for file in (face, *fonts.glob("*.ttf")):       # (the 10bII+ and the 33s have the 30b's fonts)
                shutil.copy(file, own)
            return look(work / "render", own / face.name, own, arguments.shots)
        with concurrent.futures.ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
            for good, said in pool.map(one, faces):
                print(said, flush=True)
                if not good:
                    failed.append(said)
    print(f"\n{len(failed)} failed" if failed else "\nall passed")
    sys.exit(bool(failed))


if __name__ == "__main__":
    main()
