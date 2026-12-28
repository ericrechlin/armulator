#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The display leaves no line on the case around it.

    python3 lite/tests/lines_test.py [chromium] [firefox] [--models 35s,30b] [--site]

It drives the pages in build/, opened as files, or with --site the web site in build/site/. At window scales between
whole ones Chromium drew a faint line across the case where it had left out what the display covers. So the page is
compared with the same page without its display: around the display, nothing may differ.
"""
import argparse
import asyncio
import functools
import http.server
import io
import sys
import threading
from pathlib import Path

import numpy as np
from PIL import Image
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "site/tests"))
from served import mark  # noqa: E402
PAGES = {"10bii": "10biiplus", "17b": "17biiplus"}
SCALES = (1, 1.1, 1.25, 1.5, 1.75, 2)
HEIGHTS = (900, 850, 770, 640)
failed = []


def check(name, good, detail=""):
    print(f"{'ok  ' if good else 'FAIL'}  {name}{f' — {detail}' if detail and not good else ''}", flush=True)
    if not good:
        failed.append(name)


async def picture(page):
    # Several full-size screenshots coexist at high DPI. Channel differences fit in -255..255.
    return np.array(Image.open(io.BytesIO(await page.screenshot())).convert("RGB"), dtype=np.int16)


async def one(browser, address, name, scale):
    context = await browser.new_context(viewport={"width": 1100, "height": HEIGHTS[0]}, device_scale_factor=scale)
    try:
        page = await context.new_page()
        await page.goto(address)
        await page.wait_for_selector("#stage[data-running]", timeout=90000)
        # The 39gII's indicators lie above the display, and its hourglass can light up for just one of the pictures.
        await page.evaluate("void document.getElementById('ann')?.style.setProperty('visibility', 'hidden')")
        await asyncio.sleep(1)
        lines, clear = [], 0
        bounds = """[lcd, stage].map(part => { const b = part.getBoundingClientRect();
            return [b.left, b.top, b.right, b.bottom]; })"""
        for height in HEIGHTS:
            await page.set_viewport_size({"width": 1100, "height": height})
            await asyncio.sleep(.5)
            for _ in range(5):   # once more when something else moved meanwhile: a message, a light of the calculator
                # A message can resize the case even before the first picture comes back.
                box, case = await page.evaluate(bounds)
                whole = await picture(page)
                await page.evaluate("void (lcd.style.display = 'none')")
                await asyncio.sleep(.2)
                bare = await picture(page)
                await page.evaluate("void (lcd.style.display = '')")
                await asyncio.sleep(.2)
                left, top, right, bottom = (round(side * scale) for side in box)
                around = np.ones(whole.shape[:2], bool)
                around[max(0, top - 2):bottom + 2, max(0, left - 2):right + 2] = False
                last = await picture(page)
                if [box, case] == await page.evaluate(bounds) and not (np.abs(whole - last).max(axis=2) * around).any():
                    break
            else:
                check(f"{name}, {scale} pixels to one, {height} high: the page stands still", False)
            clear += await page.evaluate("""(() => { const { data } = lcd.getContext("2d").getImageData(0, 0, lcd.width, lcd.height);
                let n = 0; for (let i = 3; i < data.length; i += 4) n += data[i] !== 255; return n; })()""")
            apart = np.abs(whole - bare).max(axis=2)
            x0, y0, x1, y1 = (max(0, round(side * scale)) for side in case)
            apart[:y0] = apart[y1:] = apart[:, :x0] = apart[:, x1:] = 0
            apart[max(0, top - 2):bottom + 2, max(0, left - 2):right + 2] = 0
            rows = np.flatnonzero((apart > 4).sum(axis=1) > 8)
            columns = np.flatnonzero((apart > 4).sum(axis=0) > 8)
            if len(rows) or len(columns):
                lines.append(f"{height} high: rows {rows[:4].tolist()}, columns {columns[:4].tolist()}, by {apart.max()}")
        check(f"{name}, {scale} pixels to one: the display leaves no line on the case", not lines, "; ".join(lines))
        check(f"{name}, {scale} pixels to one: the display covers its place", not clear, f"{clear} pixels let the case through")
    except Exception as error:
        check(f"{name}, {scale} pixels to one: ran", False, repr(error)[:400])
    finally:
        await context.close()


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *arguments):
        pass


async def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("engines", nargs="*", default=["chromium", "firefox"])
    parser.add_argument("--models", default="prime,39gii,35s,33s,30b,20b,10bii")
    parser.add_argument("--site", action="store_true")
    arguments = parser.parse_args()
    build = ROOT / "build"
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(build / "site")))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    async with async_playwright() as playwright:
        for engine in arguments.engines:
            print(f"== {engine}", flush=True)
            browser, few = await getattr(playwright, engine).launch(), asyncio.Semaphore(3)

            async def turn(model, scale):
                address = (f"http://127.0.0.1:{server.server_port}/{mark(model)}" if arguments.site
                           else (build / f"{PAGES.get(model, model)}.html").as_uri())
                async with few:
                    await one(browser, address, model + (" on the site" if arguments.site else ""), scale)
            await asyncio.gather(*(turn(model, scale) for model in arguments.models.split(",") for scale in SCALES))
            await browser.close()
    server.shutdown()
    print(f"\n{len(failed)} failed" if failed else "\nall passed")
    raise SystemExit(bool(failed))


if __name__ == "__main__":
    asyncio.run(main())
