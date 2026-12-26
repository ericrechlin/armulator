#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Build one model's page into build/<name>.html.

    python3 build.py prime
    python3 build.py 39gii [--firmware firmware.sb]
    python3 build.py 30b [--rom HP30B.bin]
    python3 build.py 20b [--rom HP20B.bin]
    python3 build.py 10bii [--rom FILE]
    python3 build.py 35s [--firmware FILE]
    python3 build.py 33s [--rom33s FILE]
    python3 build.py 17b [--rom FILE]
    python3 build.py 300s [--rom FILE]
    python3 build.py 300splus [--rom FILE]
    python3 build.py site [--models 30b,35s,...] [--rom17b FILE] [--rom300s FILE] [--rom300splus FILE]

Each page carries its calculator's firmware, which the build fetches from hpcalc.org (the
Prime's: prime/tools/fetch-hp-files.py), or takes from the option shown. The repository holds none, and none may be committed.
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MODELS = {"prime": "prime", "39gii": "hp39gii", "30b": "hp30b", "20b": "hp30b", "10bii": "hp10bii", "35s": "hp35s", "33s": "hp35s", "17b": "hp17b", "300s": "hp300s", "300splus": "hp300s", "site": "site"}

if len(sys.argv) < 2 or sys.argv[1] not in MODELS:
    sys.exit(__doc__.strip())
sys.exit(subprocess.run([sys.executable, str(ROOT / MODELS[sys.argv[1]] / "build.py"), *sys.argv[2:], *(["--model", sys.argv[1]] if sys.argv[1] in ("20b", "33s", "300splus") else [])]).returncode)
