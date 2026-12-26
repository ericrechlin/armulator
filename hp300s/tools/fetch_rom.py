#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Get HP's SmartCalc 300s or 300s+ ROM from hpcalc.org.

    python3 hp300s/tools/fetch_rom.py 300s|300splus OUT.rom

The repository holds no firmware. HP's 300s Virtual Calculator (https://www.hpcalc.org/details/9905) is a Windows
installer of the same kind as the 35s's (hp35s/tools/fetch_firmware.py), and is likewise only read here, never run.
The 300s+'s (https://www.hpcalc.org/details/9906) is a ZIP, of which only the ROM is read. Each is downloaded once
and kept in ~/.cache/armulator. Only a download and a ROM with the expected SHA-256 are accepted.
"""
import io
import struct
import sys
import zipfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "lite"), str(ROOT / "hp35s/tools")]
from fetch import Refused, cached, checked  # noqa: E402
from fetch_firmware import cabinet_file, installer_file  # noqa: E402
import firmware  # noqa: E402

# the page about the download, the download and its SHA-256, the ROM's SHA-256
ROMS = {
    "300s": ("https://www.hpcalc.org/details/9905",
             "https://www.hpcalc.org/other/pc/HP_300s_Virtual_Calculator_2012_11_29.exe",
             "73e65da54426b6cd21d478ec0fbdace8b2d78c7ae91c344f7878cbe8aef3a0ea",
             "7037da6e7c8cd31ce08bde0103415b574a57af026ea1b57796bc5a6961713f57"),
    "300splus": ("https://www.hpcalc.org/details/9906",
                 "https://www.hpcalc.org/other/pc/HP_300s+_Virtual_Calculator.zip",
                 "8fbc22774cc62e4c1c354d641781c49e551911214a5afa7faaf2c5a661b2d105",
                 "fd6857898c78ddd84c8b2fd725fd9a68fdf3b70748f49ed2acc4f2e3f8d3ee12"),
}


def rom(model):
    """The model's ROM as HP's Virtual Calculator has it, or Refused."""
    _, url, sha256, rom_sha256 = ROMS[model]
    data = cached(url, sha256)
    try:
        if model == "300splus":
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                found = archive.read("300s+Emulator/HP 300s+.rom")
        else:
            database = installer_file(data, "HP 300s Virtual Calculator.msi")
            cab = firmware.compound_stream(database, lambda name, size: size > 1_000_000)   # its only large stream
            found = cabinet_file(cab, "smartcalc300s.rom")
    except (firmware.NotAnImage, struct.error, IndexError, ValueError, KeyError, zlib.error, zipfile.BadZipFile) as error:
        raise Refused(f"the download's contents are not as expected: {error}") from error
    return checked(found, rom_sha256, f"the {model} ROM")


def main():
    if len(sys.argv) != 3 or sys.argv[1] not in ROMS:
        sys.exit(__doc__)
    try:
        Path(sys.argv[2]).write_bytes(rom(sys.argv[1]))
    except Refused as error:
        sys.exit(f"HP's {sys.argv[1]} firmware could not be had from {ROMS[sys.argv[1]][0]}: {error}")


if __name__ == "__main__":
    main()
