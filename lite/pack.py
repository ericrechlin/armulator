#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Put every model's page into one ZIP: build/modern-emulators-lite.zip.

    python3 lite/pack.py --rom33s FILE      builds the seven pages, then packs them
    python3 lite/pack.py --built            packs the pages that are in build/ already

The ZIP holds one folder with the pages, the license and SHA256SUMS over all of
them. The same pages give the same ZIP. A page that asks for its firmware
(NAME-nofw.html) is never packed: without a page for every model there is no ZIP.
The Prime needs HP's files first (prime/tools/fetch-hp-files.py).
"""
import argparse
import hashlib
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "build"
FOLDER = "modern-emulators-lite"
# the model as build.py knows it, and the page it writes
PAGES = {"prime": "prime.html", "39gii": "39gii.html", "35s": "35s.html", "33s": "33s.html",
         "30b": "30b.html", "20b": "20b.html", "10bii": "10biiplus.html"}


def pack(folder, output):
    """Write the ZIP `output` from the pages in `folder`."""
    missing = [model for model in PAGES if not (folder / PAGES[model]).is_file()]
    if missing:
        sys.exit(f"No page in {folder.name}/ for: {', '.join(missing)}")
    files = {name: (folder / name).read_bytes() for name in PAGES.values()}
    files["LICENSE"] = (ROOT / "LICENSE").read_bytes()
    sums = "".join(f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in sorted(files.items()))
    files["SHA256SUMS"] = sums.encode()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, data in sorted(files.items()):
            entry = zipfile.ZipInfo(f"{FOLDER}/{name}", (2026, 1, 1, 0, 0, 0))   # no clock: the same pages, the same ZIP
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = 0o100644 << 16
            entry.create_system = 3
            archive.writestr(entry, data)
    print(sums, end="")
    print(f"{hashlib.sha256(output.read_bytes()).hexdigest()}  {output.name} ({output.stat().st_size:,} bytes)")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--rom33s", type=Path, help="the 33s's firmware, which no build fetches")
    source.add_argument("--built", action="store_true", help="build nothing")
    arguments = parser.parse_args()
    if not arguments.built:
        for model in PAGES:
            given = ["--rom33s", str(arguments.rom33s.resolve())] if model == "33s" else []
            subprocess.run([sys.executable, str(ROOT / "build.py"), model, *given], check=True)
    pack(OUT, OUT / f"{FOLDER}.zip")


if __name__ == "__main__":
    main()
