#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Check the pages before they are passed on.

    python3 check.py [prime|39gii] [--firmware firmware.sb]

Builds, runs the cores' tests and the pages' tests, builds again from a fresh
clone, and looks through the sources for names and paths of the person building.
--firmware is the 39gII's; without it the tests that start that calculator are
skipped. What is committed is what the fresh clone builds.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "lite"))
import build as lite  # noqa: E402

PRIME_TESTS = ("test", "test_dpad", "test_drop", "test_files", "test_labels", "test_compact", "test_touch",
               "test_held", "test_carry", "test_paste", "test_wheel", "test_fresh")
HP_FILES = ("prime/firmware/armfir.elf", "prime/workspace/A")
failed = []


def step(name, *command, cwd=ROOT, env=None):
    print(f"\n=== {name}", flush=True)
    result = subprocess.run([str(part) for part in command], cwd=cwd, env=env)
    if result.returncode:
        failed.append(name)
    return not result.returncode


def private():
    print("\n=== names and paths", flush=True)
    words = lite.private_text().pattern.split(b"|")
    # Only the person's names: the sources mention /tmp and the like for good reasons.
    names = [word for word in words if b"/" not in word and b"\\" not in word]
    pattern = re.compile(b"|".join([rb"/home/(?!web_user)\w+/", rb"/Users/\w+/", *names]), re.I)
    tracked = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True).stdout
    messages = subprocess.run(["git", "log", "--format=%B%an %ae %cn %ce"], cwd=ROOT, check=True,
                              capture_output=True).stdout
    found = [name for name in tracked.decode().split("\0")
             if name and pattern.search((ROOT / name).read_bytes())]
    if pattern.search(messages):
        found.append("(commit messages or authors)")
    if found:
        print("\n".join(found))
        failed.append("names and paths")


def fresh_clone(models, firmware):
    """Git keeps no empty folder and nothing ignored: the build must not need either."""
    with tempfile.TemporaryDirectory() as work:
        copy = Path(work) / "armulator"
        if not step("clone", "git", "clone", "-q", ROOT, copy):
            return
        for model in models:
            if model == "prime":
                for name in HP_FILES:
                    copying = shutil.copytree if (ROOT / name).is_dir() else shutil.copy
                    copying(ROOT / name, copy / name, **({"dirs_exist_ok": True} if (ROOT / name).is_dir() else {}))
            step(f"build {model} from a fresh clone", sys.executable, copy / "build.py", model, cwd=copy)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("model", nargs="?", choices=("prime", "39gii"))
    parser.add_argument("--firmware", type=Path)
    arguments = parser.parse_args()
    models = [arguments.model] if arguments.model else ["prime", "39gii"]
    firmware = arguments.firmware and arguments.firmware.resolve()

    private()
    if "prime" in models and step("build prime", sys.executable, "build.py", "prime"):
        step("prime core tests", "cargo", "test", "--offline", "--release", cwd=ROOT / "prime")
        for name in PRIME_TESTS:
            step(f"prime {name}", sys.executable, f"prime/page/{name}.py")
    if "39gii" in models and step("build 39gii", sys.executable, "build.py", "39gii"):
        env = dict(os.environ, **({"FIRMWARE": str(firmware)} if firmware else {}))
        step("39gii core tests", "cargo", "test", "--offline", "--release", cwd=ROOT / "hp39gii/core", env=env)
        given = ["--firmware", firmware] if firmware else []
        step("39gii page", sys.executable, "hp39gii/tests/page_test.py", *given)
        if firmware:
            step("39gii keyboard", sys.executable, "hp39gii/tests/keyboard_test.py", "build/39gii.html", firmware)
    fresh_clone(models, firmware)

    print(f"\nFAILED: {', '.join(failed)}" if failed else "\nAll checks passed.")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
