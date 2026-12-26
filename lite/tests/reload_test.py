#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""A saved calculator is still there, and still the same, when the page is loaded again right after it was saved.

    python3 lite/tests/reload_test.py [chromium] [firefox] [--model 30b] [--seconds 50]

Chromium at times gives a page opened from a file and loaded again at once an empty localStorage, and now and then an
empty sessionStorage too. The calculator is in neither, but in IndexedDB. If that came up empty, the page would start a
new calculator and save it over the old one. That would come by chance, so for some time several pages do nothing else:
a key, saved, a setting changed, loaded again.
"""
import argparse
import asyncio
import sys
import time
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[2]
PAGES = {"10bii": "10biiplus", "17b": "17biiplus"}
SIDE_BY_SIDE = 4        # pages at a time
LOADS = 4               # of one page, before a new one with nothing stored
LEAST = 20              # fewer loads than this show nothing
STORED = """async () => {
    let record = null;
    for (const { name } of await indexedDB.databases()) {
        const db = await new Promise((done, failed) => {
            const request = indexedDB.open(name);
            request.onsuccess = () => done(request.result);
            request.onerror = () => failed(request.error);
        });
        if (db.objectStoreNames.contains("state")) record = await new Promise((done, failed) => {
            const request = db.transaction("state").objectStore("state").get("current");
            request.onsuccess = () => done(request.result ?? null);
            request.onerror = () => failed(request.error);
        });
        db.close();
    }
    return [record && String(record.saved), document.getElementById("stage").dataset.saved ?? null, localStorage.length > 0];
}"""


async def until(page, script, what):
    """Asked again and again from here: the page allows no eval, which waiting in it would need."""
    for _ in range(1200):
        value = await page.evaluate(script)
        if value:
            return value
        await asyncio.sleep(.03)
    raise TimeoutError(what)


async def one(browser, address, end, loads, lost):
    while time.monotonic() < end:
        context = await browser.new_context(viewport={"width": 1100, "height": 850})
        try:
            page = await context.new_page()
            await page.goto(address)
            running = "document.querySelector('#stage[data-running]') !== null"
            await until(page, running, "the calculator did not start")
            saved = ""
            for _ in range(LOADS):
                await page.evaluate("document.getElementById('face').focus()")
                await page.keyboard.press("7", delay=50)
                saved = await until(page, f"(s => s && s !== '{saved}' && s)(document.getElementById('stage').dataset.saved)", "the calculator was not saved")
                await page.evaluate("document.getElementById('theme').click()")
                await page.reload()
                await until(page, running, "the calculator did not start again")
                stored, shown, kept = await page.evaluate(STORED)
                loads.append(kept)
                if stored != saved or shown != saved:
                    lost.append(f"saved {saved}, then stored {stored}, started with {shown}")
        except Exception as error:
            lost.append(repr(error)[:300])
        finally:
            await context.close()


async def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("engines", nargs="*", default=["chromium", "firefox"])
    parser.add_argument("--model", default="30b")
    parser.add_argument("--seconds", type=float, default=50)
    arguments = parser.parse_args()
    address = (ROOT / "build" / f"{PAGES.get(arguments.model, arguments.model)}.html").as_uri()
    failed = False
    async with async_playwright() as playwright:
        for engine in arguments.engines:
            browser = await getattr(playwright, engine).launch()
            loads, lost = [], []
            end = time.monotonic() + arguments.seconds
            await asyncio.gather(*[one(browser, address, end, loads, lost) for _ in range(SIDE_BY_SIDE)])
            await browser.close()
            good = len(loads) >= LEAST and not lost
            failed |= not good
            print(f"ok    {arguments.model}, {engine}: the saved calculator was there after each of {len(loads)} loads, "
                  f"{loads.count(False)} of them with an empty localStorage" if good else
                  f"FAIL  {arguments.model}, {engine}: {len(lost)} of {len(loads)} loads lost the saved calculator or failed (at least {LEAST} are needed): "
                  + "; ".join(lost[:5]), flush=True)
    sys.exit(failed)


if __name__ == "__main__":
    asyncio.run(main())
