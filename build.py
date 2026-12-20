#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Build one model's page into build/<name>.html.

    python3 build.py prime
    python3 build.py 39gii [--firmware firmware.sb]

With --firmware the 39gII page carries that firmware. The repository holds none;
it is HP's: build such a page only if you may pass it on, and never commit it.
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MODELS = {"prime": "prime", "39gii": "hp39gii"}

if len(sys.argv) < 2 or sys.argv[1] not in MODELS:
    sys.exit(__doc__.strip())
sys.exit(subprocess.run([sys.executable, str(ROOT / MODELS[sys.argv[1]] / "build.py"), *sys.argv[2:]]).returncode)
