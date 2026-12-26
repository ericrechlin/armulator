#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Build the offline HP SmartCalc 300s or HP 300s+ page. HP's ROM is fetched
(tools/fetch_rom.py), or yours with --rom."""
import argparse
import hashlib
import importlib
import json
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "lite"), str(HERE / "tools")]
import build as lite  # noqa: E402
import fetch_rom  # noqa: E402

FONTS = HERE.parent / "hp30b/faces"
TITLES = {"300s": "HP SmartCalc 300s", "300splus": "HP 300s+"}


def image(path, model):
    try:
        data = fetch_rom.checked(path.read_bytes(), fetch_rom.ROMS[model][3], path) if path else fetch_rom.rom(model)
    except (OSError, fetch_rom.Refused) as error:
        sys.exit(f"The ROM of the {TITLES[model]} Virtual Calculator ({path or fetch_rom.ROMS[model][0]}): {error}")
    # Four bytes per word, most significant nibble first. WebAssembly
    # stores the same word as two bytes, least significant byte first.
    out = bytearray()
    for a, b, c, d in zip(*[iter(data)] * 4):
        out.extend((c * 16 + d, a * 16 + b))
    return bytes(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", type=Path, help="your copy of the ROM instead of fetching it")
    parser.add_argument("--model", choices=TITLES, default="300s")
    args = parser.parse_args()
    model = args.model
    title, digest = TITLES[model], fetch_rom.ROMS[model][3]
    rom = image(args.rom, model)
    work = lite.OUT / model
    faces = work / "faces"
    faces.mkdir(parents=True, exist_ok=True)
    for path in [HERE / "faces" / (model + ".face"), *FONTS.glob("*.ttf")]:
        shutil.copyfile(path, faces / path.name)
    drawing = importlib.import_module("gen_face_" + model)
    if drawing.face() != lite.read(faces / (model + ".face")):
        sys.exit(f"Regenerate the upright face with hp300s/tools/gen_face_{model}.py")
    (faces / (model + "-wide.face")).write_text(drawing.face(wide=True), encoding="utf-8", newline="\n")
    compiler = lite.emcc()
    lite.run(compiler, "-std=c11", "-O3", "-mbulk-memory", "-sFILESYSTEM=0",
             "-sEXPORTED_FUNCTIONS=_key,_state,_reset,_length,_run,_display,_restore",
             "--no-entry", "-Wl,--strip-all", "core/eps6800.c", "core/web.c",
             "-o", work / "core.wasm", cwd=HERE)
    lite.compile_face(compiler, work)
    core = (work / "core.wasm").read_bytes()
    page = HERE / "page"
    credits = f"""<h3>Credits</h3>
<p>{title} runs HP's firmware on an emulated ELAN ePS6800.</p>
<p>Copyright (C) 2026 Eric Rechlin. Licensed under the GNU General Public License,
version 2 or (at your option) any later version. This program comes with no warranty.</p>
<p>Not affiliated with or endorsed by HP Inc.
HP, Hewlett-Packard and their logos are trademarks of HP Inc or Hewlett Packard Enterprise Company.</p>"""
    notices = [
        ("This calculator (GNU General Public License, version 2 or later)", lite.read(lite.ROOT / "LICENSE")),
        ("Emulator core and faceplate", lite.read(HERE / "NOTICE")),
    ] + lite.toolchain_notices(compiler, None, FONTS, None)
    clock = int(re.search(r"\bFAST_HZ = (\d+)", lite.read(HERE / "core/eps6800.h"))[1])
    config = json.dumps(dict(name=model, rom=digest, hz=clock))
    lite.assemble(name=model, title=title, namespace=f"{model}-lite",
                  parts=lite.fragments(page / "model.html"), faces=faces,
                  scripts=[f"const MODEL = {config};", lite.read(page / "keys.js"), lite.read(page / "model.js")],
                  files={"core.wasm": core, "rom.bin": rom}, credits=credits, notices=notices,
                  build=hashlib.sha256(core).hexdigest()[:24], unchecked=("rom.bin",))


if __name__ == "__main__":
    main()
