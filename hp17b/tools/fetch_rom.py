#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Get HP's 17bII+ program image from hpcalc.org.

    python3 hp17b/tools/fetch_rom.py OUT.bin

The repository holds no firmware. HP's 17bII+ Virtual Calculator (https://www.hpcalc.org/details/9907) is a Windows
installer of the same kind as the 35s's (hp35s/tools/fetch_firmware.py), and is likewise only read here, never run.
The model file in it (17BIII.sml) holds the image. The installer is downloaded once and kept in ~/.cache/armulator.
Only a download, a model file and an image with the expected SHA-256 are accepted.
"""
import struct
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "lite"), str(ROOT / "hp35s/tools")]
from fetch import Refused, cached, checked  # noqa: E402
from fetch_firmware import cabinet_file, installer_file  # noqa: E402
import firmware  # noqa: E402

PAGE = "https://www.hpcalc.org/details/9907"
URL = "https://www.hpcalc.org/other/pc/HP_17bIIplus_Virtual_Calculator_2012_12_10.exe"
INSTALLER_SHA256 = "9cdb0237dd25ce686129e35415bedc4d62cde945c2bc8b0794475e109aa8eb8d"
MODEL_SHA256 = "26a748fe0d87063a06f71ccec095567506729e434f572530a4f2fd29f7fc1317"
IMAGE_SHA256 = "4dc9b735f37f0be82b2c2fcb58ec35021af4b977eb962bb01495762b5c5263fb"


def program(data):
    """The 256 KB program image in a model file, a memory file or the image itself, or Refused."""
    if data.startswith(firmware.OLE_SIGNATURE):
        # Check the model before parsing its compound file.
        data = firmware.compound_stream(checked(data, MODEL_SHA256, "17BIII.sml"), "MemoryData.bin")
    if len(data) == firmware.MEMORY_BYTES:
        data = data[0x3fc0:]
    return checked(data, IMAGE_SHA256, "the 17bII+ program image")


def image():
    """The image out of HP's installer, or Refused."""
    exe = cached(URL, INSTALLER_SHA256)
    try:
        database = installer_file(exe, "HP 17bII+ Virtual Calculator.msi")
        cab = firmware.compound_stream(database, lambda name, size: size > 1_000_000)   # its only large stream
        return program(cabinet_file(cab, "7biii.sml"))
    except (firmware.NotAnImage, struct.error, IndexError, ValueError, zlib.error) as error:
        raise Refused(f"the installer's contents are not as expected: {error}") from error


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    try:
        Path(sys.argv[1]).write_bytes(image())
    except Refused as error:
        sys.exit(f"HP's 17bII+ firmware could not be had from {PAGE}: {error}")


if __name__ == "__main__":
    main()
