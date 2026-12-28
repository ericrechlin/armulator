#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Check the built pages against the cores tested with saved calculators.

    python3 lite/tests/marks_test.py [--models 20b,prime,...]

Change a mark only after testing browser saves and files made by the released pages.
The Prime saves a raw memory image. Its core, firmware and disks must stay identical.
"""
import argparse
import base64
import gzip
import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build import OUT, payload_of  # noqa: E402

RELEASED = {"prime": "cb1bfd8de2aab3b6595c03da", "39gii": "3070b15d1f55a363334380ec", "30b": "da4a28afd93fd3b9f1d6af82",
            "20b": "da4a28afd93fd3b9f1d6af82", "10bii": "0a45e8a1d9e5efdaadd74500", "35s": "dafd8fd2fac657e0224cbeb2",
            "33s": "b9ccd39f77cea01ea54c4f18"}
# Only these four have new cores that read their own 1.0 data formats.
MARKS = {**RELEASED, "39gii": "ed66a0dbb8a6e92022b3e08c", "10bii": "7c46b41bb11587f225b6ab10",
         "35s": "f88cad707ca0b6da93d0774a", "33s": "a1b80497437d7f3dce981e4f"}
MARKS["17b"] = "65c36193331302c79f53ba93"   # reads saves from the first 1.1 as well
MARKS["300s"] = MARKS["300splus"] = "8e0598e0b53a8175d7d46720"
PAGES = {"10bii": "10biiplus", "17b": "17biiplus"}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--models", default=",".join(m for m in MARKS if m in RELEASED or (OUT / f"{PAGES.get(m, m)}.html").exists()))
    failed = 0
    for model in parser.parse_args().models.split(","):
        page = OUT / f"{PAGES.get(model, model)}.html"
        payload = payload_of(page.read_text(encoding="utf-8"))
        names = ["core.wasm", "firmware.elf", "disk.bin"] if model == "prime" else ["core.wasm"]
        digest = hashlib.sha256()
        for name in names:
            digest.update(gzip.decompress(base64.b64decode(payload["files"][name])))
        actual = digest.hexdigest()[:24]
        good = actual == payload["build"] == MARKS[model]
        failed += not good
        print(f"{'ok  ' if good else 'FAIL'}  {model}: core {actual}, page {payload['build']}, expected {MARKS[model]}")
    print(f"{failed} FAILED" if failed else "all passed")
    return 1 if failed else 0


sys.exit(main())
