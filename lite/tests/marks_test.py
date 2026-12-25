#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The built pages open what version 1.0 saved.

    python3 lite/tests/marks_test.py [--models 20b,prime,...]

A saved calculator opens only on a page with the same mark, a checksum of the core (the Prime's: of its core, firmware
and files). So the cores have to stay as they were in version 1.0, byte for byte. Who has to change one makes the new
page open the states of the old one first (the Prime's is an image of its core's whole memory, which no other core can
take as it is), and then puts the new mark here.
"""
import argparse
import re
import sys
from pathlib import Path

BUILD = Path(__file__).resolve().parents[2] / "build"
MARKS = {"prime": "cb1bfd8de2aab3b6595c03da", "39gii": "3070b15d1f55a363334380ec", "30b": "da4a28afd93fd3b9f1d6af82",
         "20b": "da4a28afd93fd3b9f1d6af82", "10bii": "0a45e8a1d9e5efdaadd74500", "35s": "dafd8fd2fac657e0224cbeb2",
         "33s": "b9ccd39f77cea01ea54c4f18"}
PAGES = {"10bii": "10biiplus"}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--models", default=",".join(MARKS))
    failed = 0
    for model in parser.parse_args().models.split(","):
        page = BUILD / f"{PAGES.get(model, model)}.html"
        marks = set(re.findall(r'"build":"([0-9a-f]{24})"', page.read_text(encoding="utf-8")))
        good = marks == {MARKS[model]}
        failed += not good
        print(f"{'ok  ' if good else 'FAIL'}  {model}: the page has the mark of version 1.0: {' '.join(sorted(marks)) or 'none'}")
    print(f"{failed} FAILED" if failed else "all passed")
    return 1 if failed else 0


sys.exit(main())
