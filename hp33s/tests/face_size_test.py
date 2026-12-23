#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The 33s's faces stay small: what each adds to the page (gzip, then base64, as lite/build.py packs it)."""
import base64
import gzip
import sys
from pathlib import Path

LIMIT = 37_000
good = True
for name in ("33s.face", "33s-wide.face"):
    face = Path(__file__).resolve().parent.parent / "faces" / name
    size = len(base64.b64encode(gzip.compress(face.read_bytes(), compresslevel=9, mtime=0)))
    good &= size <= LIMIT
    print(f"{'ok  ' if size <= LIMIT else 'FAIL'}  {name} takes {size:,} bytes of the page (limit {LIMIT:,})")
sys.exit(0 if good else 1)
