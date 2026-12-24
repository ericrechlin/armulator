#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The two parts of a landscape face are equally high, whole and in the Compact view, and the Prime's Compact view
has even gaps.

    python3 lite/tests/parts_test.py [--faces FACE ...]

A landscape face has the display's part on the left and the keys' part on the right. Drawn at several sizes, both have
to start in the same row of pixels and to end in the same one. In the Prime's Compact view the black part is as wide on
the right of the screen as on the left, and the keys are as far from the bottom edge as from the top and the sides.
Needs a C compiler.
"""
import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
SIZES = (.2, .35, .5, .77, 1)       # of the face's own size
MIDDLE = .05                        # left out on each side of the middle, where the parts meet


def ends(picture):
    """the first and the last row that has a covered pixel"""
    rows = np.flatnonzero((picture[:, :, 3] >= 128).any(axis=1))
    return (int(rows[0]), int(rows[-1])) if len(rows) else None


def gaps(picture):
    """The gaps in the Prime's landscape Compact view at its own size, in pixels: left and right of the screen, and
    from the edges to the keys' dark wells of the black part and of the metal part."""
    gray = picture[:, :, :3].astype(int).sum(axis=2) // 3
    height, width = gray.shape
    row = gray[height // 3]                                     # through the screen
    metal = next(x for x in range(width // 3, width) if (row[x:x + 60] >= 60).all() and (gray[:20, x:x + 60] >= 60).all())
    lit = np.flatnonzero(row[:metal - 8] >= 60)
    found = {"screen": (int(lit[0]), int(metal - lit[-1] - 1))}
    for part, start, end in (("black keys", 0, metal - 6), ("metal keys", metal + 2, width)):
        well = gray[:, start:end] < (20 if start == 0 else 45)
        if start == 0:
            well[:height * 2 // 3] = False                      # the screen and the line under it
        across = np.array([longest(line) >= 60 for line in well])
        down = np.array([longest(line) >= 60 for line in well.T])
        rows, columns = np.flatnonzero(across), np.flatnonzero(down)
        found[part] = {"left": int(columns[0]) + (0 if start == 0 else 2), "right": int(end - start - 1 - columns[-1]) + (6 if start == 0 else 0),
                       "top": int(rows[0]), "bottom": int(height - 1 - rows[-1])}
    return found


def longest(line):
    """the longest run of True"""
    edges = np.flatnonzero(np.diff(np.concatenate(([0], line.astype(np.int8), [0]))))
    return int((edges[1::2] - edges[::2]).max()) if len(edges) else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--faces", nargs="+", type=Path)
    faces = parser.parse_args().faces or sorted(ROOT.glob("*/faces/*-wide.face"))
    failed = not faces
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        render, sources = work / "render", ROOT / "lite/face"
        subprocess.run(["cc", "-O2", "-DNP_FACE_EMBED", "-DNP_LITE_CORE", "-I", sources, "-o", render, ROOT / "prime/faces/tools/render.c",
                        sources / "face.c", sources / "face_raster.c", "-lm", "-lpthread"], check=True)

        def draw(face, compact, width, height):
            out = work / "face.pam"
            subprocess.run([render, *(["--compact"] if compact else []), face, str(width), str(height), out], check=True)
            head, _, data = out.read_bytes().partition(b"ENDHDR\n")
            size = dict(line.split() for line in head.decode().splitlines() if line.startswith(("WIDTH", "HEIGHT")))
            return np.frombuffer(data, np.uint8).reshape(int(size["HEIGHT"]), int(size["WIDTH"]), 4)

        for path in faces:
            face = Path(shutil.copy(path, work))
            for font in [*path.parent.glob("*.ttf")] or (ROOT / "hp30b/faces").glob("*.ttf"):   # its own, or those it shares
                shutil.copy(font, work)
            views = [False] + [True] * any(line.startswith("compact ") for line in path.read_text(encoding="utf-8").splitlines())
            for compact in views:
                height, width = draw(face, compact, 0, 0).shape[:2]
                wrong = []
                for size in SIZES:
                    picture = draw(face, compact, round(width * size), round(height * size))
                    across = picture.shape[1]
                    left, right = ends(picture[:, :int(across * (.5 - MIDDLE))]), ends(picture[:, int(across * (.5 + MIDDLE)):])
                    if left != right or not left:
                        wrong.append(f"{picture.shape[1]} x {picture.shape[0]}: rows {left} and {right}")
                failed |= bool(wrong)
                print(f"{'FAIL' if wrong else 'ok  '}  {path.name}{', Compact' if compact else ''}: both parts are equally high" + (f": {'; '.join(wrong)}" if wrong else ""))
            if path.name.startswith("prime"):
                got = gaps(draw(face, True, 0, 0))
                black, metal = got["black keys"], got["metal keys"]
                outer = [metal["top"], metal["right"], black["left"], metal["bottom"], black["bottom"]]
                even = abs(got["screen"][0] - got["screen"][1]) <= 1 and max(outer) - min(outer) <= 3
                failed |= not even
                print(f"{'ok  ' if even else 'FAIL'}  {path.name}, Compact: even gaps beside the screen and round the keys: {got}")
    sys.exit(failed)


if __name__ == "__main__":
    main()
