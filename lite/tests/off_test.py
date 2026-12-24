#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""A calculator that was switched off says so when it is loaded: from the browser's storage, and from a file.

    python3 lite/tests/off_test.py [chromium] [firefox] [--models 10bii,35s]

It uses the web site in build/site/, which must have the models with their firmware. What the page says when the
calculator is switched off must be there after loading as well, and must stay. The 39gII is on again whenever it is
loaded, as off is not in what it saves: then nothing may say that it is off. The Prime never says it.
"""
import argparse
import asyncio
import re
import sys
import tempfile

from playwright.async_api import async_playwright

import leave_test
from leave_test import MODELS, FAILURES, Leaver, check, constant, prepare, site

FOLDERS = leave_test.FOLDERS | {"39gii": "hp39gii", "prime": "prime"}
LOADED_ON = ("39gii",)
SAID = "document.getElementById('status').textContent"


async def is_off(calc):
    return await calc.js("(h => h.off ? h.off() : !!h.machine().ex.prime_powered_off())(globalThis.primeLite ?? globalThis.lite)")


async def until_off(calc, off, seconds=15):
    for _ in range(seconds * 5):
        if await is_off(calc) == off:
            return True
        await asyncio.sleep(.2)
    return False


def right(model, line, said):
    return "is off" not in said if model in LOADED_ON else line in said


async def says(calc, model, how, line):
    """Longer than a passing message stays (five seconds)."""
    await asyncio.sleep(6)
    off, said = await is_off(calc), await calc.js(SAID)
    wanted = "on, and nothing says" if model in LOADED_ON else "off, and the page says"
    check(f"{model}: {how}: it is {wanted} that it is off", off == (model not in LOADED_ON) and right(model, line, said),
          f"off {off}, said {said!r}")


async def switch_off(calc, model):
    await calc.click(constant(model, "SHIFT_KEY"))
    await asyncio.sleep(1)
    await calc.click(constant(model, "ON_KEY"))


async def off_and_loaded(browser, address, model):
    context = await browser.new_context(viewport={"width": 1100, "height": 850}, accept_downloads=True)
    calc = await Leaver(context, address).open(model)
    await prepare(calc, model)
    on = constant(model, "ON_KEY")
    await switch_off(calc, model)
    check(f"{model}: Shift and ON switch it off", await until_off(calc, True))
    await asyncio.sleep(1)
    line = await calc.js(SAID)
    check(f"{model}: the page says that it is off", re.fullmatch(r"The calculator is off\. Press \S+\.", line), repr(line))
    line = line or "The calculator is off."
    data = await calc.saved_file()
    await calc.stored()
    await calc.page.reload()
    await calc.ready()
    await says(calc, model, "loaded by the browser", line)
    other = await Leaver(context, address).open(model)      # it finds the calculator in use, and must say both
    said = await other.js(SAID)
    check(f"{model}: in a second tab it says that too", right(model, line, said) and "already open in another tab" in said, repr(said))
    await calc.page.close()
    await other.until(f"{SAID}.includes('The other tab was closed')", 20)
    said = await other.js(SAID)
    check(f"{model}: and when that tab goes on with the calculator", right(model, line, said) and "The other tab was closed" in said, repr(said))
    if model not in LOADED_ON:
        await other.click(on)
    check(f"{model}: ON switches it on", await until_off(other, False))
    await asyncio.sleep(1)
    said = await other.js(SAID)
    check(f"{model}: and then the line is gone", "is off" not in said, repr(said))
    with tempfile.NamedTemporaryFile(suffix=".state") as file:
        file.write(data)
        file.flush()
        await other.page.set_input_files("#state-file", file.name)
        await says(other, model, "opened from a file", line)
    check(f"{model}: no errors", not calc.errors + other.errors, str((calc.errors + other.errors)[:3]))
    await context.close()


async def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("engines", nargs="*", default=["chromium", "firefox"])
    parser.add_argument("--models", default=",".join(model for model in MODELS if model != "prime"))
    arguments = parser.parse_args()
    models = arguments.models.split(",")

    async def one(browser, address, model):
        try:
            await off_and_loaded(browser, address, model)
        except Exception as error:
            check(f"{model}: ran to its end", False, repr(error)[:400])

    leave_test.FOLDERS.update(FOLDERS)
    with site(*models) as address:
        async with async_playwright() as playwright:
            for engine in arguments.engines:
                print(f"== {engine}", flush=True)
                browser = await getattr(playwright, engine).launch()
                for at in range(0, len(models), 3):
                    await asyncio.gather(*[one(browser, address, model) for model in models[at:at + 3]])
                await browser.close()
    print(f"\n{len(FAILURES)} failed" if FAILURES else "\nall passed")
    sys.exit(bool(FAILURES))


if __name__ == "__main__":
    asyncio.run(main())
