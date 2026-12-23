#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Build build/35s.html: the whole HP 35s in one file.

    python3 build.py 35s [--firmware FILE | --no-firmware]

Needs cargo with the wasm32-unknown-unknown target and Emscripten (emcc on PATH,
or EMSDK pointing at an SDK).

The page carries the 35s firmware (HP's), which the repository does not hold: the build fetches it from
https://www.hpcalc.org/details/9899 (tools/fetch_firmware.py; downloaded once into ~/.cache/armulator, only the
expected SHA-256 accepted). Offline, give a copy you have: --firmware FILE, which may be the 256 KB program image,
a simulator's memory file or its model file (35s.sml; see tools/firmware.py). --no-firmware writes
build/35s-nofw.html, a page that asks for the file.

The HP 33s is built by the same code:

    python3 build.py 33s [--rom33s FILE | --no-firmware]

FILE is the 33s's firmware (the image, a memory file or Models/33S/A06.sml); nothing fetches it yet.
"""
import argparse
import hashlib
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lite"))
sys.path.insert(0, str(HERE / "tools"))
import build as lite  # noqa: E402
import fetch_firmware  # noqa: E402
import firmware  # noqa: E402
from fetch import Refused  # noqa: E402

FACES = HERE / "faces"
FONTS = HERE.parent / "hp30b/faces"

CREDITS = """<h3>Credits</h3>
<ul>
<li>The calculator runs HP's 35s firmware, which is not part of this emulator.</li>
<li>Hardware behavior follows the chip's published register layout and what the firmware does.</li>
</ul>
<p>Copyright (C) 2026 The armulator authors. Licensed under the GNU General Public License,
version 2 or (at your option) any later version; it comes with no warranty.</p>
<p>Not affiliated with or endorsed by HP Inc.
HP, Hewlett-Packard and their logos are trademarks of HP Inc or Hewlett Packard Enterprise Company.</p>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--firmware", "--rom33s", type=Path, help="the firmware: the 256 KB image, a memory file or a model file (.sml)")
    parser.add_argument("--model", choices=("35s", "33s"), default="35s")
    source.add_argument("--no-firmware", action="store_true", help="a page that asks for the file")
    arguments = parser.parse_args()
    model = arguments.model
    own = HERE.parent / f"hp{model}"
    work = lite.OUT / model
    if model != "35s" and not (arguments.firmware or arguments.no_firmware):
        sys.exit(f"Give the {model}'s firmware (--rom{model} FILE), or --no-firmware for a page that asks for it.")
    files = {}
    if arguments.firmware:
        try:
            files["rom.bin"] = firmware.image(arguments.firmware.read_bytes(), model)
        except firmware.NotAnImage as error:
            sys.exit(f"{arguments.firmware}: {error}")
    elif not arguments.no_firmware:
        try:
            files["rom.bin"] = fetch_firmware.image()
        except Refused as error:
            sys.exit(f"HP's 35s firmware could not be had from {fetch_firmware.PAGE}: {error}\nOffline, give a copy you have: --firmware FILE")
    faces = work / "faces"
    faces.mkdir(parents=True, exist_ok=True)
    for path in [*sorted((own / "faces").glob("*.face")), *FONTS.glob("*.ttf")]:
        shutil.copyfile(path, faces / path.name)
    compiler = lite.emcc()
    manifest, target = HERE / "core/Cargo.toml", own / "target/page"
    features = ["--features", "hp33s"] if model == "33s" else []
    sysroot = lite.cargo(manifest, target, "build", "--target", "wasm32-unknown-unknown", "--lib", *features)
    lite.compile_face(compiler, work)
    core = (target / "wasm32-unknown-unknown/release/core35s.wasm").read_bytes()

    notices = [
        ("This calculator (GNU General Public License, version 2 or later)", lite.read(lite.ROOT / "LICENSE")),
        ("Emulator core and faceplate", lite.read(own / "NOTICE")),
    ] + lite.toolchain_notices(compiler, sysroot, FONTS, HERE.parent / "hp30b/licenses/MIT.txt")

    page = HERE / "page"
    parts = {name: text.replace("35s", model) for name, text in lite.fragments(page / "model.html").items()}
    lite.assemble(
        name=model, title=f"HP {model}", namespace=f"{model}-lite", parts=parts,
        # (the indented comment lines of the scripts are left out of the page)
        scripts=[re.sub(r"(?m)^ +//.*\n", "", lite.read(path)) for path in (own / "page/keys.js", page / "model.js")], faces=faces,
        files={"core.wasm": core, **files}, credits=CREDITS.replace("35s", model), notices=notices,
        build=hashlib.sha256(core).hexdigest()[:24], unchecked=("rom.bin",),
        output=f"{model}-nofw" if arguments.no_firmware else None)


if __name__ == "__main__":
    main()
