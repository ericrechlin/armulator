#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Put every model's page into one ZIP, build/modern-emulators-VERSION-lite.zip, the web site into
build/modern-emulators-VERSION-site.zip, or the sources into build/modern-emulators-VERSION-source.zip.

    python3 lite/pack.py                         builds the ten pages, then packs them
    python3 lite/pack.py --built                 packs the pages that are in build/ already
    python3 lite/pack.py --site                  the same for the web site (build/site/)
    python3 lite/pack.py --site --built
    python3 lite/pack.py --source                the sources; builds nothing

The pages' ZIP holds one folder with the pages, README.txt, the license and
SHA256SUMS over all of them; the site's holds what goes into a folder of the web
server, with a README.txt and SHA256SUMS too; the
sources' holds one folder with every file of the last commit. Every
file has the date and time of its last change (lite/times.py), so the same pages
give the same ZIP. A page that asks for its firmware is never packed: without
a page for every model there is no ZIP. The Prime needs HP's files first
(prime/tools/fetch-hp-files.py). --rom33s FILE, --rom17b FILE, --rom300s FILE and
--rom300splus FILE take your copy of that firmware instead of fetching it.
"""
import argparse
import hashlib
import io
import json
import re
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
DIGITS = 16   # of the sum in the names of the web site's files
FOLDER = "modern-emulators-lite"   # without the version: a page's saved calculator belongs to the folder it is in
# the model as build.py knows it, and the page it writes
PAGES = {"prime": "prime.html", "39gii": "39gii.html", "35s": "35s.html", "33s": "33s.html",
         "300s": "300s.html", "300splus": "300splus.html",
         "30b": "30b.html", "20b": "20b.html", "17b": "17biiplus.html", "10bii": "10biiplus.html"}
# These take your copy of the firmware as --rom<model>.
ROMS = {"17b": "HP 17bII+", "300s": "HP SmartCalc 300s", "300splus": "HP 300s+"}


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


def listing(files):
    """SHA256SUMS: every file with its sum, as new as the newest of them."""
    sums = "".join(f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, (data, _) in sorted(files.items()))
    return sums.encode(), max(changed for _, changed in files.values())


def pack(folder, output):
    """Write the ZIP `output` from the pages in `folder`."""
    missing = [model for model in PAGES if not (folder / PAGES[model]).is_file()]
    if missing:
        sys.exit(f"No page in {folder.name}/ for: {', '.join(missing)}")
    files = {name: ((folder / name).read_bytes(), times.page(model)) for model, name in PAGES.items()}
    files["LICENSE"] = ((ROOT / "LICENSE").read_bytes(), times.newest("LICENSE"))
    files["README.txt"] = readme("lite")
    files["SHA256SUMS"] = listing(files)
    print(files["SHA256SUMS"][0].decode(), end="")
    write(output, files, f"{FOLDER}/")


def named(index):
    """The files that the web site's page names: its script, and each model's file by model."""
    script = re.search(r'<script src="(site-[0-9a-f]+[.]js)"', index)
    models = re.search(r"const SITE_MODELS = (.*);</script>", index)
    if not script or not models:
        sys.exit("index.html does not name its files.")
    return script[1], {model["id"]: model["file"] for model in json.loads(models[1])}


def install_files():
    """Website icons and manifest, each with its content hash. Stamp the icons first."""
    def asset(name, data):
        path = Path(name)
        return f"{path.stem}-{hashlib.sha256(data).hexdigest()[:DIGITS]}{path.suffix}", data

    folder = ROOT / "site"
    manifest = json.loads((folder / "app.webmanifest").read_bytes())
    files = {}
    for icon in manifest["icons"]:
        name = icon["src"]
        files[name] = asset(name, (folder / name).read_bytes())
        icon["src"] = files[name][0]
    files["app.webmanifest"] = asset("app.webmanifest", (json.dumps(manifest, indent=2) + "\n").encode())
    apple = "apple-touch-icon.png"
    files[apple] = asset(apple, (folder / apple).read_bytes())
    return files


def pack_site(folder, output):
    """Write the ZIP `output` from the web site in `folder`."""
    there = {path.relative_to(folder).as_posix(): path.read_bytes() for path in folder.rglob("*") if path.is_file()}
    if "index.html" not in there:
        sys.exit(f"No index.html in {folder.name}/")
    index = there["index.html"].decode()
    script, models = named(index)
    expected = set(PAGES)
    changed = {"index.html": times.site_index(expected), script: times.newest("site/site.js"),
               "LICENSE": times.newest("LICENSE", "site/build.py", "hp10bii/NOTICE", "site/printer/NOTICE"),
               **{file: times.site_model(model) for model, file in models.items() if model in expected}}
    install = install_files()
    for source, (name, data) in install.items():
        if there.get(name) != data or (source in ("app.webmanifest", "apple-touch-icon.png") and f'href="{name}"' not in index):
            sys.exit(f"Missing or incorrect installation file: {name}")
        changed[name] = times.newest("site/" + source)
    manifest = install["app.webmanifest"][0]
    changed[manifest] = max(times.newest("lite/pack.py"), *(changed[name] for source, (name, _) in install.items()
                                                          if source != "apple-touch-icon.png"))
    if set(there) != set(changed) or set(models) != expected:
        sys.exit(f"Not as the site is built: {', '.join(sorted(set(there) ^ set(changed) | set(models) ^ expected))}")
    # The sum in a name keeps a browser from mixing versions, so it must be the file's.
    for name, stem in ((script, "site"), *((file, f"models/{model}") for model, file in models.items())):
        if name != f"{stem}-{hashlib.sha256(there[name]).hexdigest()[:DIGITS]}{Path(name).suffix}":
            sys.exit(f"The name of {name} is not that of its content.")
    # A model's own files are its core and its firmware.
    asking = [model for model in models if not [
        name for name in json.loads(there[models[model]])["payload"]["files"] if "/" not in name and not name.endswith(".wasm")]]
    if asking:
        sys.exit(f"Built without firmware: {', '.join(asking)}")
    files = {**{name: (data, changed[name]) for name, data in there.items()}, "README.txt": readme("site")}
    files["SHA256SUMS"] = listing(files)
    write(output, files)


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
    for name, title in ROMS.items():
        parser.add_argument("--rom" + name, type=Path, help=f"your copy of the {title} firmware")
    arguments = parser.parse_args()
    roms = {m: path for m in ROMS if (path := getattr(arguments, "rom" + m))}
    if roms and (arguments.source or arguments.built):
        parser.error("--rom" + next(iter(roms)) + " is for building")
    if arguments.source:
        OUT.mkdir(exist_ok=True)
        pack_source(OUT / f"{NAME}-source.zip")
        return
    if not arguments.built:
        for model in ["site"] if arguments.site else PAGES:
            given = ["--rom33s", str(arguments.rom33s.resolve())] if arguments.rom33s and model in ("33s", "site") else []
            for name, path in roms.items():
                if model in (name, "site"):
                    given += ["--rom" + name if model == "site" else "--rom", str(path.resolve())]
            subprocess.run([sys.executable, str(ROOT / "build.py"), model, *given], check=True)
    if arguments.site:
        pack_site(OUT / "site", OUT / f"{NAME}-site.zip")
    else:
        pack(OUT, OUT / f"{NAME}-lite.zip")


if __name__ == "__main__":
    main()
