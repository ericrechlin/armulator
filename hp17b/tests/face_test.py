#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The sides of the HP 17bII+ are curved and the signs on its keys are as large as on the photograph, and the case has no gaps.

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


def main():
    faces = Path(sys.argv[1])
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
        wide = draw("17b-wide.face", 2616, 1408)[:, :, 3] / 510
        assert abs(wide[704].sum() - 1308) < .4 and abs(wide[200].sum() - (1308 - 10.77 * (504 / 704) ** 2)) < .4, "landscape"
        # Inside the outline nothing of the page may show through, at any size.
        for name, across, down in (("17b.face", 704, 1308), ("17b-wide.face", 1308, 704)):
            for scale in (.31, .5, .77, 1, 1.37, 2.3):
                width, height = round(across * scale), round(down * scale)
                alpha = draw(name, width, height)[:, :, 3]
                for lines in (alpha, alpha.T):
                    for line in lines:
                        solid = np.flatnonzero(line == 255)
                        if len(solid):
                            assert (line[solid[0]:solid[-1] + 1] == 255).all(), (name, scale, "a gap")
                assert alpha[0, width // 2] == alpha[-1, width // 2] == 255, (name, scale, "an end")
            compact = (616, 1038) if across < down else (1216, 669)
            assert (draw(name, *compact, "--compact")[:, :, 3] == 255).all(), (name, "Compact")
    print("ok: the signs, the outline, the metal and the solid case of both 17bII+ faces")


if __name__ == "__main__":
    main()
