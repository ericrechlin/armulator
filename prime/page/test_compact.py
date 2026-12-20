#!/usr/bin/env python3
"""Check the Compact view of build/prime.html: the toggle, the size, that the choice is kept, that
rotation keeps it, and that every key and the screen still answer at the right place.

    python3 page/test_compact.py [chromium] [firefox] [--shots DIR]

Real mouse input from file://, offline. With --shots, the normal and the Compact face at phone size
(390 x 844 and 844 x 390, pixel ratio 3), upright and rotated.
"""
import argparse
import asyncio
import math
import sys
from pathlib import Path

from playwright.async_api import async_playwright

sys.dont_write_bytecode = True
from test import FAILURES, Calculator, check  # noqa: E402

PORTRAIT, LANDSCAPE = {"width": 390, "height": 844}, {"width": 844, "height": 390}
SIZES = ((900, 950), (390, 800), (1280, 620), (700, 500))


async def state(calc):
    """What the page shows: the button, the box in Settings, the face's size and aspect."""
    return await calc.js("""(() => {
      const button = document.getElementById('compact-button'), box = document.getElementById('compact');
      return { shown: !button.hidden, pressed: button.getAttribute('aria-pressed'), checked: box.checked,
               orientation: stage.dataset.orientation, ratio: face.width / face.height,
               width: face.width, height: face.height, stored: localStorage.getItem(
                 Object.keys(localStorage).find(k => k.endsWith(':compact')) || '') };
    })()""")


async def key_size(calc):
    """The width of the 7 key (code 32) on the screen, in CSS pixels."""
    return await calc.js("""(() => { const k = primeLite.keys().find(k => k.code === 32);
        return k.w * face.getBoundingClientRect().width / face.width; })()""")


async def stored(calc, **wanted):
    """Wait until the page has the preferences written, as a reload would read them."""
    script = "(() => { const get = k => localStorage.getItem(Object.keys(localStorage).find(n => n.endsWith(':' + k)) ?? ''); return %s; })()"
    check_ = " && ".join(f"get({key!r}) === {value!r}" for key, value in wanted.items())
    return await calc.until(script % check_, 10)


async def settle(calc):
    await asyncio.sleep(.8)
    await calc.until("stage.hasAttribute('data-ready')", 10)
    await asyncio.sleep(.3)


async def press_and_read(calc, code):
    """Press the key's middle with the mouse and say what the page believes is held."""
    await calc.page.mouse.move(*await calc.key_point(code))
    await calc.page.mouse.down()
    await asyncio.sleep(.04)
    held = await calc.held()
    await calc.page.mouse.up()
    await asyncio.sleep(.04)
    return held


async def awake(calc):
    """ON until the calculator is on: waking takes more than a second on a busy computer."""
    for _ in range(8):
        if not await calc.js("primeLite.machine().ex.prime_powered_off()"):
            return
        await calc.click(46, 2)


async def every_key(calc, label):
    wrong = []
    for key in await calc.js("primeLite.keys()"):
        held = await press_and_read(calc, key["code"])
        if held != [key["code"]]:
            wrong.append((key["code"], held))
    check(f"every key answers at its own place, {label}", not wrong, str(wrong[:5]) if wrong else "")
    check(f"no key stays held, {label}", await calc.held() == [])
    # The keys have been through every app and menu: back to Home, and awake.
    for code in (46, 4, 5):
        await calc.click(code, 1)
    await awake(calc)


async def touch_lands(calc, name, label):
    wrong = []
    await awake(calc)
    screen = await calc.page.locator("#lcd").bounding_box()
    inset = slack = math.ceil(320 / screen["width"]) if name == "firefox" else 0
    for target in ((inset, inset), (319 - inset, inset), (inset, 239 - inset),
                   (319 - inset, 239 - inset), (100, 57)):
        await calc.page.mouse.move(*await calc.point(*target))
        await calc.page.mouse.down()
        got = await calc.js("document.getElementById('lcd').dataset.touch")
        await calc.page.mouse.up()
        if not got or max(abs(int(a) - b) for a, b in zip(got.split(","), target)) > slack:
            wrong.append((target, got, await calc.js("primeLite.machine().ex.prime_powered_off()")))
    check(f"touch on the screen reaches the right pixel, {label}", not wrong, str(wrong[:3]) if wrong else "")


async def corners(calc):
    """Alpha of the four corner pixels of the painted face: upper left, upper right, lower left, lower right."""
    return await calc.js("""(() => { const c = face.getContext('2d'), w = face.width, h = face.height;
        return [[0, 0], [w - 1, 0], [0, h - 1], [w - 1, h - 1]].map(([x, y]) => c.getImageData(x, y, 1, 1).data[3]); })()""")


async def fits(calc):
    return await calc.js("""(() => { const s = stage.getBoundingClientRect(),
        a = document.getElementById('stage-area').getBoundingClientRect();
        return s.left >= a.left - 1 && s.right <= a.right + 1 && s.top >= a.top - 1 && s.bottom <= a.bottom + 1; })()""")


async def session(playwright, name, shots):
    print(f"== {name}", flush=True)
    calc = Calculator(name, shots)
    browser = await getattr(playwright, name).launch()
    context = await browser.new_context(viewport={"width": 900, "height": 950}, offline=True)
    await calc.open(context)
    page = calc.page
    plain = await state(calc)
    check("the page offers Compact next to Rotate", await calc.js(
        "document.getElementById('rotate').nextElementSibling === document.getElementById('compact-button')")
          and plain["shown"])
    check("it starts in the whole face", plain["pressed"] == "false" and not plain["checked"]
          and abs(plain["ratio"] - 1156 / 2461) < .005, str(plain))
    smaller = await key_size(calc)
    await every_key(calc, "whole face, upright")

    # Toggle with the button.
    await page.locator("#compact-button").click()
    await settle(calc)
    now = await state(calc)
    check("the button turns Compact on", now["pressed"] == "true" and now["checked"] and now["stored"] == "1", str(now))
    check("Compact is a different, narrower-bordered face: the aspect is the compact crop's",
          abs(now["ratio"] - 1027 / 2102) < .005, f"{now['ratio']:.4f}")
    larger = await key_size(calc)
    check("the keys are larger on the same window", larger > 1.12 * smaller, f"{smaller:.1f} px to {larger:.1f} px")
    check("the face still fits the window", await fits(calc))
    check("the Compact crop is square: no corner of the case shows, upright", await corners(calc) == [255] * 4,
          str(await corners(calc)))
    await every_key(calc, "Compact, upright")
    await touch_lands(calc, name, "Compact, upright")
    for width, height in SIZES:
        await page.set_viewport_size({"width": width, "height": height})
        await settle(calc)
        check(f"Compact fits a {width} x {height} window", await fits(calc))
    await page.set_viewport_size({"width": 900, "height": 950})
    await settle(calc)

    # The same through Settings, which stays in step with the button.
    await page.locator("#settings-link").click()
    check("Settings shows Compact ticked", await page.get_by_role("checkbox", name="Compact", exact=True).is_checked())
    await page.get_by_role("checkbox", name="Compact", exact=True).uncheck()
    await page.locator("#settings form button").click()
    await settle(calc)
    off = await state(calc)
    check("unticking it in Settings turns the button off", off["pressed"] == "false" and off["stored"] == "0"
          and abs(off["ratio"] - 1156 / 2461) < .005, str(off))
    await page.locator("#compact-button").click()
    await settle(calc)

    # Rotation keeps Compact, and the landscape crop is its own.
    await page.locator("#rotate").click()
    await settle(calc)
    land = await state(calc)
    check("rotating keeps Compact on", land["pressed"] == "true" and land["orientation"] == "landscape", str(land))
    check("the landscape crop is its own", abs(land["ratio"] - 2181 / 1240) < .005, f"{land['ratio']:.4f}")
    got = await corners(calc)
    check("the Compact crop is square at the metal part's corners and the top left, rotated",
          got[0] == got[1] == got[3] == 255, str(got))
    check("the black part ends under its keys: its bottom corner shows the page", got[2] == 0, str(got))
    await every_key(calc, "Compact, rotated")
    await touch_lands(calc, name, "Compact, rotated")
    for width, height in SIZES:
        await page.set_viewport_size({"width": width, "height": height})
        await settle(calc)
        check(f"Compact rotated fits a {width} x {height} window", await fits(calc))
    await page.set_viewport_size({"width": 900, "height": 950})
    await settle(calc)

    # The choice is kept over a reload, in both ways round.
    check("the choice is written before the reload", await stored(calc, orientation="landscape", compact="1"))
    await page.reload()
    await calc.ready()
    await settle(calc)
    again = await state(calc)
    check("after a reload it is still Compact and rotated", again["pressed"] == "true"
          and again["orientation"] == "landscape" and abs(again["ratio"] - 2181 / 1240) < .005, str(again))
    await page.locator("#rotate").click()
    await settle(calc)
    await page.locator("#compact-button").click()
    await settle(calc)
    whole_again = await state(calc)
    check("turning it off again gives the whole face back", whole_again["pressed"] == "false"
          and abs(whole_again["ratio"] - 1156 / 2461) < .005, str(whole_again))
    await every_key(calc, "whole face again")
    check("the choice is written before the second reload", await stored(calc, orientation="portrait", compact="0"))
    await page.reload()
    await calc.ready()
    await settle(calc)
    kept = await state(calc)
    check("and a reload keeps it off", kept["pressed"] == "false" and kept["stored"] == "0", str(kept))
    check("no page errors", not calc.errors, str(calc.errors[:3]))
    await browser.close()


async def pictures(playwright, shots):
    """The whole face and Compact, upright and rotated, at phone size."""
    browser = await playwright.chromium.launch()
    for compact in (False, True):
        for orientation, size in (("portrait", PORTRAIT), ("landscape", LANDSCAPE)):
            context = await browser.new_context(viewport=size, device_scale_factor=3, offline=True)
            calc = Calculator("chromium", None)
            await calc.open(context)
            if compact:
                await calc.page.locator("#compact-button").click()
            if orientation == "landscape":
                await calc.page.locator("#rotate").click()
            await settle(calc)
            await calc.page.screenshot(path=str(shots / f"{'compact' if compact else 'normal'}-{orientation}.png"))
            await context.close()
    await browser.close()


async def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("browsers", nargs="*", default=["chromium", "firefox"])
    parser.add_argument("--shots", type=Path)
    parser.add_argument("--only-shots", action="store_true", help="make the pictures and run no check")
    arguments = parser.parse_args()
    async with async_playwright() as playwright:
        for name in [] if arguments.only_shots else arguments.browsers or ["chromium", "firefox"]:
            try:
                await session(playwright, name, None)
            except Exception as error:
                check(f"{name} session ran to the end", False, repr(error)[:600])
        if arguments.shots:
            arguments.shots.mkdir(parents=True, exist_ok=True)
            await pictures(playwright, arguments.shots)
    print(f"{len(FAILURES)} failed" if FAILURES else "all passed")
    sys.exit(bool(FAILURES))


if __name__ == "__main__":
    asyncio.run(main())
