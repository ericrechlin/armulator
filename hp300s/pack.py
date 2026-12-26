#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Package a standalone trial without changing the list of published models."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lite"))
import pack
import times


def package(model):
    name = f"{model}.html"
    updated = times.newest(*times.SHARED, *times.FONTS, "hp300s/core", "hp300s/page",
                           "hp300s/build.py", "hp300s/NOTICE", f"hp300s/faces/{model}.face")
    files = {
        name: ((pack.OUT / name).read_bytes(), updated),
        "README.txt": ((HERE / "readme.txt").read_bytes(), times.newest("hp300s/readme.txt")),
        "LICENSE": ((pack.ROOT / "LICENSE").read_bytes(), times.newest("LICENSE")),
        "OFL.txt": ((pack.ROOT / "hp30b/faces/OFL.txt").read_bytes(), times.newest("hp30b/faces/OFL.txt")),
    }
    files["SHA256SUMS"] = pack.listing(files)
    pack.write(pack.OUT / f"hp-{model}-lite.zip", files, pack.FOLDER + "/")


if __name__ == "__main__":
    package("300s")
