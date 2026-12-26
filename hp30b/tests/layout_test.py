#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The layouts of the calculators: on their pages whole and Compact, on the web site in landscape too.

    python3 hp30b/tests/layout_test.py --model 35s --rom FILE [--page build/35s-nofw.html] [--shots DIR] [chromium] [firefox]
    python3 hp30b/tests/layout_test.py --model 35s --site [--shots DIR] [chromium] [firefox]

In every layout: the calculator fits its window, on a desktop and on a phone; every key, pressed once with the mouse at
its own place, is the key that goes down, and none stays down; and the picture of the display lies on the face's glass to
the pixel. Then: a new page starts upright and whole, and the choice is kept over a reload. The pages have no landscape
face and no Rotate; the site (build/site/) has both. --shots writes each layout with a running calculator, on a desktop
and a phone, light and dark.
"""
import argparse
import asyncio
import contextlib
import sys
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "site/tests"))
from served import mark, site  # noqa: E402
KEYS = {"20b": 37, "30b": 37, "33s": 48, "35s": 43, "10bii": 40, "39gii": 51, "17b": 37, "300s": 50, "300splus": 50}
PAGES = {"10bii": "10biiplus", "17b": "17biiplus"}
DESKTOP, PHONE, TURNED = {"width": 1280, "height": 800}, {"width": 390, "height": 844}, {"width": 844, "height": 390}
failures = []


def check(name, good, detail=""):
    print(f"{'ok  ' if good else 'FAIL'}  {name}" + (f": {detail}" if detail and not good else ""), flush=True)
    if not good:
        failures.append(name)


def called(turned, compact):
    return ("landscape" if turned else "upright") + (", Compact" if compact else "")


def layouts(arguments):
    return [(turned, compact) for turned in ((False, True) if arguments.site else (False,)) for compact in (False, True)]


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
    # The scientific models and 17bII+ use the whole glass. The 20b's, 30b's and 10bII+'s lies on a paper of its own color that goes on a
    # little beyond it: there it only has to begin where the paper does and stay on it.
    left, top, right, bottom = apart
    good = max(map(abs, apart)) <= 1.5 if model in ("33s", "35s", "17b", "300s", "300splus") else abs(left) <= 3 and min(top, -right, -bottom) >= -1
    print(f"      {name}: display {[round(v, 1) for v in got['lcd']]}, glass {got['glass']}, apart {apart}")
    check(f"{name}: the display lies on the glass", good, str(apart))


async def start(browser, arguments, **options):
    context = await browser.new_context(**options)
    page = await context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    await page.goto(arguments.address)
    if not arguments.site:
        await page.wait_for_selector("#loader", state="visible")
        await page.set_input_files("#rom-file", arguments.rom)
    await page.wait_for_selector("#stage[data-running]", timeout=90000)
    await page.wait_for_timeout(500)
    return page, errors


async def rpn(browser, arguments):
    """RPN mode has a face with legends of its own, in every layout: the blue shift and ON go to the next mode."""
    async def press(code):
        key = next(key for key in await page.evaluate(KEYS_AT) if key["code"] == code)
        await page.mouse.click(key["x"], key["y"], delay=100)
        await page.wait_for_timeout(300)
    # A reload keeps the keys still to be read from the layout checks. Start a new
    # calculator in the same layout so that blue shift and ON are its first keys.
    page, errors = await start(browser, arguments, viewport=DESKTOP)
    check("the new calculator has the last layout", await turn(page, *layouts(arguments)[-1]))
    await until(page, "lite.waiting()")
    check("the calculator starts without the RPN legends", await page.evaluate("lite.face()") == "10b")
    drawn = "() => { const c = document.getElementById('face'); return c.toDataURL(); }"
    before = await page.evaluate(drawn)
    for _ in range(6):
        if await page.evaluate("lite.face()") != "10b-rpn":
            await press(20)
            await press(35)
            await page.wait_for_timeout(1500)
    shown = await page.evaluate(SHOWN)
    check("RPN mode's legends are there in this layout too", await page.evaluate("lite.face()") == "10b-rpn"
          and await page.evaluate(drawn) != before and shown["turned"] == arguments.site and shown["compact"], str(shown))
    await every_key(page, "10bii", f"{called(*layouts(arguments)[-1])}, with RPN mode's legends")
    check("no page error in the RPN test", not errors, str(errors))
    await page.context.close()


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
    check("Compact is offered", await page.is_visible("#compact-button"))
    faces = await page.evaluate("Object.keys(JSON.parse(document.getElementById('payload').textContent).files).filter(name => name.includes('-wide'))")
    if arguments.site:
        check("so is Rotate", await page.is_visible("#rotate"))
    else:
        check("the page has no Rotate and no landscape face", await page.locator("#rotate").count() == 0 and not faces, str(faces))
    # At the largest size there is; the sizes of Fit (Smart) are lite/tests/display_test.py's.
    if arguments.site:
        await page.select_option("#zoom", "fit")
    else:
        await page.click("#settings-link")
        await page.select_option("#zoom", "fit")
        await page.click("#settings button >> text=Close")
    await ready(page)
    for turned, compact in layouts(arguments):
        name = called(turned, compact)
        check(f"{name}: the buttons show it", await turn(page, turned, compact))
        for size in (DESKTOP, TURNED if turned else PHONE):
            await page.set_viewport_size(size)
            await ready(page)
            where = f"{name}, {size['width']} x {size['height']}"
            check(f"{where}: it fits the window", (await page.evaluate(SHOWN))["fits"])
            if model != "39gii":        # its screen is the face's, line by line: hp39gii/tests/page_test.py measures it
                await glass(page, model, where)
            await every_key(page, model, where)
        await page.set_viewport_size(DESKTOP)
        await ready(page)
    if model == "30b":
        await page.evaluate("document.getElementById('overlay').click()")
        await ready(page)
        kept = await page.evaluate(SHOWN)
        check("the programming overlay keeps the layout", kept["turned"] == arguments.site and kept["compact"])
        await every_key(page, model, f"{called(*layouts(arguments)[-1])}, with the programming overlay")
    if arguments.site:
        await until(page, f"localStorage.getItem('armulator:orientation:{model}') === 'landscape'")
    await until(page, "Object.entries(localStorage).some(([k, v]) => k.endsWith(':compact') && v === '1')")
    await page.reload()
    await page.wait_for_selector("#stage[data-ready]", timeout=90000)
    again = await page.evaluate(SHOWN)
    check(f"after a reload it is still {'landscape and ' if arguments.site else ''}Compact", again["turned"] == arguments.site and again["compact"], str(again))
    check("no page error", not errors, str(errors))
    await page.context.close()
    if model == "10bii":
        await rpn(browser, arguments)
    if shots and engine == "chromium":
        for scheme in ("light", "dark"):
            for device, size in (("desktop", None), ("phone", True)):
                page, _ = await start(browser, arguments, viewport=DESKTOP, color_scheme=scheme,
                                      device_scale_factor=2 if size else 1)
                await number(page)
                for turned, compact in layouts(arguments):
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
    parser.add_argument("--rom", type=Path)
    parser.add_argument("--site", action="store_true", help="on the web site, in landscape too")
    parser.add_argument("--page", type=Path)
    parser.add_argument("--shots", type=Path)
    arguments = parser.parse_args()
    if not arguments.site and (not arguments.rom or arguments.model in ("39gii", "17b", "300s", "300splus")):
        parser.error("the page needs --rom FILE; the 39gII, 17bII+, 300s and 300s+ are tested here only with --site")
    arguments.page = arguments.page or ROOT / f"build/{PAGES.get(arguments.model, arguments.model)}-nofw.html"
    if arguments.shots:
        arguments.shots.mkdir(parents=True, exist_ok=True)
    with site(arguments.model) if arguments.site else contextlib.nullcontext() as address:
        arguments.address = address + mark(arguments.model) if arguments.site else arguments.page.resolve().as_uri()
        async with async_playwright() as playwright:
            for engine in arguments.browsers:
                await session(playwright, engine, arguments)
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


sys.exit(asyncio.run(main()))
