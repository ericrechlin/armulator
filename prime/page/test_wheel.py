#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The mouse wheel over the touchscreen scrolls the view under it.

    python3 page/test_wheel.py [chromium] [firefox] [--shots DIR]
"""
import argparse
import asyncio
from pathlib import Path

from playwright.async_api import async_playwright

import test as page_test
from test import APPS, HOME, check, same

LIST = (0, 22, 318, 214)  # between the title bar and what is under the list


def shift(before, after):
    """How many pixels the list moved up (negative: down), by the best fit."""
    a, b = before.convert("L"), after.convert("L")

    def apart(d):
        top, bottom = 24 + max(0, -d), 212 - max(0, d)
        one, two = a.crop((30, top + d, 70, bottom + d)).tobytes(), b.crop((30, top, 70, bottom)).tobytes()
        return sum(abs(x - y) for x, y in zip(one, two)) / len(one)

    return min(range(-90, 91), key=apart)


async def session(playwright, name, shots):
    print(f"== {name}", flush=True)
    calc = page_test.Calculator(name, shots)
    browser = await getattr(playwright, name).launch()
    context = await browser.new_context(viewport={"width": 900, "height": 950}, offline=True)
    await calc.open(context)
    await calc.drag((160, 120), (310, 120), 3)
    for _ in range(4):
        await calc.touch(297, 233)
    await calc.click(HOME, 2)

    async def over(x=160, y=120):
        await calc.page.mouse.move(*await calc.point(x, y))

    async def wheel(delta, times=1, gap=.02, wait=1.5):
        for _ in range(times):
            await calc.page.mouse.wheel(0, delta)
            await asyncio.sleep(gap)
        await asyncio.sleep(wait)

    # The Function app's list of ten functions.
    await calc.click(APPS, 2)
    await calc.touch(40, 60, 3)
    await over()
    top = await calc.screen()
    await wheel(100)
    notch = await calc.screen()
    moved = shift(top, notch)
    check("one notch down scrolls about a row", 18 <= moved <= 28, f"{moved} pixels")
    await calc.shot("notch")
    await asyncio.sleep(1)
    check("and stays there", same(notch, await calc.screen(), LIST))
    await wheel(-100)
    check("a notch up scrolls back", same(top, await calc.screen(), LIST))
    await wheel(100, times=3)
    moved = shift(top, await calc.screen())
    check("three notches scroll three times as far", 60 <= moved <= 80, f"{moved} pixels")
    await wheel(-100, times=8, wait=3)
    check("it stops at the top of the list", same(top, await calc.screen(), LIST))

    # A trackpad: many small steps, as far in all as the fingers went.
    box = await calc.page.locator("#lcd").bounding_box()
    step = 4 * box["height"] / 240  # four of the calculator's pixels
    await wheel(step, times=12, gap=.016)
    moved = shift(top, await calc.screen())
    check("a trackpad's small steps scroll as far as they add up to", 40 <= moved <= 52, f"{moved} pixels for 48")
    await wheel(-step, times=12, gap=.016)
    await wheel(-100, times=3, wait=2)

    # Too little to be a drag: nothing is touched, so nothing is chosen.
    await wheel(2)
    check("a tiny movement does nothing", same(top, await calc.screen(), LIST))
    await calc.page.keyboard.down("Control")
    await wheel(100)
    await calc.page.keyboard.up("Control")
    check("the wheel with Ctrl is left to the browser", same(top, await calc.screen(), LIST))
    await calc.page.keyboard.press("Control+0")

    # A long movement, longer than the screen.
    await calc.click(APPS, 3)
    await over()
    library = await calc.screen()
    await wheel(100, times=12, wait=5)
    lower = await calc.screen()
    check("the application library scrolls", not same(library, lower, LIST))
    await calc.shot("library-scrolled")
    await wheel(-100, times=20, wait=6)
    check("and back to its top, starting nothing", same(library, await calc.screen(), LIST))

    check("no page error", not calc.errors, str(calc.errors))
    await browser.close()


async def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("browsers", nargs="*")
    parser.add_argument("--shots", type=Path)
    arguments = parser.parse_args()
    if arguments.shots:
        arguments.shots.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as playwright:
        for name in arguments.browsers or ["chromium", "firefox"]:
            await session(playwright, name, arguments.shots)
    print(f"{len(page_test.FAILURES)} failed" if page_test.FAILURES else "all passed")
    raise SystemExit(1 if page_test.FAILURES else 0)


if __name__ == "__main__":
    asyncio.run(main())
