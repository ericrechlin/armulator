#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The 35s firmware fetch's readers, on small files made here (nothing is downloaded):
the installer's setup archive and a cabinet with several folders."""
import os
import struct
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "lite"))
import fetch_firmware as f  # noqa: E402

failed = []


def check(name, good, detail=""):
    print(f"{'ok  ' if good else 'FAIL'}  {name}" + (f" — {detail}" if detail else ""))
    if not good:
        failed.append(name)


def scramble(data, name):
    """The reverse of what the installer does to a file."""
    key = bytes(b ^ f.MAGIC[i % 4] for i, b in enumerate(name.encode()))
    out = bytearray()
    for i, v in enumerate(data):
        r = (~v & 0xFF) ^ key[(i % 1024) % len(key)]
        out.append(((r << 4) | (r >> 4)) & 0xFF)
    return bytes(out)


def archive(files):
    out = b"MZ" + os.urandom(50) + f.STREAM + struct.pack("<HI", len(files), 2) + bytes(26)
    for name, plain, packed in files:
        body = scramble(zlib.compress(plain) if packed else plain, name)
        utf = name.encode("utf-16-le")
        out += struct.pack("<IIHIQH", len(utf), 6, 0, len(body), 0, 1 if packed else 0) + utf + body
    return out


def cabinet(folders):
    """folders: a list of lists of (name, bytes); each folder is MSZIP in blocks of 1000 bytes, each block's window the one before."""
    entries, blocks = [], []
    for index, folder in enumerate(folders):
        joined = b"".join(data for _, data in folder)
        position, data_blocks, history = 0, [], b""
        for at in range(0, len(joined), 1000):
            plain = joined[at:at + 1000]
            c = zlib.compressobj(9, zlib.DEFLATED, -15, zdict=history) if history else zlib.compressobj(9, zlib.DEFLATED, -15)
            packed = b"CK" + c.compress(plain) + c.flush()
            data_blocks.append(struct.pack("<IHH", 0, len(packed), len(plain)) + packed)
            history = plain
        blocks.append(data_blocks)
        for name, data in folder:
            entries.append(struct.pack("<IIHHHH", len(data), position, index, 0, 0, 0) + name.encode() + b"\0")
            position += len(data)
    files = b"".join(entries)
    first_file = 36 + 8 * len(folders)
    first_data = first_file + len(files)
    folder_table, cursor = b"", first_data
    for data_blocks in blocks:
        folder_table += struct.pack("<IHH", cursor, len(data_blocks), 1)
        cursor += sum(len(b) for b in data_blocks)
    header = struct.pack("<4sIIIIIBBHHHHH", b"MSCF", 0, cursor, 0, first_file, 0, 3, 1, len(folders), len(entries), 0, 0, 0)
    return header + folder_table + files + b"".join(b"".join(d) for d in blocks)


text = bytes(range(256)) * 20
installer = archive([("a.ini", b"[x]\nA=1\n", True), ("HP 35s Virtual Calculator.msi", text, True), ("Setup.ini", b"plain", False)])
check("a file of the installer's archive comes out as it went in", f.installer_file(installer, "HP 35s Virtual Calculator.msi") == text)
check("also a small one and an unpacked one", f.installer_file(installer, "a.ini") == b"[x]\nA=1\n" and f.installer_file(installer, "Setup.ini") == b"plain")
try:
    f.installer_file(installer, "nothing.txt")
    check("a missing file is refused", False)
except f.Refused:
    check("a missing file is refused", True)
big = os.urandom(2500) + bytes(2500)
cab = cabinet([[("first", b"one" * 50), ("_5s.sml", big)], [("second", b"two" * 700)]])
check("a file of a cabinet's first folder comes out whole, over several blocks", f.cabinet_file(cab, "5s.sml") == big)
check("and one of its second folder", f.cabinet_file(cab, "second") == b"two" * 700)
try:
    f.installer_file(b"not an installer", "x")
    check("something that is not the installer is refused", False)
except f.Refused:
    check("something that is not the installer is refused", True)
sys.exit(1 if failed else 0)
