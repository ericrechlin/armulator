#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Build build/39gii.html: the whole HP 39gII in one file.

    python3 build.py 39gii [--firmware firmware.sb | --no-firmware]

Needs cargo with the wasm32-unknown-unknown target and Emscripten (emcc on PATH,
or EMSDK pointing at an SDK).

The page carries HP's firmware, which the repository does not hold: the build
gets it from HP's Connectivity Kit on hpcalc.org (tools/fetch_firmware.py; one
download, kept in ~/.cache/armulator). --firmware takes a file you have instead,
for building offline. --no-firmware writes build/39gii-nofw.html, a page that
asks for the file; the page tests use it.
"""
import argparse
import hashlib
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lite"))
sys.path.insert(0, str(HERE / "tools"))
import build as lite  # noqa: E402
import fetch_firmware  # noqa: E402

FACES = HERE / "faces"
WORK = lite.OUT / "39gii"

CREDITS = """<h3>Credits</h3>
<ul>
<li>The calculator runs HP's own 39gII firmware, which is HP's and not part of this emulator.</li>
<li>Hardware behavior follows the public descriptions listed in the notice below.</li>
</ul>
<p>Copyright (C) 2026 The armulator authors. Licensed under the GNU General Public License,
version 2 or (at your option) any later version; it comes with no warranty.</p>
<p>Not affiliated with or endorsed by HP Inc.
HP, Hewlett-Packard and their logos are trademarks of HP Inc or Hewlett Packard Enterprise Company.</p>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--firmware", type=Path, help="a firmware.sb you have, instead of fetching HP's")
    source.add_argument("--no-firmware", action="store_true", help="a page that asks for the file")
    arguments = parser.parse_args()
    files = {}
    if arguments.firmware:
        data = arguments.firmware.read_bytes()
        if data[20:24] != b"STMP":
            sys.exit(f"{arguments.firmware} is not a firmware.sb (no STMP header)")
        files["firmware.sb"] = data
    elif not arguments.no_firmware:
        try:
            files["firmware.sb"] = fetch_firmware.firmware()
        except Exception as error:  # whatever it was, there is no page without the firmware
            sys.exit(f"HP's firmware could not be had from {fetch_firmware.PAGE}: {error}\n"
                     "To build offline, give your own copy: python3 build.py 39gii --firmware firmware.sb")
    WORK.mkdir(parents=True, exist_ok=True)
    compiler = lite.emcc()
    manifest, target = HERE / "core/Cargo.toml", HERE / "target/page"
    sysroot = lite.cargo(manifest, target, "build", "--target", "wasm32-unknown-unknown", "--lib")
    lite.compile_face(compiler, WORK)
    core = (target / "wasm32-unknown-unknown/release/core39.wasm").read_bytes()

    notices = [
        ("This calculator (GNU General Public License, version 2 or later)", lite.read(lite.ROOT / "LICENSE")),
        ("Emulator core, runtime and faceplate", lite.read(HERE / "NOTICE")),
    ] + lite.toolchain_notices(compiler, sysroot, FACES, HERE / "licenses/MIT.txt")

    page = HERE / "page"
    lite.assemble(
        name="39gii", title="HP 39gII", namespace="39gii-lite", parts=lite.fragments(page / "model.html"),
        scripts=[lite.read(page / name) for name in ("keys.js", "paste.js", "model.js")], faces=FACES,
        files={"core.wasm": core, **files}, credits=CREDITS, notices=notices,
        build=hashlib.sha256(core).hexdigest()[:24], unchecked=("firmware.sb",),
        output="39gii-nofw" if arguments.no_firmware else None)


if __name__ == "__main__":
    main()
