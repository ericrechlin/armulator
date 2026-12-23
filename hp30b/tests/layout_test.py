#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The four layouts of the 20b, 30b, 33s and 35s on their pages: upright and landscape, each whole and Compact.

    python3 hp30b/tests/layout_test.py --model 35s --rom FILE [--page build/35s-nofw.html] [--shots DIR] [chromium] [firefox]

In every layout: the calculator fits its window, on a desktop and on a phone; every key, pressed once with the mouse at
its own place, is the key that goes down, and none stays down; and the picture of the display lies on the face's glass to
the pixel. Then: a new page starts upright and whole, and the choice is kept over a reload. --shots writes each layout with
a running calculator, on a desktop and a phone, light and dark.
"""
import argparse
import asyncio
import sys
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[2]
KEYS = {"20b": 37, "30b": 37, "33s": 48, "35s": 43}
DESKTOP, PHONE, TURNED = {"width": 1280, "height": 800}, {"width": 390, "height": 844}, {"width": 844, "height": 390}
LAYOUTS = [(turned, compact) for turned in (False, True) for compact in (False, True)]
failures = []


def check(name, good, detail=""):
    print(f"{'ok  ' if good else 'FAIL'}  {name}" + (f": {detail}" if detail and not good else ""), flush=True)
    if not good:
        failures.append(name)


def called(turned, compact):
    return ("landscape" if turned else "upright") + (", Compact" if compact else "")


SHOWN = """() => { const s = stage.getBoundingClientRect(), a = document.getElementById("stage-area").getBoundingClientRect();
    return { turned: stage.dataset.orientation === "landscape",
             compact: document.getElementById("compact-button").getAttribute("aria-pressed") === "true",
             fits: s.left >= a.left - 1 && s.right <= a.right + 1 && s.top >= a.top - 1 && s.bottom <= a.bottom + 1,
             wide: s.width > s.height }; }"""
KEYS_AT = """() => { const r = face.getBoundingClientRect(), k = r.width / face.width;
    return lite.keys().map(({ code, x, y, w, h }) => ({ code, x: r.left + (x + w / 2) * k, y: r.top + (y + h / 2) * k })); }"""
# The glass as the face paints it (the run of its paper's color through the middle, across and down) and the picture of the
# display over it, both in the face's pixels: [left, top, right, bottom].
GLASS = """() => { const w = face.width, h = face.height, d = face.getContext("2d").getImageData(0, 0, w, h).data;
    const f = face.getBoundingClientRect(), l = document.getElementById("lcd").getBoundingClientRect(), k = w / f.width;
    const lcd = [(l.left - f.left) * k, (l.top - f.top) * k, (l.right - f.left) * k, (l.bottom - f.top) * k];
    const cx = Math.round((lcd[0] + lcd[2]) / 2), cy = Math.round((lcd[1] + lcd[3]) / 2), at = (x, y) => (y * w + x) * 4;
    const mid = at(cx, cy), paper = (x, y) => [0, 1, 2].every(i => Math.abs(d[at(x, y) + i] - d[mid + i]) < 10);
    let [a, b, c, e] = [cx, cy, cx, cy];
    while (a > 0 && paper(a - 1, cy)) a--;
    while (c < w - 1 && paper(c + 1, cy)) c++;
    while (b > 0 && paper(cx, b - 1)) b--;
    while (e < h - 1 && paper(cx, e + 1)) e++;
    return { lcd, glass: [a, b, c + 1, e + 1] }; }"""


async def until(page, expression):
    for _ in range(400):                     # (the page's security policy does not allow Playwright's own waiting)
        if await page.evaluate(expression):
            return
        await page.wait_for_timeout(50)
    raise AssertionError(f"never true: {expression}")


async def ready(page):
    """the face is painted at its new size"""
    await page.wait_for_timeout(300)
    await page.wait_for_selector("#stage[data-ready]")


async def turn(page, turned, compact):
    now = await page.evaluate(SHOWN)
    if now["turned"] != turned:
        await page.click("#rotate")
    if now["compact"] != compact:
        await page.click("#compact-button")
    await ready(page)
    now = await page.evaluate(SHOWN)
    return now["turned"] == turned and now["compact"] == compact and now["wide"] == turned


async def every_key(page, model, name):
    wrong, places = [], await page.evaluate(KEYS_AT)
    for key in places:
        await page.mouse.move(key["x"], key["y"])
        await page.mouse.down()
        held = await page.evaluate("lite.held()")
        await page.mouse.up()
        await page.wait_for_timeout(40)
        if held != [key["code"]]:
            wrong.append((key["code"], held))
    check(f"{name}: each of the {KEYS[model]} keys goes down at its own place",
          not wrong and len({key["code"] for key in places}) == len(places) == KEYS[model], str(wrong[:5]))
    await page.wait_for_timeout(150)
    check(f"{name}: no key stays down", await page.evaluate("lite.held()") == [])


async def glass(page, model, name):
    got = await page.evaluate(GLASS)
    apart = [round(a - b, 1) for a, b in zip(got["lcd"], got["glass"])]
    # The 33s's and 35s's picture is the whole glass. The 20b's and 30b's lies on a paper of its own color that goes on a
    # little beyond it: there it only has to begin where the paper does and stay on it.
    left, top, right, bottom = apart
    good = max(map(abs, apart)) <= 1.5 if model in ("33s", "35s") else abs(left) <= 3 and min(top, -right, -bottom) >= -1
    print(f"      {name}: display {[round(v, 1) for v in got['lcd']]}, glass {got['glass']}, apart {apart}")
    check(f"{name}: the display lies on the glass", good, str(apart))


async def start(browser, arguments, **options):
    context = await browser.new_context(**options)
    page = await context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    await page.goto(arguments.page.resolve().as_uri())
    await page.wait_for_selector("#loader", state="visible")
    await page.set_input_files("#rom-file", arguments.rom)
    await page.wait_for_selector("#stage[data-running]", timeout=90000)
    await page.wait_for_timeout(500)
    return page, errors


async def number(page):
    """a number in the display, for the pictures"""
    await page.locator("#face").focus()
    await page.keyboard.type("1234.5678", delay=40)
    await page.wait_for_timeout(700)


async def session(playwright, engine, arguments):
    print(f"== {arguments.model}, {engine}", flush=True)
    model, shots = arguments.model, arguments.shots
    browser = await getattr(playwright, engine).launch()
    page, errors = await start(browser, arguments, viewport=DESKTOP)
    first = await page.evaluate(SHOWN)
    check("a new page shows the calculator upright and whole", not first["turned"] and not first["compact"] and not first["wide"])
    check("Rotate and Compact are offered", await page.is_visible("#rotate") and await page.is_visible("#compact-button"))
    # At the largest size there is; the sizes of Fit (Smart) are lite/tests/display_test.py's.
    await page.click("#settings-link")
    await page.select_option("#zoom", "fit")
    await page.click("#settings button >> text=Close")
    await ready(page)
    for turned, compact in LAYOUTS:
        name = called(turned, compact)
        check(f"{name}: the buttons show it", await turn(page, turned, compact))
        for size in (DESKTOP, TURNED if turned else PHONE):
            await page.set_viewport_size(size)
            await ready(page)
            where = f"{name}, {size['width']} x {size['height']}"
            check(f"{where}: it fits the window", (await page.evaluate(SHOWN))["fits"])
            await glass(page, model, where)
            await every_key(page, model, where)
        await page.set_viewport_size(DESKTOP)
        await ready(page)
    if model == "30b":
        await page.evaluate("document.getElementById('overlay').click()")
        await ready(page)
        check("the programming overlay keeps the layout", (await page.evaluate(SHOWN))["turned"])
        await every_key(page, model, "landscape, Compact, with the programming overlay")
    await until(page, "Object.entries(localStorage).filter(([k, v]) => k.endsWith(':orientation') && v === 'landscape' || "
                      "k.endsWith(':compact') && v === '1').length === 2")
    await page.reload()
    await page.wait_for_selector("#stage[data-ready]", timeout=90000)
    again = await page.evaluate(SHOWN)
    check("after a reload it is still landscape and Compact", again["turned"] and again["compact"], str(again))
    check("no page error", not errors, str(errors))
    await page.context.close()
    if shots and engine == "chromium":
        for scheme in ("light", "dark"):
            for device, size in (("desktop", None), ("phone", True)):
                page, _ = await start(browser, arguments, viewport=DESKTOP, color_scheme=scheme,
                                      device_scale_factor=2 if size else 1)
                await number(page)
                for turned, compact in LAYOUTS:
                    await turn(page, turned, compact)
                    await page.set_viewport_size(DESKTOP if not size else TURNED if turned else PHONE)
                    await ready(page)
                    await page.mouse.move(1, 1)
                    await page.screenshot(path=shots / f"{model}-{device}-{scheme}-{'wide' if turned else 'tall'}{'-compact' if compact else ''}.png")
                    await page.set_viewport_size(DESKTOP)
                await page.context.close()
    await browser.close()


async def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("browsers", nargs="*", default=["chromium"])
    parser.add_argument("--model", choices=KEYS, required=True)
    parser.add_argument("--rom", type=Path, required=True)
    parser.add_argument("--page", type=Path)
    parser.add_argument("--shots", type=Path)
    arguments = parser.parse_args()
    arguments.page = arguments.page or ROOT / f"build/{arguments.model}-nofw.html"
    if arguments.shots:
        arguments.shots.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as playwright:
        for engine in arguments.browsers:
            await session(playwright, engine, arguments)
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


sys.exit(asyncio.run(main()))
