#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""What the models' pages share around the screen: the sizes of Fit (Smart), the lines between
the LCD's dots, and the Copy buttons of the stack.

    python3 lite/tests/display_test.py [chromium] [firefox] [--models 35s,30b] [--shots DIR] [--site]

It drives the pages in build/, which must have their firmware in them. With --site it is the web site
in build/site/, for Fit (Smart) on the landscape faces, which the pages do not have.
"""
import argparse
import asyncio
import sys
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "build"
sys.path.insert(0, str(ROOT / "site/tests"))
from served import file_of, mark, site  # noqa: E402
PAGES = {"prime": "prime", "39gii": "39gii", "35s": "35s", "33s": "33s", "30b": "30b", "20b": "20b", "10bii": "10biiplus"}
OPTIONAL = ("17b", "300s", "300splus")
PAGES.update({"17b": "17biiplus", "300s": "300s", "300splus": "300splus"})
SMART = {"35s", "33s", "30b", "20b", "10bii"}
# A block of dots in the screen's own units: its first dot, the dots across and down, from dot to dot.
SCIENTIFIC = {"x": (91 + 24.9 * 6 - 72) * 3, "y": (197 - 116) * 3, "across": 5, "down": 7, "pitch": [9, 17.7], "screen": [1164, 396]}
FINANCIAL = {"x": (396 - 280) * 2 / 3, "y": (508 - 450) * 2 / 3, "across": 43, "down": 6, "pitch": [14.6, 16.8], "screen": [1170, 310]}
DOTS = {"35s": SCIENTIFIC, "33s": SCIENTIFIC, "30b": FINANCIAL, "20b": FINANCIAL}
ALL_DOTS = {"35s": "lite.glass('1'.repeat(980), [])", "30b": "lite.glass([1, ...Array(12).fill(0xffffffff), ...Array(18).fill(0)])"}
ALL_DOTS["33s"], ALL_DOTS["20b"] = ALL_DOTS["35s"], ALL_DOTS["30b"]
failures = []


def check(name, good, detail=""):
    print(f"{'ok  ' if good else 'FAIL'}  {name}{f' — {detail}' if detail and not good else ''}", flush=True)
    if not good:
        failures.append(name)


# The brightness of the dots' block on the canvas the window shows, along one line across it and one down it.
READ = """block => {
    const lcd = document.getElementById("lcd"), c = lcd.getContext("2d");
    const kx = lcd.width / block.screen[0], ky = lcd.height / block.screen[1];
    const wide = block.across * block.pitch[0] * kx, high = block.down * block.pitch[1] * ky;
    const left = Math.round(block.x * kx), top = Math.round(block.y * ky);
    const gray = data => Array.from({ length: data.length / 4 }, (_, i) => data[4 * i]);
    // Through the first quarter of a dot, so not along a line of the grid.
    return { stepX: block.pitch[0] * kx, stepY: block.pitch[1] * ky,
             across: gray(c.getImageData(left - 4, Math.round(top + block.pitch[1] * ky * 1.3), Math.round(wide) + 10, 1).data),
             down: gray(c.getImageData(Math.round(left + block.pitch[0] * kx * 1.3), top - 4, 1, Math.round(high) + 10).data) };
}"""


def even(line, step, count):
    """Every dot of a line is the same whole number of pixels, and there is a lighter place between them."""
    whole = max(1, round(step))
    start = next(i for i, value in enumerate(line) if value < 60)
    dots = [line[start + n * whole:start + (n + 1) * whole] for n in range(count)]
    alike = all(abs(a - b) <= 6 for dot in dots for a, b in zip(dot, dots[0]))
    return alike and max(dots[0]) > min(dots[0]) + 5, f"{whole} pixels: {dots[:4]}"


def joined(line, step, count):
    start = next(i for i, value in enumerate(line) if value < 60)
    inside = line[start + 1:start + int(step * count) - 2]
    return max(inside) - min(inside) <= 3, str(inside[:24])


# Browsers place things to 1/64 of a CSS pixel; two such roundings are .094 of a pixel where three make one CSS pixel.
NEAR = .1
whole = lambda number: abs(number - round(number)) < NEAR


async def geometry(page):
    return await page.evaluate("""() => { const r = lcd.getBoundingClientRect(), s = stage.getBoundingClientRect(), a = document.getElementById("stage-area").getBoundingClientRect();
        return { canvas: [lcd.width, lcd.height], css: [r.width * devicePixelRatio, r.height * devicePixelRatio],
                 at: [r.left * devicePixelRatio, r.top * devicePixelRatio], stage: [s.width, s.height], area: [a.width, a.height],
                 inside: s.left >= a.left && s.top >= a.top && s.right <= a.right && s.bottom <= a.bottom }; }""")


async def open_page(context, address):
    page = await context.new_page()
    page.errors = []
    page.on("pageerror", lambda error: page.errors.append(str(error)))
    await page.goto(address)
    await running(page)
    return page


async def running(page):
    for _ in range(900):
        if await page.evaluate("document.getElementById('stage').dataset.running !== undefined && (globalThis.primeLite ?? globalThis.lite)?.booting() === false"):
            break
        await asyncio.sleep(.1)
    else:
        raise RuntimeError("the calculator did not start")
    await asyncio.sleep(.5)


async def zoom(page, value):
    if await page.is_visible("#zoom"):   # the web site has it in the toolbar
        await page.select_option("#zoom", value)
        await asyncio.sleep(.6)
        return
    await page.click("#settings-link")
    await page.select_option("#zoom", value)
    await page.click("#settings button >> text=Close")
    await asyncio.sleep(.6)


async def dots(page, model, label, smart):
    """With Fit (Smart): every dot of the glass is whole pixels of the window."""
    check(f"{label}: the glass is drawn in the window's own pixels",
          all(abs(a - b) < NEAR for a, b in zip(smart["canvas"], smart["css"])) and whole(smart["at"][0]) and whole(smart["at"][1]), str(smart))
    if model in OPTIONAL:
        # These calculators show only the firmware's own dots.
        across, down = smart["canvas"]
        dx, dy = (4.06 / 564, 6.2 / 166) if model == "17b" else (10 / 1060, 10 / (424 if model == "300s" else 420))
        check(f"{label}: a dot is a whole number of pixels, across or down",
              whole(dx * across) or whole(dy * down), str(smart))
        return
    await page.evaluate(f"void {ALL_DOTS[model]}")
    block = DOTS[model]
    if model in ("35s", "33s"):
        radius = await page.evaluate("parseFloat(lcd.style.borderRadius) / lcd.getBoundingClientRect().width")
        check(f"{label}: the glass's corners are as round as on the drawing", abs(radius - 6 / 388) < .001, str(radius))
    seen = await page.evaluate(READ, block)
    check(f"{label}: a dot is a whole number of pixels, across or down", min(abs(seen[s] - round(seen[s])) for s in ("stepX", "stepY")) < .03, f"{seen['stepX']} {seen['stepY']}")
    for line, step, count in (("across", "stepX", block["across"]), ("down", "stepY", block["down"])):
        good, detail = even(seen[line], seen[step], count)
        check(f"{label}: the dots {line} are all alike, with lines between", good, detail)


PAGE_LAYOUTS = ((None, "upright"), ("#compact-button", "upright, Compact"))
SITE_LAYOUTS = (("#rotate", "landscape"), ("#compact-button", "landscape, Compact"))


async def layouts(browser, model, address, steps):
    """Fit (Smart) in each layout: every one has its own glass."""
    for width, height, ratio in ((1280, 800, 1), (1500, 1000, 1.5), (844, 390, 3)):
        context = await browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=ratio)
        page = await open_page(context, address)
        for button, name in steps:
            if button:
                await page.click(button)
                await asyncio.sleep(.6)
            label = f"{model} {width}x{height} at {ratio}, {name}"
            await zoom(page, "fit")
            fit = await geometry(page)
            await zoom(page, "smart")
            smart = await geometry(page)
            check(f"{label}: Fit (Smart) is no larger than Fit, and all of it is in sight", smart["stage"][0] <= fit["stage"][0] + 1 and smart["inside"], f"{fit} {smart}")
            await dots(page, model, label, smart)
        check(f"{model} {width}x{height} at {ratio}: no page error", not page.errors, str(page.errors))
        await context.close()


async def sizes(browser, model, address, shots, engine):
    for width, height, ratio in ((1100, 850, 1), (1400, 1230, 1), (900, 700, 1.25), (390, 780, 3)):
        label = f"{model} {width}x{height} at {ratio}"
        context = await browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=ratio)
        page = await open_page(context, address)
        chosen = await page.evaluate("document.getElementById('zoom').value")
        check(f"{label}: starts with {'Fit (Smart)' if model in SMART else 'Fit'}", chosen == ("smart" if model in SMART else "fit"), chosen)
        await zoom(page, "fit")
        fit = await geometry(page)
        await zoom(page, "smart")
        smart = await geometry(page)
        check(f"{label}: Fit (Smart) is no larger than Fit, and all of it is in sight", smart["stage"][0] <= fit["stage"][0] + 1 and smart["inside"], f"{fit} {smart}")
        if model == "10bii":
            check(f"{label}: a glass of segments: Fit (Smart) is Fit", abs(smart["stage"][0] - fit["stage"][0]) < .1)
        elif model in ("prime", "39gii"):
            screen = 320 if model == "prime" else 256
            if fit["css"][0] >= screen:
                check(f"{label}: a dot is a whole number of pixels", whole(smart["css"][0] / screen) and whole(smart["at"][0]) and whole(smart["at"][1]), str(smart))
            else:
                check(f"{label}: no whole pixels in so small a window: Fit (Smart) is Fit", abs(smart["stage"][0] - fit["stage"][0]) < .1)
        else:
            await dots(page, model, label, smart)
            if shots:
                await page.locator("#lcd").screenshot(path=str(shots / f"{engine}-{model}-{width}-dots.png"))
        check(f"{label}: no page error", not page.errors, str(page.errors))
        await context.close()


async def grid(browser, model, address, shots, engine):
    context = await browser.new_context(viewport={"width": 1100, "height": 850})
    page = await open_page(context, address)
    block = DOTS[model]
    await page.click("#settings-link")
    check(f"{model}: the lines between the dots show at first", await page.is_checked("#grid"))
    await page.uncheck("#grid")
    await page.click("#settings button >> text=Close")
    for size in ("fit", "smart"):
        await zoom(page, size)
        await page.evaluate(f"void {ALL_DOTS[model]}")
        seen = await page.evaluate(READ, block)
        for line, step, count in (("across", "stepX", block["across"]), ("down", "stepY", block["down"])):
            good, detail = joined(seen[line], seen[step], count)
            check(f"{model}, {size}: without them the dots {line} are one shape", good, detail)
        if shots:
            await page.locator("#lcd").screenshot(path=str(shots / f"{engine}-{model}-{size}-no-lines.png"))
    await page.reload()
    await running(page)
    check(f"{model}: the choice is kept", not await page.is_checked("#grid") and await page.evaluate("document.getElementById('zoom').value") == "smart")
    await page.click("#settings-link")
    await page.check("#grid")
    await page.click("#settings button >> text=Close")
    await page.evaluate(f"void {ALL_DOTS[model]}")
    seen = await page.evaluate(READ, block)
    good, detail = even(seen["across"], seen["stepX"], block["across"])
    check(f"{model}: and the lines come back", good, detail)
    check(f"{model}: no page error", not page.errors, str(page.errors))
    await context.close()


REPORT = "stack\\tX\\t4.567\\nstack\\tY\\t-2\\nstate\\tMode\\tRPN\\nregister\\t0\\t12.00\\n"
OTHER = "state\\tMode\\tChain\\nstate\\tLast result\\t8.5\\n"


async def copying(browser, model, address):
    context = await browser.new_context(viewport={"width": 1100, "height": 850})
    page = await open_page(context, address)
    if model in ("prime", "39gii", *OPTIONAL):
        check(f"{model}: no Copy stack where there is no stack panel", await page.locator("#copy-stack").count() == 0)
        await context.close()
        return
    copied = lambda: page.evaluate("globalThis.copied")
    for way in ("clipboard", "command"):
        # What the page gives the browser: the clipboard itself cannot be read in every browser. "command" is a browser that refuses.
        await page.evaluate("""way => { globalThis.copied = null;
            navigator.clipboard.writeText = async text => { if (way === "command") throw new Error("refused"); globalThis.copied = text; };
            document.addEventListener("copy", event => { globalThis.copied = event.clipboardData.getData("text/plain"); }); }""", way)
        if await page.is_hidden("#memory-panel"):
            await page.click("#memory-button")
        await page.evaluate(f"void lite.memory('{REPORT}')")
        await page.click("#copy-stack")
        await asyncio.sleep(.2)
        check(f"{model}, {way}: Copy stack copies the number in X", await copied() == "4.567", repr(await copied()))
        check(f"{model}, {way}: and says so", await page.inner_text("#status") == "X copied to the clipboard.", await page.inner_text("#status"))
        await page.click("#copy-memory")
        await asyncio.sleep(.2)
        text = await copied()
        check(f"{model}, {way}: Copy to clipboard copies all that is listed, with its names",
              text.startswith("Stack\nX: 4.567\nY: -2\n\nState\nMode: RPN\n\n") and text.endswith("\n0: 12.00\n"), repr(text))
    if model in ("30b", "20b", "10bii"):
        await page.evaluate(f"void lite.memory('{OTHER}')")
        await page.click("#copy-stack")
        await asyncio.sleep(.2)
        check(f"{model}: outside RPN mode Copy stack copies the last result", await copied() == "8.5", repr(await copied()))
    await page.evaluate("globalThis.copied = null; void lite.memory('')")
    await page.click("#copy-memory")
    check(f"{model}: with nothing listed nothing is copied", await copied() is None and "nothing to copy" in await page.inner_text("#status"))
    if model == "30b":
        await page.click("#program-button")
        check("30b: the program memory has no Copy stack", await page.is_hidden("#copy-stack"))
        await page.click("#memory-button")
        check("30b: the stack has it again", await page.is_visible("#copy-stack"))
    await page.evaluate("void lite.memory(null)")
    check(f"{model}: no page error", not page.errors, str(page.errors))
    await context.close()


async def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("engines", nargs="*", default=["chromium", "firefox"])
    parser.add_argument("--models")
    parser.add_argument("--shots", type=Path)
    parser.add_argument("--site", action="store_true", help="the landscape faces, on the web site")
    arguments = parser.parse_args()
    if not arguments.models:
        arguments.models = ",".join(m for m in PAGES if m not in OPTIONAL or
                                    (file_of(m) if arguments.site else (BUILD / f"{PAGES[m]}.html").exists()))
    if arguments.site:
        models = [model for model in arguments.models.split(",") if model in DOTS or model in OPTIONAL]
        with site(*models) as address:
            async with async_playwright() as playwright:
                for engine in arguments.engines:
                    print(f"== {engine}", flush=True)
                    browser = await getattr(playwright, engine).launch()
                    for model in models:
                        await layouts(browser, model, address + mark(model), SITE_LAYOUTS)
                    await browser.close()
        print(f"\n{len(failures)} failed" if failures else "\nall passed")
        sys.exit(bool(failures))
    if arguments.shots:
        arguments.shots.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as playwright:
        for engine in arguments.engines:
            print(f"== {engine}", flush=True)
            browser = await getattr(playwright, engine).launch()
            for model in arguments.models.split(","):
                address = (BUILD / f"{PAGES[model]}.html").as_uri()
                try:
                    await sizes(browser, model, address, arguments.shots, engine)
                    if model in DOTS or model in OPTIONAL:
                        await layouts(browser, model, address, PAGE_LAYOUTS)
                    if model in DOTS:
                        await grid(browser, model, address, arguments.shots, engine)
                    await copying(browser, model, address)
                except Exception as error:
                    check(f"{model}: ran", False, repr(error)[:400])
            await browser.close()
    print(f"\n{len(failures)} failed" if failures else "\nall passed")
    sys.exit(bool(failures))


if __name__ == "__main__":
    asyncio.run(main())
