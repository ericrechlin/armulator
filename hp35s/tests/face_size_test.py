#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The 35s face stays small: what it adds to the page (gzip, then base64, as lite/build.py packs it)."""
import base64
import gzip
import sys
from pathlib import Path

LIMIT = 45_000
size = len(base64.b64encode(gzip.compress((Path(__file__).resolve().parent.parent / "faces/35s.face").read_bytes(),
                                          compresslevel=9, mtime=0)))
good = size <= LIMIT
print(f"{'ok  ' if good else 'FAIL'}  35s.face takes {size:,} bytes of the page (limit {LIMIT:,})")
sys.exit(0 if good else 1)
