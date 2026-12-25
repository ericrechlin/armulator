#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Get HP's 35s or 33s program image from hpcalc.org.

    python3 hp35s/tools/fetch_firmware.py [33s] OUT.bin

The repository holds no firmware. HP's 35s Virtual Calculator
(https://www.hpcalc.org/details/9899) is a Windows installer, and the 35s's model file (35s.sml) is one of the
files in it; the program image is a stream of that file (tools/firmware.py). The installer is downloaded once and
kept in ~/.cache/armulator. Only a download, a model file and an image with the expected SHA-256 are accepted.
The installer is read, never run: its attached setup archive is unpacked here in Python (the installer's own
stream format is a plain scrambling of each file's bytes, then a zlib stream), then the Windows installer
database inside it (a compound file), then the cabinet in that, and a cabinet file in Python as well.

The 33s's model file (A06.sml) is in HP's emulator (https://www.hpcalc.org/details/9900), a ZIP, of which only that
file is read.
"""
import io
import struct
import sys
import zipfile
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "lite"))
sys.path.insert(0, str(HERE))
from fetch import Refused, cached, checked  # noqa: E402
import firmware  # noqa: E402

PAGE = "https://www.hpcalc.org/details/9899"
PAGE33 = "https://www.hpcalc.org/details/9900"
URL = "https://www.hpcalc.org/other/pc/HP_35s_Virtual_Calculator_2012_12_10.exe"
INSTALLER_SHA256 = "221e3bb4472f66622fbc1a89a6ed59f7f277e459c63b395085b55b4232dc709e"
MODEL_SHA256 = "3d74da0a08cb446b52a6fef0fb8ec50f5243f326c4e41f9199be2bdf9c83229c"
IMAGE_SHA256 = "4971ea1b07ff9db922c8b29bce41fab6b60af5d28bd81eebb330ceee22802526"
URL33 = "https://www.hpcalc.org/other/pc/hp33s-emulator.zip"
ZIP33_SHA256 = "4370922eccc65bd2ee1a97b39e3649c8e92875a216a94e443fd428c7e836e625"
MODEL33 = "HP33S emulator & manual/Models/33S/A06.sml"
MODEL33_SHA256 = "f8f0efbe6fbc574fc3b9a5069f7cd8100cf452a750f0381d0720ac16d649a00e"
IMAGE33_SHA256 = "519430b19eab2579716e083b9c84aae15e93ec0044dcc2e7e4614d5f9801c36c"
STREAM = b"ISSetupStream\0"
MAGIC = bytes((0x13, 0x35, 0x86, 0x07))


def unscramble(data, name):
    """One file of the installer's archive: each byte rotated by four bits, mixed with the file name's bytes (which repeat
    every 1024 bytes of the file) and inverted. A table for each position of the name does a whole stride at a time."""
    key = bytes(b ^ MAGIC[i % 4] for i, b in enumerate(name.encode()))
    tables = [bytes(~(k ^ (((b << 4) | (b >> 4)) & 0xFF)) & 0xFF for b in range(256)) for k in key]
    out = bytearray(len(data))
    for j in range(1024):
        out[j::1024] = data[j::1024].translate(tables[j % len(key)])
    return bytes(out)


def installer_file(exe, wanted):
    """A file of the installer's attached archive, by name."""
    at = exe.rfind(STREAM)
    if at < 0:
        raise Refused("this is not the installer: it has no setup archive")
    count, kind = struct.unpack_from("<HI", exe, at + 14)
    at += 46
    for _ in range(count):
        name_bytes, flags, _, size, _, packed = struct.unpack_from("<IIHIQH", exe, at)
        at += 24 + (24 if kind == 4 else 0)
        name = exe[at:at + name_bytes].decode("utf-16-le")
        body = exe[at + name_bytes:at + name_bytes + size]
        at += name_bytes + size
        if name == wanted:
            body = unscramble(body, name)
            return zlib.decompress(body) if packed else body
    raise Refused(f"the installer holds no {wanted}")


def cabinet_file(cab, wanted):
    """A file of a Microsoft cabinet whose folders are compressed with MSZIP, by the end of its name."""
    if cab[:4] != b"MSCF":
        raise Refused("this is not a cabinet")
    first_file = struct.unpack_from("<I", cab, 16)[0]
    folders, files, flags = struct.unpack_from("<HHH", cab, 26)
    if flags:
        raise Refused("an unexpected cabinet")
    at, found = first_file, None
    for _ in range(files):
        size, start, folder = struct.unpack_from("<IIH", cab, at)
        end = cab.index(b"\0", at + 16)
        if cab[at + 16:end].endswith(wanted.encode()):
            found = (size, start, folder)
        at = end + 1
    if found is None:
        raise Refused(f"the cabinet holds no {wanted}")
    size, start, folder = found
    at, blocks, method = struct.unpack_from("<IHH", cab, 36 + 8 * folder)
    if method != 1:
        raise Refused("this cabinet is not compressed with MSZIP")
    out, history = bytearray(), b""
    for _ in range(blocks):
        packed, plain = struct.unpack_from("<4xHH", cab, at)
        piece = cab[at + 8:at + 8 + packed]
        at += 8 + packed
        if piece[:2] != b"CK":
            raise Refused("a block of the cabinet is not MSZIP")
        history = zlib.decompressobj(-15, zdict=history).decompress(piece[2:])
        out += history
        if len(out) >= start + size:
            break
    return bytes(out[start:start + size])


def model():
    """HP's 35s.sml, or Refused."""
    exe = cached(URL, INSTALLER_SHA256)
    database = installer_file(exe, "HP 35s Virtual Calculator.msi")
    # the installer database keeps its cabinet as its largest stream (the stream names are in an encoding of their own)
    try:
        cab = firmware.compound_stream(database, lambda name, size: size > 10_000_000)
        return checked(cabinet_file(cab, "5s.sml"), MODEL_SHA256, "35s.sml")
    except (firmware.NotAnImage, struct.error, IndexError, ValueError, zlib.error) as error:
        raise Refused(f"the installer's contents are not as expected: {error}") from error


def model33():
    """HP's A06.sml, or Refused."""
    try:
        with zipfile.ZipFile(io.BytesIO(cached(URL33, ZIP33_SHA256))) as archive:
            return checked(archive.read(MODEL33), MODEL33_SHA256, "A06.sml")
    except (zipfile.BadZipFile, KeyError) as error:
        raise Refused(f"the download's contents are not as expected: {error}") from error


def image(name="35s"):
    """The 256 KB program image of the 35s or the 33s, or Refused."""
    try:
        if name == "33s":
            return checked(firmware.image(model33(), "33s"), IMAGE33_SHA256, "the 33s program image")
        return checked(firmware.image(model()), IMAGE_SHA256, "the 35s program image")
    except firmware.NotAnImage as error:
        raise Refused(str(error)) from error


def main():
    *name, out = sys.argv[1:] or [""]
    if name not in ([], ["33s"]) or not out:
        sys.exit(__doc__)
    try:
        Path(out).write_bytes(image(*name))
    except Refused as error:
        sys.exit(f"HP's {'33s' if name else '35s'} firmware could not be had from {PAGE33 if name else PAGE}: {error}")


if __name__ == "__main__":
    main()
