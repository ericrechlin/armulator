#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Build build/30b.html: the whole HP 30b in one file.

    python3 build.py 30b [--rom HP30B.bin | --no-rom]
    python3 build.py 20b [--rom HP20B.bin | --no-rom]    (build/20b.html, the HP 20b)
    python3 build.py 10bii [--rom FILE | --no-rom]       (build/10b.html, the HP 10bII+)

Needs cargo with the wasm32-unknown-unknown target and Emscripten (emcc on PATH,
or EMSDK pointing at an SDK).

The page carries HP's ROM, which the repository does not hold: the build gets
it from hpcalc.org (tools/fetch_rom.py; one download, kept in
~/.cache/armulator). --rom takes a file you have instead, for building offline.
--no-rom writes build/30b-nofw.html, a page that asks for the file.
"""
import argparse
import hashlib
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lite"))
sys.path.insert(0, str(HERE / "tools"))
import build as lite  # noqa: E402
import fetch_rom  # noqa: E402

FACES = HERE / "faces"
ROM_BYTES = {"30b": 128 * 1024, "20b": 128 * 1024, "10b": 112 * 1024}
TITLES = {"30b": "30b", "20b": "20b", "10b": "10bII+"}
# What the page says it runs.
FIRMWARE = {"30b": "HP's own 30b ROM", "20b": "HP's own 20b ROM",
            "10b": "the 10bII+ firmware, which is HP's with RPN added (an unofficial version from hpcalc.org)"}

CREDITS = """<h3>Credits</h3>
<ul>
<li>The calculator runs @ROM@, which is not part of this emulator.</li>
<li>Hardware behavior follows the chip's published register layout and the LCD's segment table.</li>
</ul>
<p>Copyright (C) 2026 The armulator authors. Licensed under the GNU General Public License,
version 2 or (at your option) any later version; it comes with no warranty.</p>
<p>Not affiliated with or endorsed by HP Inc. HP and @M@ are trademarks of HP Inc.</p>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", choices=tuple(ROM_BYTES), default="30b", help=argparse.SUPPRESS)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--rom", type=Path, help="a ROM image you have, instead of fetching HP's")
    source.add_argument("--no-rom", action="store_true", help="a page that asks for the file")
    arguments = parser.parse_args()
    model = arguments.model
    work = lite.OUT / model
    named = lambda text: text.replace("@M@", TITLES[model]).replace("@BYTES@", f"{ROM_BYTES[model]:,}").replace("@ROM@", FIRMWARE[model])
    files = {}
    if arguments.rom:
        data = arguments.rom.read_bytes()
        if len(data) != ROM_BYTES[model]:
            sys.exit(f"{arguments.rom} is not a {TITLES[model]} ROM image (it must be {ROM_BYTES[model]:,} bytes)")
        files["rom.bin"] = data
    elif not arguments.no_rom:
        try:
            files["rom.bin"] = fetch_rom.rom(model)
        except Exception as error:  # whatever it was, there is no page without the ROM
            sys.exit(f"HP's ROM could not be had from hpcalc.org: {error}\n"
                     f"To build offline, give your own copy: python3 build.py {'10bii' if model == '10b' else model} --rom FILE")
    # the page takes every face in the directory it is given: this model's only
    faces = work / "faces"
    faces.mkdir(parents=True, exist_ok=True)
    own = [FACES / f"{model}.face", *([FACES / "30b-overlay.face"] if model == "30b" else [])]
    for path in [*own, *FACES.glob("*.ttf")]:
        shutil.copyfile(path, faces / path.name)
    compiler = lite.emcc()
    manifest, target = HERE / "core/Cargo.toml", HERE / "target/page"
    sysroot = lite.cargo(manifest, target, "build", "--target", "wasm32-unknown-unknown", "--lib")
    lite.compile_face(compiler, work)
    core = (target / "wasm32-unknown-unknown/release/core30b.wasm").read_bytes()

    notices = [
        ("This calculator (GNU General Public License, version 2 or later)", lite.read(lite.ROOT / "LICENSE")),
        ("Emulator core and faceplate", lite.read(HERE / "NOTICE")),
    ] + lite.toolchain_notices(compiler, sysroot, FACES, HERE / "licenses/MIT.txt")

    page = HERE / "page"
    parts = {name: named(text) for name, text in lite.fragments(page / "model.html").items()}
    lite.assemble(
        name=model, title=f"HP {TITLES[model]}", namespace=f"{model}-lite", parts=parts,
        scripts=[f'const CALCULATOR = "{model}";', lite.read(page / ("keys-10b.js" if model == "10b" else "keys.js")), lite.read(page / "model.js")], faces=faces,
        files={"core.wasm": core, **files}, credits=named(CREDITS), notices=notices,
        build=hashlib.sha256(core).hexdigest()[:24], unchecked=("rom.bin",),
        output=f"{model}-nofw" if arguments.no_rom else None)


if __name__ == "__main__":
    main()
