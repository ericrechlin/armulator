#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Get HP's 39gII firmware.sb from HP's Connectivity Kit on hpcalc.org.

    python3 hp39gii/tools/fetch_firmware.py [--from KIT.zip] OUT.sb

The repository holds no firmware. The kit (https://www.hpcalc.org/details/9896) is
downloaded once and kept in ~/.cache/armulator. Only a kit and a firmware with
the expected SHA-256 are accepted. Nothing in the kit is run: it is a ZIP holding
an InstallShield setup, holding a Windows Installer database, holding a cabinet,
holding firmware.sb, and each is read here.
"""
import argparse
import hashlib
import io
import os
import struct
import sys
import urllib.request
import zipfile
import zlib
from pathlib import Path

PAGE = "https://www.hpcalc.org/details/9896"
URL = "https://www.hpcalc.org/hp39/pc/hp39gii-ckit1311.zip"
KIT_SHA256 = "ef6d5a96df37def899caf10639d7cc486993befb92be1f3c1bc90ee62a866993"
FIRMWARE_SHA256 = "1eed3bed373d8721d7ba79aa9d217a18fe40e475dff5395ccf532e0d15b26cc5"
CACHE = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "armulator" / "hp39gii-ckit1311.zip"
END = 0xFFFFFFFA  # sector numbers from here on end a chain


class Refused(Exception):
    pass


def checked(data, expected, what):
    found = hashlib.sha256(data).hexdigest()
    if found != expected:
        raise Refused(f"{what} is not the expected file: its SHA-256 is {found}, not {expected}")
    return data


def kit(source=None):
    """The kit's ZIP: the given file, the cached one, or one download."""
    if source:
        return checked(Path(source).read_bytes(), KIT_SHA256, source)
    if CACHE.is_file() and hashlib.sha256(CACHE.read_bytes()).hexdigest() == KIT_SHA256:
        return CACHE.read_bytes()
    print(f"downloading {URL}", flush=True)
    try:
        request = urllib.request.Request(URL, headers={"User-Agent": "armulator-build"})
        with urllib.request.urlopen(request, timeout=300) as response:
            data = response.read()
    except OSError as error:
        raise Refused(f"the download failed: {error}") from error
    checked(data, KIT_SHA256, URL)
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    part = CACHE.with_suffix(".part")
    part.write_bytes(data)
    part.replace(CACHE)
    return data


def installer_database(setup):
    """The .msi among the files an InstallShield setup.exe carries behind its program."""
    marker = b"ISSetupStream\0"
    start = 0
    while True:
        start = setup.find(marker, start)
        if start < 0:
            raise Refused("the setup holds no InstallShield data")
        count = struct.unpack_from("<H", setup, start + 14)[0]
        if 0 < count < 200:
            break
        start += 1  # the name of the format, inside the program itself
    at = start + 46
    swap = bytes(((value << 4) | (value >> 4)) & 255 for value in range(256))
    for _ in range(count):
        name_length = struct.unpack_from("<I", setup, at)[0]
        size = struct.unpack_from("<I", setup, at + 10)[0]
        at += 24
        name = setup[at:at + name_length].decode("utf-16le")
        at += name_length
        body = setup[at:at + size]
        at += size
        if not name.lower().endswith(".msi"):
            continue
        # Each byte has its halves swapped and is masked with the file's name,
        # starting over every 1024 bytes; the whole is then deflated.
        key = bytes(c ^ b"\x13\x35\x86\x07"[i % 4] for i, c in enumerate(name.encode()))
        block = bytes(255 ^ key[i % len(key)] for i in range(1024))
        mask = (block * (size // 1024 + 1))[:size]
        plain = (int.from_bytes(body.translate(swap), "little") ^ int.from_bytes(mask, "little"))
        return zlib.decompress(plain.to_bytes(size, "little"))
    raise Refused("the setup holds no installer database")


def cabinet(database):
    """The cabinet among the streams of a compound file (which an .msi is)."""
    shift = struct.unpack_from("<H", database, 30)[0]
    size = 1 << shift
    sector = lambda number: database[(number + 1) * size:(number + 2) * size]
    directory_at, = struct.unpack_from("<I", database, 48)
    more, more_count = struct.unpack_from("<II", database, 68)
    tables = list(struct.unpack_from("<109I", database, 76))
    for _ in range(more_count):
        entries = struct.unpack(f"<{size // 4}I", sector(more))
        tables += entries[:-1]
        more = entries[-1]
    fat = []
    for number in tables:
        if number < END:
            fat += struct.unpack(f"<{size // 4}I", sector(number))

    def chain(number):
        parts = []
        while number < END and len(parts) <= len(fat):
            parts.append(sector(number))
            number = fat[number]
        return b"".join(parts)

    directory = chain(directory_at)
    for at in range(0, len(directory), 128):
        kind = directory[at + 66]
        first, length = struct.unpack_from("<II", directory, at + 116)
        if kind == 2 and length >= 4096 and sector(first)[:4] == b"MSCF":
            return chain(first)[:length]
    raise Refused("the installer database holds no cabinet")


def from_cabinet(data, wanted):
    """One file out of an MSZIP cabinet."""
    files_at, = struct.unpack_from("<I", data, 16)
    folders, files, flags = struct.unpack_from("<HHH", data, 26)
    at, folder_extra, data_extra = 36, 0, 0
    if flags & 4:
        header_extra, folder_extra, data_extra = struct.unpack_from("<HBB", data, at)
        at += 4 + header_extra
    folder_list = []
    for _ in range(folders):
        folder_list.append(struct.unpack_from("<IHH", data, at))
        at += 8 + folder_extra
    at = files_at
    for _ in range(files):
        length, offset, folder = struct.unpack_from("<IIH", data, at)
        end = data.index(0, at + 16)
        name = data[at + 16:end].decode("latin-1")
        at = end + 1
        if name.lower() != wanted:
            continue
        position, blocks, method = folder_list[folder]
        if method & 15 != 1:
            raise Refused("the cabinet is not MSZIP")
        out = io.BytesIO()
        history = b""
        for _ in range(blocks):
            packed, unpacked = struct.unpack_from("<HH", data, position + 4)
            position += 8 + data_extra
            block = data[position:position + packed]
            position += packed
            stream = zlib.decompressobj(-15, zdict=history) if history else zlib.decompressobj(-15)
            history = stream.decompress(block[2:])  # after "CK"
            if len(history) != unpacked:
                raise Refused("the cabinet is damaged")
            out.write(history)
            if out.tell() >= offset + length:
                break
        return out.getvalue()[offset:offset + length]
    raise Refused(f"the cabinet holds no {wanted}")


def firmware(source=None):
    """firmware.sb's bytes, or Refused."""
    with zipfile.ZipFile(io.BytesIO(kit(source))) as archive:
        setup = archive.read("HP_Connectivity_Kit.exe")
    data = from_cabinet(cabinet(installer_database(setup)), "firmware.sb")
    return checked(data, FIRMWARE_SHA256, "firmware.sb")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("out", type=Path)
    parser.add_argument("--from", dest="source", type=Path, help="the kit's ZIP, already downloaded")
    arguments = parser.parse_args()
    try:
        arguments.out.write_bytes(firmware(arguments.source))
    except (Refused, zipfile.BadZipFile, KeyError) as error:
        sys.exit(f"HP's firmware could not be had from {PAGE}: {error}")


if __name__ == "__main__":
    main()
