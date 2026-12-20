#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Put HP's files where the build and the tests look for them.

    python3 tools/fetch-hp-files.py              # download (once), check, unpack
    python3 tools/fetch-hp-files.py --from FILE  # use a copy of HP's zip you already have
    python3 tools/fetch-hp-files.py --check      # only say whether the files are in place

The files are Hewlett-Packard's and are not in this repository. They come from HP's own
firmware download (version 2.4.2 of 2026/09/09, a zip on hpcalc.org): its PRIME_APP.DAT is a
FAT16 disk image that holds the calculator's firmware (programs/misc/armfir.elf) and two files
of its system disk (WINDOW/SYSTEM/SDKLIB.DLL and programs/misc/armfir.dat, which the firmware
reads as A:\\dummy.DAT). This tool

  1. downloads the zip once (honest user agent) into a cache folder outside the
     repository ($XDG_CACHE_HOME/prime-web, or ~/.cache/prime-web) and keeps it. HP moves
     its files to another folder on hpcalc.org when a newer release comes out, so the
     addresses it has had are tried in turn and the SHA-256 decides,
  2. checks the SHA-256 of the zip,
  3. reads the disk image's directory and takes the three files out by name,
  4. checks the SHA-256 of each, and keeps them in the cache too,
  5. writes them to firmware/armfir.elf, workspace/A/dummy.DAT and
     workspace/A/WINDOW/SYSTEM/SDKLIB.DLL, which git ignores.

Nothing in the zip is run. Only the Python standard library is used.
"""
import argparse
import hashlib
import os
import shutil
import struct
import sys
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

USER_AGENT = "prime-web-fetch-hp-files/1 (Python urllib; one download, kept in a local cache)"
ZIP_NAME = "HP_Prime_Calculator_Firmware_20260909.zip"
# Where the zip has been, newest address first; the hash below decides, not the address.
URLS = [
    "https://www.hpcalc.org/prime/pc/" + ZIP_NAME,
    "https://www.hpcalc.org/historical/" + ZIP_NAME,
]
ZIP_SHA256 = "36ce8bfa87ab887cfcebe188c881ac73b4214e0db5ab839b350a2498262b7367"

IMAGE = "PRIME_APP.DAT"   # inside the zip
FAT_START = 0x2000        # the FAT16 volume starts here in the image
# (path in the disk image, where it goes in the checkout, SHA-256)
FILES = [
    ("programs/misc/armfir.elf", "firmware/armfir.elf",
     "ad9779ff72db39fe4e9977ce7c4324f39aad1bb00c849c0aab067dc5bfc2fb39"),
    ("programs/misc/armfir.dat", "workspace/A/dummy.DAT",
     "cf50aa599e236a10d24761f15217c5c97473603f208fb4ba14b4cd84c36b8edf"),
    ("WINDOW/SYSTEM/SDKLIB.DLL", "workspace/A/WINDOW/SYSTEM/SDKLIB.DLL",
     "6291464f2a58b5f185f9295eb9c432b759ffa8d81bf005f756008ea0ab4824ba"),
]
# The calculator's user disk starts empty: the firmware writes its own files there.
EMPTY_DIRS = ["workspace/C"]


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def in_place():
    return all((ROOT / dest).is_file() and sha256_file(ROOT / dest) == want for _, dest, want in FILES)


def cache_dir():
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / "prime-web"


def download(target):
    """Try each address in turn; what came must have the zip's hash."""
    part = target.with_suffix(".part")
    errors = []
    for url in URLS:
        print(f"downloading {url}")
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(request, timeout=60) as response, open(part, "wb") as out:
                shutil.copyfileobj(response, out)
        except (urllib.error.URLError, OSError) as error:
            part.unlink(missing_ok=True)
            errors.append(f"{url}: {error}")
            continue
        if sha256_file(part) != ZIP_SHA256:
            part.unlink(missing_ok=True)
            errors.append(f"{url}: not the file this version expects (hash differs)")
            continue
        part.replace(target)
        return
    sys.exit("Could not download HP's firmware:\n  " + "\n  ".join(errors) + "\n"
             "This computer may be offline, or HP's file has moved. Download the file in a browser and run:\n"
             f"  python3 tools/fetch-hp-files.py --from /path/to/{ZIP_NAME}")


class Fat16:
    """Read-only FAT16 (long names understood), enough to find a file by its path."""

    def __init__(self, image, start):
        v = self.v = memoryview(image)[start:]
        (self.bps, self.spc, reserved, nfats, root_entries, total16,
         _media, self.spf) = struct.unpack("<HBHBHHBH", v[11:24])
        if v[510:512] != b"\x55\xaa" and v[0x36:0x3b] != b"FAT16":
            raise ValueError("not a FAT16 volume")
        if self.bps != 512 or self.spc == 0 or nfats == 0 or root_entries == 0:
            raise ValueError("not the disk layout this tool knows")
        self.fat_offset = reserved * self.bps
        self.root_offset = (reserved + nfats * self.spf) * self.bps
        self.data_offset = self.root_offset + root_entries * 32
        self.root_size = root_entries * 32
        self.cluster_bytes = self.spc * self.bps
        raw = bytes(v[self.fat_offset:self.fat_offset + self.spf * self.bps])
        self.fat = struct.unpack("<%dH" % (len(raw) // 2), raw)

    def chain(self, cluster):
        seen = 0
        while 2 <= cluster < 0xFFF0:
            yield cluster
            cluster = self.fat[cluster]
            seen += 1
            if seen > len(self.fat):
                raise ValueError("loop in a cluster chain")

    def read_chain(self, cluster):
        parts = []
        for c in self.chain(cluster):
            o = self.data_offset + (c - 2) * self.cluster_bytes
            parts.append(bytes(self.v[o:o + self.cluster_bytes]))
        return b"".join(parts)

    @staticmethod
    def entries(raw):
        """Yield (name, short name, attributes, first cluster, size) of a directory."""
        pieces = []
        for i in range(0, len(raw), 32):
            e = raw[i:i + 32]
            if e[0] == 0:
                return
            if e[0] == 0xE5:
                pieces = []
                continue
            if e[11] == 0x0F:
                pieces.insert(0, e[1:11] + e[14:26] + e[28:32])
                continue
            if e[11] & 0x08:
                pieces = []
                continue
            short = e[:8].decode("latin-1").rstrip()
            ext = e[8:11].decode("latin-1").rstrip()
            short = short + ("." + ext if ext else "")
            long_name = None
            if pieces:
                long_name = b"".join(pieces).decode("utf-16le").split("\0")[0]
            pieces = []
            cluster, size = struct.unpack("<HI", e[26:32])
            yield long_name or short, short, e[11], cluster, size

    def read(self, path):
        raw = bytes(self.v[self.root_offset:self.root_offset + self.root_size])
        parts = path.split("/")
        for depth, part in enumerate(parts):
            found = None
            for name, short, attr, cluster, size in self.entries(raw):
                if part.lower() in (name.lower(), short.lower()):
                    found = (attr, cluster, size)
                    break
            if found is None:
                raise FileNotFoundError(path)
            attr, cluster, size = found
            if depth < len(parts) - 1:
                if not attr & 0x10:
                    raise FileNotFoundError(path)
                raw = self.read_chain(cluster)
            else:
                if attr & 0x10:
                    raise FileNotFoundError(path)
                return self.read_chain(cluster)[:size]


def extract(archive):
    """The three files, checked, as {destination: bytes}."""
    with zipfile.ZipFile(archive) as z:
        if IMAGE not in z.namelist():
            sys.exit(f"{archive} has no {IMAGE}")
        image = z.read(IMAGE)
    try:
        volume = Fat16(image, FAT_START)
    except (ValueError, struct.error) as error:
        sys.exit(f"{IMAGE} is not laid out as expected: {error}")
    out = {}
    for path, dest, want in FILES:
        try:
            data = volume.read(path)
        except (FileNotFoundError, ValueError) as error:
            sys.exit(f"{IMAGE} has no {path} ({error})")
        if sha256_bytes(data) != want:
            sys.exit(f"{path} in {IMAGE} is not the file this version expects\n"
                     f"  expected {want}\n  got      {sha256_bytes(data)}")
        out[dest] = data
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="source", type=Path, help="a copy of HP's zip on this computer")
    ap.add_argument("--check", action="store_true", help="only report whether the files are in place")
    ap.add_argument("--force", action="store_true", help="unpack again even if the files are in place")
    args = ap.parse_args()

    if args.check:
        if in_place():
            print("HP files: in place")
            return
        sys.exit("HP files: missing or different. Run: python3 tools/fetch-hp-files.py")
    if in_place() and not args.force:
        for d in EMPTY_DIRS:
            (ROOT / d).mkdir(parents=True, exist_ok=True)
        print("HP files: already in place")
        return

    cache = cache_dir()
    files_cache = cache / ("files-" + ZIP_SHA256[:16])
    data = None
    if not args.source and files_cache.is_dir():
        try:
            data = {dest: (files_cache / dest.replace("/", "_")).read_bytes() for _, dest, _ in FILES}
            if any(sha256_bytes(data[dest]) != want for _, dest, want in FILES):
                data = None
        except OSError:
            data = None
    if data is None:
        if args.source:
            archive = args.source
            if not archive.is_file():
                sys.exit(f"{archive}: no such file")
        else:
            archive = cache / ZIP_NAME
            archive.parent.mkdir(parents=True, exist_ok=True)
            if not archive.is_file() or sha256_file(archive) != ZIP_SHA256:
                download(archive)
            print(f"using {archive}")
        got = sha256_file(archive)
        if got != ZIP_SHA256:
            sys.exit(f"{archive} is not the file this version expects.\n"
                     f"  expected {ZIP_SHA256}\n  got      {got}")
        data = extract(archive)
        if not args.source:
            files_cache.mkdir(parents=True, exist_ok=True)
            for dest, blob in data.items():
                (files_cache / dest.replace("/", "_")).write_bytes(blob)

    for _, dest, _ in FILES:
        target = ROOT / dest
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data[dest])
        print(f"  {dest}")
    for d in EMPTY_DIRS:
        (ROOT / d).mkdir(parents=True, exist_ok=True)
    if not in_place():
        sys.exit("The files were written but do not check out; something changed them.")
    print("HP files: in place")


if __name__ == "__main__":
    main()
