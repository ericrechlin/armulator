#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The sides of the HP 17bII+ are curved and the signs on its keys are as large as on the photograph, and the case has no gaps.
The landscape has two rows of keys on the left and five on the right, as large and as far apart as the upright face's, on one
sheet of metal without a crease.

    python3 hp17b/tests/face_test.py FOLDER

FOLDER holds 17b.face and 17b-wide.face with their fonts. Needs a C compiler.
"""
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
# The width of the outline and of the metal at heights of the upright face, in
# its units. The photograph has 1425, 1439, 1451, 1442, 1430 and 1337, 1351,
# 1340, 1319 pixels there, at 2.057 to the unit.
WIDTHS = {164: 692.8, 327: 699, 654: 704, 981: 699, 1144: 692.8}
# The middle, width and height of the white signs on the keys, as on the photograph.
SIGNS = {"+/-": (302, 699.2, 44.4, 19.8), "(": (402, 699.2, 5.6, 20), ")": (502, 699.2, 5.6, 20), "<-": (602, 699.2, 32.6, 16.4),
         "up": (112, 812.7, 32, 14.8), "down": (112, 931.7, 32, 14.8), "/": (592, 812.7, 27.8, 22.4), "*": (592, 930.7, 19.2, 20.6),
         "-": (592, 1048.7, 26.6, 4.6),
         ".": (352, 1166.7, 9.6, 9.6), "=": (472, 1166.7, 25.8, 13.2), "+": (592, 1166.7, 23.8, 23.8)}
METAL = {200: 649.3, 370: 655.2, 654: 650.4, 1144: 639.2}


def rows_of(face):
    """The rows of keys of a face in its units, from the top: {(side, top of the row): [(x, width, height), ...]}"""
    lines = [line.split() for line in face.read_text(encoding="utf-8").splitlines()]
    middle = next(float(line[1]) for line in lines if line[:1] == ["size"]) / 2
    rows = {}
    for line in lines:
        if line[:1] == ["key"]:
            x, y, w, h = (float(v) for v in line[2:6])
            rows.setdefault((x > middle, y / 2), []).append((x / 2, w / 2, h / 2))
    return dict(sorted(rows.items()))


def crease(picture, face):
    """The largest step in the metal's brightness between and beside the right side's keys, at two pixels to the unit: how much
    the mean of three units differs from the mean of the three units 8 lower, and the height. The brushing runs up and down, so
    it is the same in all rows."""
    lines = [line.split() for line in face.read_text(encoding="utf-8").splitlines()]
    screen = next([float(v) for v in line[1:5]] for line in lines if line[:1] == ["display"])
    keys = [[float(v) for v in line[2:6]] for line in lines if line[:1] == ["key"]]
    keys = [key for key in keys if key[0] > screen[0] + screen[2]]
    free = np.zeros(picture.shape[:2], bool)
    top, bottom = int(min(y for _, y, _, _ in keys)), int(max(y + h for _, y, _, h in keys))
    free[top:bottom, int(screen[0] + screen[2]) + 44:int(max(x + w for x, _, w, _ in keys)) + 20] = True
    for x, y, w, h in keys:
        free[int(y) - 14:int(y + h) + 20, int(x) - 14:int(x + w) + 14] = False
    # Only columns that are free from the top to the bottom, so that every row has the same ones.
    columns = free[top:bottom].all(axis=0)
    assert columns.sum() > 20, "no metal beside the keys"
    light = picture[top:bottom, columns, :3].mean(axis=(1, 2))
    smooth = np.convolve(light, np.ones(6) / 6, "valid")
    steps = np.abs(smooth[16:] - smooth[:-16])
    return steps.max(), (top + int(steps.argmax()) + 11) / 2


def main():
    faces = Path(sys.argv[1])
    upright, wide = rows_of(faces / "17b.face"), rows_of(faces / "17b-wide.face")
    shapes = lambda rows: [[(w, h) for _, w, h in row] for row in rows]
    between = lambda row: [b[0] - a[0] for a, b in zip(row, row[1:])]
    split = [sum(right == side for right, _ in wide) for side in (False, True)]
    assert split == [2, 5], ("rows on the left and right", split)
    tall = [row for _, row in sorted({top: [key for (_, y), part in upright.items() if y == top for key in part] for _, top in upright}.items())]
    assert shapes(tall) == shapes(wide.values()) and [*map(between, tall)] == [*map(between, wide.values())], "other keys than upright"
    tops, wide_tops = sorted({top for _, top in upright}), [top for _, top in wide]
    pitch = lambda tops: [b - a for a, b in zip(tops, tops[1:])]
    assert pitch(tops[:2]) == pitch(wide_tops[:2]) and pitch(tops[2:]) == pitch(wide_tops[2:]), "other distances of the rows"
    with tempfile.TemporaryDirectory() as folder:
        render, out, sources = Path(folder, "render"), Path(folder, "out.pam"), ROOT / "lite/face"
        subprocess.run(["cc", "-O2", "-DNP_FACE_EMBED", "-DNP_LITE_CORE", "-I", sources, "-o", render, ROOT / "prime/faces/tools/render.c",
                        sources / "face.c", sources / "face_raster.c", "-lm", "-lpthread"], check=True)

        def draw(name, width, height, *options):
            subprocess.run([render, *options, faces / name, str(width), str(height), out], check=True)
            return np.frombuffer(out.read_bytes().partition(b"ENDHDR\n")[2], np.uint8).reshape(height, width, 4)

        picture = draw("17b.face", 1408, 2616)
        for y, width in WIDTHS.items():
            row = picture[2 * y, :, 3] / 510
            assert abs(row.sum() - width) < .4, (y, row.sum(), width)
            assert abs(row[:704].sum() - row[704:].sum()) < .1, ("uneven", y)
        for y, width in METAL.items():
            bright = np.flatnonzero(picture[2 * y - 2:2 * y + 3, :, :3].mean(axis=(0, 2)) > 60)
            inner = bright[(bright > 40) & (bright < 1368)]
            left = next(x for x in range(74, 30, -1) if x not in inner) + 1
            right = next(x for x in range(1333, 1380) if x not in inner)
            assert abs((right - left) / 2 - width) < 1.6, ("metal", y, (right - left) / 2, width)
        for sign, (x, y, width, height) in SIGNS.items():
            part = picture[round(2 * y) - 28:round(2 * y) + 28, round(2 * x) - 56:round(2 * x) + 56, :3].min(axis=2) > 150
            rows, columns = np.flatnonzero(part.any(axis=1)), np.flatnonzero(part.any(axis=0))
            found = [(columns[0] + columns[-1] + 1) / 4 - 28 + round(2 * x) / 2, (rows[0] + rows[-1] + 1) / 4 - 14 + round(2 * y) / 2,
                     (columns[-1] + 1 - columns[0]) / 2, (rows[-1] + 1 - rows[0]) / 2]
            # The sharp tips of the triangles are too faint to count, half a unit at each end.
            assert np.abs(np.subtract(found, (x, y, width, height))).max() < 1.2, (sign, found)
        picture = draw("17b-wide.face", 2660, 1440)
        covered = picture[:, :, 3] / 510
        assert abs(covered[720].sum() - 1330) < .4 and abs(covered[200].sum() - (1330 - 11.01 * (520 / 720) ** 2)) < .4, "landscape"
        step, height = crease(picture, faces / "17b-wide.face")
        print(f"the landscape's metal changes by at most {step:.1f} of 255 within 8 units, at height {height:.0f}")
        assert step < 5, "a crease across the landscape"
        # Inside the outline nothing of the page may show through, at any size.
        for name, across, down in (("17b.face", 704, 1308), ("17b-wide.face", 1330, 720)):
            for scale in (.31, .5, .77, 1, 1.37, 2.3):
                width, height = round(across * scale), round(down * scale)
                alpha = draw(name, width, height)[:, :, 3]
                for lines in (alpha, alpha.T):
                    for line in lines:
                        solid = np.flatnonzero(line == 255)
                        if len(solid):
                            assert (line[solid[0]:solid[-1] + 1] == 255).all(), (name, scale, "a gap")
                assert alpha[0, width // 2] == alpha[-1, width // 2] == 255, (name, scale, "an end")
            compact = (616, 1038) if across < down else (1237, 620)
            assert (draw(name, *compact, "--compact")[:, :, 3] == 255).all(), (name, "Compact")
    print("ok: the signs, the outline, the metal and the solid case of both 17bII+ faces, and the landscape's rows")


if __name__ == "__main__":
    main()
