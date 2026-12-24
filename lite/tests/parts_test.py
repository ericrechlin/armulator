#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The two parts of a landscape face are equally high, whole and in the Compact view.

    python3 lite/tests/parts_test.py [--faces FACE ...]

A landscape face has the display's part on the left and the keys' part on the right. Drawn at several sizes, both have
to start in the same row of pixels and to end in the same one. Needs a C compiler.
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
    sys.exit(failed)


if __name__ == "__main__":
    main()
