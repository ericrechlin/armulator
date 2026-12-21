#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The HP 35s program image (the 256 KB the processor runs), out of a file you have.

    python3 hp35s/tools/firmware.py FILE OUT.bin [33s]

FILE may be the 256 KB image itself, the 278,464-byte memory file of a simulator, or a simulator's model file
(a Windows compound file, "35s.sml"), which holds that memory file as its "MemoryData.bin" stream. Only that stream
is read; nothing in the file is run.
"""
import struct
import sys
from pathlib import Path

ROM_BYTES = 0x40000
MEMORY_BYTES = ROM_BYTES + 0x3FC0
OLE_SIGNATURE = bytes.fromhex("d0cf11e0a1b11ae1")


class NotAnImage(Exception):
    pass


def compound_stream(data, wanted):
    """One stream of a Windows compound file (version 3, 512-byte sectors): by name, or the one that wanted(name, size) picks."""
    if data[:8] != OLE_SIGNATURE:
        raise NotAnImage("not a compound file")
    shift, mini_shift = struct.unpack_from("<HH", data, 30)
    sector, mini_sector = 1 << shift, 1 << mini_shift
    fat_count, first_dir, _, cutoff, first_mini, mini_count, first_difat, difat_count = struct.unpack_from("<8I", data, 44)

    def at(n):
        return (n + 1) * sector

    difat = list(struct.unpack_from("<109I", data, 76))
    while first_difat < 0xFFFFFFFA and difat_count:
        block = struct.unpack_from(f"<{sector // 4}I", data, at(first_difat))
        difat += block[:-1]
        first_difat, difat_count = block[-1], difat_count - 1
    fat = []
    for n in difat[:fat_count]:
        fat += struct.unpack_from(f"<{sector // 4}I", data, at(n))

    def chain(first):
        out, n, seen = [], first, 0
        while n < 0xFFFFFFFA and seen < len(fat) + 1:
            out.append(n)
            n, seen = fat[n], seen + 1
        return out

    def read(first, size, cut, sectors_of=at):
        return b"".join(data[sectors_of(n):sectors_of(n) + cut] for n in chain(first))[:size]

    directory = read(first_dir, 1 << 30, sector)
    entries = []
    for i in range(0, len(directory), 128):
        name_length = struct.unpack_from("<H", directory, i + 64)[0]
        name = directory[i:i + max(0, name_length - 2)].decode("utf-16-le", "replace")
        kind = directory[i + 66]
        start, size = struct.unpack_from("<I", directory, i + 116)[0], struct.unpack_from("<Q", directory, i + 120)[0]
        entries.append((name, kind, start, size))
    for name, kind, start, size in entries:
        if kind == 2 and (wanted(name, size) if callable(wanted) else name == wanted):
            if size >= cutoff:
                return read(start, size, sector)
            mini = read(entries[0][2], entries[0][3], sector)            # the root's stream holds the small ones
            mini_fat = []
            for n in chain(first_mini):
                mini_fat += struct.unpack_from(f"<{sector // 4}I", data, at(n))
            out, n = b"", start
            while n < 0xFFFFFFFA and len(out) < size:
                out += mini[n * mini_sector:(n + 1) * mini_sector]
                n = mini_fat[n]
            return out[:size]
    raise NotAnImage(f"no stream {wanted}")


def image(data, model="35s"):
    """The 256 KB program image out of FILE's bytes; the 33s's is laid out the same and carries its own mark."""
    if data[:8] == OLE_SIGNATURE:
        try:
            data = compound_stream(data, "MemoryData.bin")
        except (IndexError, struct.error, ValueError):
            raise NotAnImage("not a readable compound file") from None
    if len(data) == MEMORY_BYTES:
        data = data[0x3FC0:]
    if len(data) != ROM_BYTES or f"{model.upper()}-OK".encode() not in data or data[0x3FFC:0x3FFE] != b"\x00\xc8":
        raise NotAnImage(f"this is not the HP {model} program image")
    return data


def main():
    if len(sys.argv) not in (3, 4):
        sys.exit(__doc__)
    try:
        Path(sys.argv[2]).write_bytes(image(Path(sys.argv[1]).read_bytes(), *sys.argv[3:]))
    except NotAnImage as error:
        sys.exit(f"{sys.argv[1]}: {error}")


if __name__ == "__main__":
    main()
