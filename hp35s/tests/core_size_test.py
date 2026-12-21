#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The core's share of the page stays small: core.wasm as it is embedded (gzip, then base64) is at most 30 KB.
It was 27 KB, then one use of Rust's float formatting and parsing made it 66 KB. Run after `build.py 35s`, or after
`build.py 33s` with the argument 33s."""
import base64
import gzip
import sys
from pathlib import Path

LIMIT = 30_000
model = sys.argv[1] if len(sys.argv) > 1 else "35s"
wasm = Path(__file__).resolve().parents[2] / f"hp{model}/target/page/wasm32-unknown-unknown/release/core35s.wasm"
size = len(base64.b64encode(gzip.compress(wasm.read_bytes(), compresslevel=9, mtime=0)))
print(f"core.wasm in the page: {size:,} bytes (limit {LIMIT:,})")
sys.exit(0 if size <= LIMIT else 1)
