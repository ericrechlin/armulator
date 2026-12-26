#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Package the single HP 17bII+ Lite page from a clean build."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "lite"))
import build  # noqa: E402
import pack  # noqa: E402
import times  # noqa: E402


def main():
    name = "17b.html"
    data = (build.OUT / name).read_bytes()
    if "rom.bin" not in build.payload_of(data.decode())["files"]:
        sys.exit("The page has no firmware.")
    changed = times.newest(*times.SHARED, "hp17b", "hp35s/core", "hp35s/tools/firmware.py",
                           "hp30b/tools", *times.FONTS, "prime/faces/tools/symbols.py", *times.LEFT_OUT,
                           ":(exclude)hp17b/pack.py", ":(exclude)hp17b/README.txt")
    files = {name: (data, changed), "LICENSE": ((ROOT / "LICENSE").read_bytes(), times.newest("LICENSE")),
             "README.txt": ((HERE / "README.txt").read_bytes(), times.newest("hp17b/README.txt"))}
    files["SHA256SUMS"] = pack.listing(files)
    pack.write(build.OUT / "hp17bii-plus-lite.zip", files, "hp17bii-plus-lite/")


if __name__ == "__main__":
    main()
