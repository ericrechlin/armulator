#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Build the page as a fresh export of the sources would, and drop a file on it.

    python3 page/test_fresh.py [chromium] [firefox]

The copy holds the tracked files and HP's files only: no empty folders, which
neither git nor an archive keeps. Takes a full build.
"""
import asyncio
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.async_api import async_playwright

sys.dont_write_bytecode = True
from test import FAILURES, check  # noqa: E402
from test_drop import drop  # noqa: E402
from test_files import Files2  # noqa: E402
from test_lastcalc import attach  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
HP_FILES = tuple("prime/" + name for name in
                 ("firmware/armfir.elf", "workspace/A/dummy.DAT", "workspace/A/WINDOW/SYSTEM/SDKLIB.DLL"))


def export(target):
    tracked = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True).stdout
    for name in [*tracked.decode().split("\0"), *HP_FILES]:
        if name and (ROOT / name).is_file():
            (target / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / name, target / name)


async def session(playwright, name, page, work):
    print(f"== {name}", flush=True)
    calc = Files2(name, None)
    calc.context = await getattr(playwright, name).launch_persistent_context(
        str(work / f"profile-{name}"), viewport={"width": 900, "height": 950}, offline=True)
    await attach(calc, page)
    await drop(calc, ["FRESH"], "#stage-area")
    # The list may wait to be looked at before it is sent.
    end = asyncio.get_running_loop().time() + 120
    while await calc.state() not in ("review", "done") and asyncio.get_running_loop().time() < end:
        await asyncio.sleep(.3)
    if await calc.state() == "review":
        await calc.page.locator("#load-send").click()
    await calc.wait_state("done", 120)
    result = await calc.text("#load-result")
    check("a file dropped on the calculator is stored", "1 stored" in result, result.replace("\n", " | "))
    await calc.saved()
    stored = {path.rsplit("\\", 1)[-1].lower() for path in await calc.disk()}
    check("and is on the calculator's drive", "fresh.hpprgm" in stored, str(sorted(stored))[:200])
    check("no page errors", not calc.errors, "; ".join(calc.errors[:3]))
    await calc.context.close()


async def main():
    with tempfile.TemporaryDirectory() as temporary:
        work = Path(temporary)
        copy = work / "export"
        export(copy)
        check("the export has no C folder", not (copy / "prime/workspace/C").exists())
        subprocess.run([sys.executable, str(copy / "build.py"), "prime"], cwd=copy, check=True)
        async with async_playwright() as playwright:
            for name in sys.argv[1:] or ["chromium", "firefox"]:
                await session(playwright, name, copy / "build/prime.html", work)
    if FAILURES:
        print(f"{len(FAILURES)} failed")
        sys.exit(1)
    print("all passed")


if __name__ == "__main__":
    asyncio.run(main())
