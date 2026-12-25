#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Get HP's 30b or 20b ROM, or the 10bII+ firmware, from hpcalc.org.

    python3 hp30b/tools/fetch_rom.py 30b|20b|10b OUT.bin

The repository holds no ROM. The 30b's is HP's firmware download
(https://www.hpcalc.org/details/9898); the 20b's is in HP's development kit
(https://www.hpcalc.org/details/9553); the 10bII+ firmware is the one on
https://www.hpcalc.org/details/9880, the version by José González Divassón,
which adds RPN to HP's (if hpcalc.org has moved the file on, it is tried under /historical/). Each is downloaded once and kept in
~/.cache/armulator. Only a download and a ROM with the expected SHA-256 are
accepted, and only the ROM is read out of the ZIP: nothing in it is run.
"""
import argparse
import io
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "lite"))
from fetch import Refused, cached, checked  # noqa: E402

ROM_BYTES = 128 * 1024
ROMS = {  # page on hpcalc.org, download, its SHA-256, the ROM's name in it, the ROM's SHA-256
    "30b": ("https://www.hpcalc.org/details/9898",
            "https://www.hpcalc.org/other/pc/hp30b-firmware.zip",
            "164762b59bfaeaef5431c2457e5fd51232d2be8aaf259a94be3118319c53759a",
            "HP30B.bin",
            "3b7909471c5f900ba134e50f02456f75d6a01d30d6248521ce3b8ae7de86edc1"),
    "20b": ("https://www.hpcalc.org/details/9553",
            "https://www.hpcalc.org/other/pc/hp20b_development_kit.zip",
            "595182a1e6638215b43cf59ddbaccffa3643ebd02a6eed4f997fae24b9beffbf",
            "Developers/HP20b original ROM.bin",
            "449422257abf7226838ae7a31210fb701ecdd6ad8f3c16be03d2d5616aef0d36"),
    "10b": ("https://www.hpcalc.org/details/9880",
            "https://www.hpcalc.org/other/pc/HP10bII-RPN-Mode-A7A7.zip",
            "eedff19cfb0210b2ff52dac691573f5b3c8bd4bf7beafcd4dc3ae088cfa16638",
            "HP10bII-RPN-Mode-A7A7.bin",
            "d0fcafc22d10d56668cd340cf6df82b2a1971a80e002591e732c25121c3cd48c"),
}
# hpcalc.org moves a download that a newer version replaces to /historical/ with the same name
HISTORICAL = ("10b",)


def rom(model):
    """The model's ROM, or Refused."""
    _, url, archive_sha256, name, rom_sha256 = ROMS[model]
    try:
        data = cached(url, archive_sha256)
    except Refused:
        if model not in HISTORICAL:
            raise
        data = cached(url.replace("/other/pc/", "/historical/"), archive_sha256)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return checked(archive.read(name), rom_sha256, name)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("model", choices=ROMS)
    parser.add_argument("out", type=Path)
    arguments = parser.parse_args()
    try:
        arguments.out.write_bytes(rom(arguments.model))
    except (Refused, zipfile.BadZipFile, KeyError) as error:
        sys.exit(f"HP's ROM could not be had from {ROMS[arguments.model][0]}: {error}")


if __name__ == "__main__":
    main()
