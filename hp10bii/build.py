#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Build build/10biiplus.html: the whole HP 10bII+ in one file.

    python3 build.py 10bii [--rom 10b.bin | --no-rom]

Needs cargo with the wasm32-unknown-unknown target and Emscripten (emcc on PATH,
or EMSDK pointing at an SDK).

The page carries the 10bII+ firmware (HP's, with RPN added by José González Divassón, from hpcalc.org), which the
repository does not hold: the build gets it from there (hp30b/tools/fetch_rom.py; one
download, kept in ~/.cache/armulator). --rom takes a file you have instead, for building
offline. --no-rom writes build/10biiplus-nofw.html, a page that asks for the file.
"""
import argparse
import hashlib
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lite"))
sys.path.insert(0, str(HERE.parent / "hp30b/tools"))
import build as lite  # noqa: E402
import fetch_rom  # noqa: E402

FACES = HERE / "faces"
FONTS = HERE.parent / "hp30b/faces"
ROM_BYTES = 112 * 1024

CREDITS = """<h3>Credits</h3>
<ul>
<li>The calculator runs the 10bII+ firmware, which is HP's with RPN added (an unofficial version from hpcalc.org) and not part of this emulator.</li>
<li>Hardware behavior follows the chip's published register layout.</li>
</ul>
<p>Copyright (C) 2026 Eric Rechlin. Licensed under the GNU General Public License,
version 2 or (at your option) any later version; it comes with no warranty.</p>
<p>Not affiliated with or endorsed by HP Inc.
HP, Hewlett-Packard and their logos are trademarks of HP Inc or Hewlett Packard Enterprise Company.</p>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--rom", type=Path, help="a firmware image you have, instead of fetching it")
    source.add_argument("--no-rom", action="store_true", help="a page that asks for the file")
    arguments = parser.parse_args()
    work = lite.OUT / "10biiplus"
    files = {}
    if arguments.rom:
        data = arguments.rom.read_bytes()
        if len(data) != ROM_BYTES:
            sys.exit(f"{arguments.rom} is not a 10bII+ firmware image (it must be {ROM_BYTES:,} bytes)")
        files["rom.bin"] = data
    elif not arguments.no_rom:
        try:
            files["rom.bin"] = fetch_rom.rom("10b")
        except Exception as error:  # whatever it was, there is no page without the firmware
            sys.exit(f"The firmware could not be had from hpcalc.org: {error}\n"
                     "To build offline, give your own copy: python3 build.py 10bii --rom FILE")
    faces = work / "faces"
    faces.mkdir(parents=True, exist_ok=True)
    for path in [*sorted(FACES.glob("*.face")), *FONTS.glob("*.ttf")]:
        shutil.copyfile(path, faces / path.name)
    compiler = lite.emcc()
    manifest, target = HERE / "core/Cargo.toml", HERE / "target/page"
    sysroot = lite.cargo(manifest, target, "build", "--target", "wasm32-unknown-unknown", "--lib")
    lite.compile_face(compiler, work)
    core = (target / "wasm32-unknown-unknown/release/core10b.wasm").read_bytes()

    # Keep the original wording in the single page. The site LICENSE carries the full firmware credit.
    notice = lite.read(HERE / "NOTICE").replace("by José González Divassón,", "by a third party,")
    notices = [
        ("This calculator (GNU General Public License, version 2 or later)", lite.read(lite.ROOT / "LICENSE")),
        ("Emulator core and faceplate", notice),
    ] + lite.toolchain_notices(compiler, sysroot, FONTS, HERE.parent / "hp30b/licenses/MIT.txt")

    page = HERE / "page"
    parts = lite.fragments(page / "model.html")
    lite.assemble(
        name="10biiplus", title="HP 10bII+", namespace="10b-lite", parts=parts,
        scripts=[lite.read(page / "keys.js"), lite.read(page / "glass.js"), lite.read(page / "model.js")], faces=faces,
        files={"core.wasm": core, **files}, credits=CREDITS, notices=notices,
        build=hashlib.sha256(core).hexdigest()[:24], unchecked=("rom.bin",),
        output="10biiplus-nofw" if arguments.no_rom else None)


if __name__ == "__main__":
    main()
