#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The ZIP with every page: what is in it, its sums, and that the same pages give the same ZIP."""
import contextlib
import hashlib
import io
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pack  # noqa: E402

failed = []


def check(name, good):
    print(f"{'ok  ' if good else 'FAIL'}  {name}")
    if not good:
        failed.append(name)


with tempfile.TemporaryDirectory() as work, contextlib.redirect_stdout(io.StringIO()) as said:
    work = Path(work)
    for name in pack.PAGES.values():
        (work / name).write_text(f"page {name}\n" * 50)
    pack.pack(work, work / "one.zip")
    pack.pack(work, work / "two.zip")
    (work / "33s.html").rename(work / "33s-nofw.html")
    try:
        pack.pack(work, work / "three.zip")
        refused = ""
    except SystemExit as stop:
        refused = str(stop)
    same = (work / "one.zip").read_bytes() == (work / "two.zip").read_bytes()
    with zipfile.ZipFile(work / "one.zip") as archive:
        files = {name.partition("/")[2]: archive.read(name) for name in archive.namelist()}
        folders = {name.partition("/")[0] for name in archive.namelist()}
    third = (work / "three.zip").exists()
check("the seven pages, the license and the sums, in one folder",
      set(files) == {*pack.PAGES.values(), "LICENSE", "SHA256SUMS"} and folders == {pack.FOLDER})
sums = dict(reversed(line.split("  ")) for line in files["SHA256SUMS"].decode().splitlines())
check("the sums are right and leave none out", sums == {name: hashlib.sha256(data).hexdigest() for name, data in files.items() if name != "SHA256SUMS"})
check("the same pages give the same ZIP", same)
check("a missing page is named, and there is no ZIP", "33s" in refused and not third)
sys.exit(bool(failed))
