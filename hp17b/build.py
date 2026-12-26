#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Build the HP 17bII+ Lite page. HP's firmware is fetched (tools/fetch_rom.py), or yours with --rom."""
import argparse
import hashlib
import io
import shutil
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(ROOT / "lite"), str(ROOT / "hp35s/tools"), str(HERE / "tools")]
import build as lite  # noqa: E402
import fetch_rom  # noqa: E402
import firmware  # noqa: E402
import gen_face_17b  # noqa: E402

MODEL = "Models/17BIII.sml"


def image(source):
    """The program image out of your file."""
    if source.stat().st_size > 16 << 20:
        raise ValueError("the firmware file is too large")
    data = source.read_bytes()
    if data.startswith(b"PK"):
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            item = archive.getinfo(MODEL)
            if item.file_size != 781324:
                raise ValueError("wrong size for the HP 17bII+ model")
            data = archive.read(item)
    return fetch_rom.program(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", type=Path, help="your copy of the firmware instead of fetching it: Virtual Calculator ZIP, 17BIII.sml, memory file or program image")
    opt = parser.parse_args()
    try:
        rom = image(opt.rom) if opt.rom else fetch_rom.image()
    except (OSError, ValueError, zipfile.BadZipFile, KeyError, RuntimeError, firmware.NotAnImage, fetch_rom.Refused) as error:
        parser.error(f"{opt.rom or fetch_rom.PAGE}: {error}")

    work = lite.OUT / "17b"
    faces = work / "faces"
    faces.mkdir(parents=True, exist_ok=True)
    fonts = ROOT / "hp30b/faces"
    for font in fonts.glob("PrimeJost-*.ttf"):
        shutil.copyfile(font, faces / font.name)
    (faces / "17b.face").write_text(gen_face_17b.face(), encoding="utf-8")
    (faces / "17b-wide.face").write_text(gen_face_17b.face(wide=True), encoding="utf-8")
    compiler = lite.emcc()
    target = HERE / "target/page"
    sysroot = lite.cargo(HERE / "core/Cargo.toml", target, "build", "--target", "wasm32-unknown-unknown", "--lib")
    core = (target / "wasm32-unknown-unknown/release/core17b.wasm").read_bytes()
    lite.compile_face(compiler, work)
    notices = [
        ("This calculator (GNU General Public License, version 2 or later)", lite.read(ROOT / "LICENSE")),
        ("Emulator core and faceplate", lite.read(HERE / "NOTICE")),
    ] + lite.toolchain_notices(compiler, sysroot, fonts, ROOT / "hp30b/licenses/MIT.txt")
    page = HERE / "page"
    lite.assemble(
        name="17b", output="17biiplus", title="HP 17bII+", namespace="17b-lite", parts=lite.fragments(page / "model.html"),
        scripts=[lite.read(page / name) for name in ("keys.js", "paste.js", "output.js", "model.js")], faces=faces,
        files={"core.wasm": core, "rom.bin": rom}, notices=notices, credits=lite.read(page / "credits.html"),
        build=hashlib.sha256(core).hexdigest()[:24], unchecked=("rom.bin",))


if __name__ == "__main__":
    main()
