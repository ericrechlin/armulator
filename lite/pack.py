#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Put every model's page into one ZIP, build/modern-emulators-VERSION-lite.zip, the web site into
build/modern-emulators-VERSION-site.zip, or the sources into build/modern-emulators-VERSION-source.zip.

    python3 lite/pack.py                         builds the seven pages, then packs them
    python3 lite/pack.py --built                 packs the pages that are in build/ already
    python3 lite/pack.py --site                  the same for the web site (build/site/)
    python3 lite/pack.py --site --built
    python3 lite/pack.py --source                the sources; builds nothing

The pages' ZIP holds one folder with the pages, README.txt, the license and
SHA256SUMS over all of them; the site's holds what goes into a folder of the web
server, and a README.txt; the
sources' holds one folder with every file of the last commit. Every
file has the date and time of its last change (lite/times.py), so the same pages
give the same ZIP. A page that asks for its firmware is never packed: without
a page for every model there is no ZIP. The Prime needs HP's files first
(prime/tools/fetch-hp-files.py). --rom33s FILE takes your copy of the 33s's
firmware instead of fetching it.
"""
import argparse
import hashlib
import io
import json
import struct
import subprocess
import sys
import tarfile
import time
import zipfile
from pathlib import Path

import times

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "build"
VERSION = "1.1"
NAME = f"modern-emulators-{VERSION}"
FOLDER = "modern-emulators-lite"   # without the version: a page's saved calculator belongs to the folder it is in
# the model as build.py knows it, and the page it writes
PAGES = {"prime": "prime.html", "39gii": "39gii.html", "35s": "35s.html", "33s": "33s.html",
         "30b": "30b.html", "20b": "20b.html", "10bii": "10biiplus.html"}


def write(output, files, folder=""):
    """Write the ZIP `output`. files: by name, the bytes, the time of the last change and, for a program, its mode."""
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, (data, changed, *mode) in sorted(files.items()):
            # A ZIP's own time has no zone and steps of two seconds; the extra field after it has the exact one.
            entry = zipfile.ZipInfo(folder + name, time.gmtime(changed)[:6])
            entry.extra = struct.pack("<HHBi", 0x5455, 5, 1, changed)
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = (0o100000 | (mode[0] if mode else 0o644)) << 16
            entry.create_system = 3
            archive.writestr(entry, data)
    print(f"{hashlib.sha256(output.read_bytes()).hexdigest()}  {output.name} ({output.stat().st_size:,} bytes)")


def readme(kind):
    name = f"lite/readme/{kind}.txt"
    return (ROOT / name).read_bytes(), times.newest(name)


def pack(folder, output):
    """Write the ZIP `output` from the pages in `folder`."""
    missing = [model for model in PAGES if not (folder / PAGES[model]).is_file()]
    if missing:
        sys.exit(f"No page in {folder.name}/ for: {', '.join(missing)}")
    files = {name: ((folder / name).read_bytes(), times.page(model)) for model, name in PAGES.items()}
    files["LICENSE"] = ((ROOT / "LICENSE").read_bytes(), times.newest("LICENSE"))
    files["README.txt"] = readme("lite")
    sums = "".join(f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, (data, _) in sorted(files.items()))
    files["SHA256SUMS"] = (sums.encode(), max(changed for _, changed in files.values()))
    print(sums, end="")
    write(output, files, f"{FOLDER}/")


def pack_site(folder, output):
    """Write the ZIP `output` from the web site in `folder`."""
    changed = {"index.html": times.site_index(PAGES), "site.js": times.newest("site/site.js"), "LICENSE": times.newest("LICENSE"),
               **{f"models/{model}.json": times.site_model(model) for model in PAGES}}
    there = {path.relative_to(folder).as_posix(): path.read_bytes() for path in folder.rglob("*") if path.is_file()}
    if set(there) != set(changed):
        sys.exit(f"Not as the site is built: {', '.join(sorted(set(there) ^ set(changed)))}")
    # A model's own files are its core and its firmware.
    asking = [model for model in PAGES if not [
        name for name in json.loads(there[f"models/{model}.json"])["payload"]["files"] if "/" not in name and not name.endswith(".wasm")]]
    if asking:
        sys.exit(f"Built without firmware: {', '.join(asking)}")
    write(output, {**{name: (data, changed[name]) for name, data in there.items()}, "README.txt": readme("site")})


def pack_source(output, root=ROOT):
    """Write the ZIP `output` from every file of the last commit."""
    times.newest(".", root=root)   # says so if there is no history
    archive = subprocess.run(["git", "-C", str(root), "archive", "--format=tar", "HEAD"], check=True, capture_output=True).stdout
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        files = {entry.name: (tar.extractfile(entry).read(), times.newest(f":(literal){entry.name}", root=root),
                              0o755 if entry.mode & 0o100 else 0o644) for entry in tar if entry.isfile()}
    write(output, files, f"{NAME}/")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    kind = parser.add_mutually_exclusive_group()
    kind.add_argument("--site", action="store_true", help="the web site instead of the single pages")
    kind.add_argument("--source", action="store_true", help="the sources instead of the single pages")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--rom33s", type=Path, help="your copy of the 33s's firmware, instead of fetching it")
    source.add_argument("--built", action="store_true", help="build nothing")
    arguments = parser.parse_args()
    if arguments.source:
        OUT.mkdir(exist_ok=True)
        pack_source(OUT / f"{NAME}-source.zip")
        return
    if not arguments.built:
        for model in ["site"] if arguments.site else PAGES:
            given = ["--rom33s", str(arguments.rom33s.resolve())] if arguments.rom33s and model in ("33s", "site") else []
            subprocess.run([sys.executable, str(ROOT / "build.py"), model, *given], check=True)
    if arguments.site:
        pack_site(OUT / "site", OUT / f"{NAME}-site.zip")
    else:
        pack(OUT, OUT / f"{NAME}-lite.zip")


if __name__ == "__main__":
    main()
