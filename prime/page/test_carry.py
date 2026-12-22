#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Check that the files on the calculator's drive survive a new build of the page.

    python3 page/test_carry.py [chromium] [firefox] [--old PAGE] [--shots DIR]

The new build takes the old one's place as the same file. Without --old, the old
build is this one under another build number.
"""
import argparse
import asyncio
import re
import sys
import tempfile
from pathlib import Path

from playwright.async_api import async_playwright

sys.dont_write_bytecode = True
from test import FAILURES, PAGE, check  # noqa: E402
from test_drop import drop  # noqa: E402
from test_files import Files2  # noqa: E402
from test_lastcalc import attach, first_run  # noqa: E402

KEPT = "files on its drive"


async def stored(calc):
    return {path.rsplit("\\", 1)[-1].lower() for path in await calc.disk()}


async def session(playwright, name, old, shots):
    print(f"== {name}", flush=True)
    with tempfile.TemporaryDirectory() as work:
        file = Path(work) / "prime.html"
        calc = Files2(name, shots)
        calc.context = await getattr(playwright, name).launch_persistent_context(
            str(Path(work) / "profile"), viewport={"width": 900, "height": 950}, offline=True)

        async def open_page(source):
            file.write_bytes(source)
            await attach(calc, file)
            return await calc.js("primeLite.build")

        first = await open_page(old)
        await first_run(calc)
        await drop(calc, ["CARRIED"], "#stage-area")
        # The list may wait to be looked at before it is sent.
        end = asyncio.get_running_loop().time() + 120
        while await calc.state() not in ("review", "done") and asyncio.get_running_loop().time() < end:
            await asyncio.sleep(.3)
        if await calc.state() == "review":
            await calc.page.locator("#load-send").click()
        await calc.wait_state("done", 120)
        await calc.close_dialogs()
        await calc.saved()
        before = await stored(calc)
        check("the old build has the file", "carried.hpprgm" in before)
        await calc.page.close()

        second = await open_page(PAGE.read_bytes())
        said = await calc.js("document.getElementById('status').textContent")
        check("the new page is another build", first != second, f"{first} {second}")
        await calc.shot("new-build")
        after = await stored(calc)
        check("the new build has the file", "carried.hpprgm" in after, str(sorted(after - before))[:200])
        check("and every other file the old one had", before <= after, str(sorted(before - after))[:200])
        check("and says that the files were kept", KEPT in said, repr(said))

        # Saved under the new build, the calculator then continues as a whole.
        await drop(calc, ["AFTER"], "#stage-area")
        end = asyncio.get_running_loop().time() + 120
        while await calc.state() not in ("review", "done") and asyncio.get_running_loop().time() < end:
            await asyncio.sleep(.3)
        if await calc.state() == "review":
            await calc.page.locator("#load-send").click()
        await calc.wait_state("done", 120)
        await calc.close_dialogs()
        await calc.saved()
        await calc.page.close()
        await open_page(PAGE.read_bytes())
        again = await stored(calc)
        check("both files are there on the next open", {"carried.hpprgm", "after.hpprgm"} <= again)
        check("which is not called a new version", KEPT not in await calc.js("document.body.innerText"))
        check("no page errors", not calc.errors, "; ".join(calc.errors[:3]))

        # Another build's calculator that neither runs nor has files that can be read: a fresh one starts and says so.
        await calc.js("""new Promise((done, failed) => {
            const open = indexedDB.open(`prime-lite:${location.pathname}`, 1);
            open.onsuccess = () => {
              const change = open.result.transaction("state", "readwrite"), store = change.objectStore("state");
              const get = store.get("current");
              get.onsuccess = () => store.put({ ...get.result, build: "another", core: new Uint8Array(4), disk: new Uint8Array(40) }, "current");
              change.oncomplete = () => { open.result.close(); done(); };
              change.onabort = () => failed(change.error);
            };
          })""")
        await calc.page.reload()
        await calc.ready()
        said = await calc.js("document.getElementById('status').textContent")
        check("unreadable files: the calculator starts and says so", "could not be read" in said, repr(said))
        await calc.context.close()


def renumbered(page):
    """The page as an earlier build would name itself."""
    text, count = re.subn(rb'\{"build":"[0-9a-f]+"', b'{"build":"000000000000000000000000"', page)
    assert count == 1
    return text


async def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("browsers", nargs="*", default=["chromium", "firefox"])
    parser.add_argument("--old", type=Path, help="an earlier build to start from")
    parser.add_argument("--shots", type=Path)
    arguments = parser.parse_args()
    if arguments.shots:
        arguments.shots.mkdir(parents=True, exist_ok=True)
    old = arguments.old.read_bytes() if arguments.old else renumbered(PAGE.read_bytes())
    async with async_playwright() as playwright:
        for name in arguments.browsers:
            await session(playwright, name, old, arguments.shots)
    if FAILURES:
        print(f"{len(FAILURES)} failed")
        sys.exit(1)
    print("all passed")


if __name__ == "__main__":
    asyncio.run(main())
